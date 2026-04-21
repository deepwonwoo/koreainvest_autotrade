#!/usr/bin/env python3
"""
한국투자증권 주식 자동매매 프로그램 — v4.1

v4.1 개선사항:
- 장마감 조건부 매도/이월 (수익 종목 이월, 손실만 매도)
- 체결 조회 API 추가 (실제 체결가 기반 손익 기록)
- 학습 로깅 강화 (session_config, portfolio_snapshot, buy_fail, eod_decision)
- 매수 시간 확대 (09:10~15:00)
- 매도 시 실제 현재가 기록 (price=0 문제 해결)
- 모든 알림에 종목명 표시 + 매수/매도 가격/금액 표시

v4 개선사항 (4/20 버그 수정):
- 매수 실패 쿨다운 (30분) + 최대 재시도 3회 (무한 재시도 방지)
- 잔액 부족 시 매수 루프 스킵 (잔액 < 50,000원)
- 장 초반 매수 금지 (BUY_START_MINUTE)
- 종목명 표시 버그 수정

v3 개선사항:
- 모든 알림에 종목명 표시 (코드 대신 '한국전력(015760)')
- 최소 돌파 강도 필터 (가짜 돌파 방지)
- 변동성 손절 완화 (계수 0.5)
- 트레일링 발동 조건 상향 (최소 고점 2%)
- 학습 데이터 JSONL 기록 (매매 지표 전수 기록)
"""
import time
import datetime
import yaml
import logging

from api.client import KoreaInvestClient
from strategy.volatility_breakout import VolatilityBreakoutStrategy
from risk.manager import RiskManager
from notification.discord import Notifier
from utils.logger import setup_logger, TradeRecorder, TradeAnalytics

logger = logging.getLogger(__name__)


def load_config(path: str = "config.yaml") -> dict:
    """설정 파일 로드"""
    with open(path, encoding="UTF-8") as f:
        return yaml.safe_load(f)


def validate_config(config: dict) -> list[str]:
    """설정값 검증. 오류 목록 반환 (빈 리스트 = 정상)."""
    errors = []
    # 필수 키
    for key in ["APP_KEY", "APP_SECRET", "CANO", "ACNT_PRDT_CD", "URL_BASE"]:
        if not config.get(key):
            errors.append(f"필수 설정 누락: {key}")

    # 값 범위 검증
    k = config.get("VOLATILITY_K", 0.5)
    if not (0.1 <= k <= 0.9):
        errors.append(f"VOLATILITY_K={k} → 0.1~0.9 범위 권장")

    sl = config.get("STOP_LOSS", -0.03)
    if not (-0.15 <= sl < 0):
        errors.append(f"STOP_LOSS={sl} → -0.15 ~ 0 범위 권장")

    tp = config.get("TAKE_PROFIT", 0.05)
    if not (0 < tp <= 0.3):
        errors.append(f"TAKE_PROFIT={tp} → 0 ~ 0.3 범위 권장")

    if not config.get("SYMBOL_LIST"):
        errors.append("SYMBOL_LIST가 비어있습니다")

    return errors


def _name(client: KoreaInvestClient, code: str) -> str:
    """종목코드 → '종목명(코드)' 형식으로 변환"""
    stock_name = client.get_stock_name(code)
    return f"{stock_name}({code})"


def run():
    """메인 트레이딩 루프"""
    # ── 초기화 ──
    setup_logger()
    config = load_config()

    # 설정 검증
    errors = validate_config(config)
    if errors:
        for err in errors:
            logger.error("[설정 오류] %s", err)
        print("❌ 설정 오류가 있습니다. 로그를 확인하세요.")
        return

    client = KoreaInvestClient(config)
    strategy = VolatilityBreakoutStrategy(client, config)
    risk_mgr = RiskManager(config, client)
    notifier = Notifier(config.get("DISCORD_WEBHOOK_URL", ""))
    recorder = TradeRecorder()
    analytics = TradeAnalytics()

    # v4.1: 세션 설정 기록 (학습 데이터)
    analytics.record_session_config(config)

    symbol_list = config.get("SYMBOL_LIST", [])
    target_buy_count = config.get("TARGET_BUY_COUNT", 3)

    scan_interval = config.get("SCAN_INTERVAL", 5)
    status_interval = config.get("STATUS_REPORT_INTERVAL", 30)  # 분

    bought_list: list[str] = []   # 오늘 매수 완료 종목
    sold_today: set[str] = set()  # 당일 매도 종목 (재매수 방지)
    today_trades: list[dict] = [] # 당일 매매 기록 (리포트용)
    # v4: 매수 실패 쿨다운 {code: {"count": N, "last_fail": datetime}}
    buy_fail_tracker: dict[str, dict] = {}
    BUY_FAIL_COOLDOWN_MIN = 30   # 매수 실패 후 재시도 대기 시간 (분)
    BUY_FAIL_MAX_RETRY = 3       # 동일 종목 최대 매수 실패 횟수
    MIN_BUY_CASH = 50_000        # 최소 매수 가능 현금 (원)
    soldout = False
    last_status_hour = -1

    # ── 주말 체크 (안전장치) ──
    if datetime.date.today().weekday() in (5, 6):
        notifier.send("📅 주말이므로 프로그램을 종료합니다.")
        return

    notifier.send("🚀 === 자동매매 프로그램 v4 시작 ===")

    # 서버 모드 표시
    if "openapivts" in config.get("URL_BASE", ""):
        notifier.send("⚠️ 모의투자 모드로 실행 중")
    else:
        notifier.send("💎 실전투자 모드로 실행 중")

    # ── 계좌 초기화 & 프리마켓 리포트 ──
    try:
        total_cash = client.get_balance()
        stock_dict = client.get_stock_balance()
        ev = client.get_total_evaluation()
        risk_mgr.set_initial_total(ev["total_eval"])

        # 보유 종목 트레일링 등록
        for sym in stock_dict:
            bought_list.append(sym)
            risk_mgr.register_buy(sym)  # 시장 데이터 없이 등록 (전일 이월)
        if stock_dict:
            names = [f"{info['name']}({code})" for code, info in stock_dict.items()]
            notifier.send(f"📦 전일 이월 종목: {names}")

        remaining_slots = target_buy_count - len(bought_list)
        buy_amount = total_cash // remaining_slots if remaining_slots > 0 else 0

        # 프리마켓 리포트
        lines = [
            "📋 === 장 시작 전 현황 ===",
            f"💰 총 평가: {ev['total_eval']:,}원",
            f"💵 주문 가능 현금: {total_cash:,}원",
            f"📈 주식 평가: {ev['stock_eval']:,}원",
            f"{'📈' if ev['profit_loss'] >= 0 else '📉'} "
            f"평가 손익: {ev['profit_loss']:+,}원",
            "",
            f"⚙️ 전략: 변동성 돌파 K={config.get('VOLATILITY_K', 0.4)}",
            f"🔍 거래량 필터: ×{config.get('VOLUME_FILTER_RATIO', 1.5)}",
            f"🛡️ 손절: {config.get('STOP_LOSS', -0.03):.0%} / "
            f"트레일링: {config.get('TRAILING_STOP', -0.025):.1%} "
            f"(고점≥{config.get('TRAILING_MIN_PEAK', 0.02):.0%})",
            f"📊 감시: {len(symbol_list)}종목 / 최대: {target_buy_count}종목",
            f"💰 종목당 매수: {buy_amount:,.0f}원",
            f"⏰ 매수: 09:{config.get('BUY_START_MINUTE', 15):02d}~"
            f"{config.get('BUY_CUTOFF_HOUR', 14)}:00",
        ]
        if stock_dict:
            lines.append("")
            lines.append("📦 보유 종목:")
            for code, info in stock_dict.items():
                sign = "📈" if info["profit_rate"] >= 0 else "📉"
                lines.append(
                    f"  {sign} {info['name']}({code}): "
                    f"{info['qty']}주, {info['profit_rate']:+.2f}%"
                )
        notifier.send("\n".join(lines))

    except Exception as e:
        notifier.send(f"❌ 초기화 실패: {e}")
        logger.error("초기화 실패: %s", e, exc_info=True)
        return

    # ── 트레이딩 루프 ──
    while True:
        try:
            t_now = datetime.datetime.now()

            # 시간대 정의 (KRX 정규시장: 09:00~15:30)
            t_open = t_now.replace(hour=9, minute=0, second=0, microsecond=0)
            t_start = t_now.replace(hour=9, minute=5, second=0, microsecond=0)
            t_sell = t_now.replace(hour=15, minute=20, second=0, microsecond=0)
            t_exit = t_now.replace(hour=15, minute=30, second=0, microsecond=0)

            # ── 09:00~09:05 : 전일 이월 종목 스마트 관리 (v4.2) ──
            if t_open < t_now < t_start and not soldout:
                notifier.send("🔄 전일 이월 종목 스마트 처리 시작")
                stock_dict = client.get_stock_balance()
                sold_count = 0
                hold_count = 0
                for sym, info in stock_dict.items():
                    stock_name = info.get("name", sym)
                    current = client.get_current_price(sym)
                    buy_price = info.get("buy_price", 0)
                    gap = (current - buy_price) / buy_price if buy_price > 0 else 0

                    # v4.2: 갭 상승 종목은 트레일링 유지
                    if gap >= 0.02:  # +2% 이상 갭 상승
                        reason = f"이월유지 (갭 상승 {gap:.1%}, 트레일링 관리)"
                        hold_count += 1
                        notifier.send(
                            f"  📦 {stock_name}: {reason}"
                        )
                        analytics.record_eod_decision(
                            sym, stock_name, "hold", gap, reason
                        )
                        # 트레일링 유지 — 매도 안 함
                        continue
                    elif gap < -0.01:  # -1% 이하 갭 하락
                        reason = f"이월매도 (갭 하락 {gap:.1%})"
                    else:  # 보합
                        reason = f"이월매도 (보합 {gap:.1%})"

                    result = client.sell(sym, info["qty"])
                    if result:
                        notifier.send(
                            f"  🔴 {reason}: {stock_name} "
                            f"{info['qty']}주 @ {current:,}원"
                        )
                        recorder.record(sym, stock_name, "매도",
                                        info["qty"], current, reason)
                        today_trades.append({
                            "action": "매도", "code": sym,
                            "name": stock_name, "qty": info["qty"],
                            "price": current, "reason": reason,
                        })
                        analytics.record_sell(
                            sym, stock_name, info["qty"],
                            current, reason
                        )
                        risk_mgr.unregister(sym)
                        if sym in bought_list:
                            bought_list.remove(sym)
                        sold_count += 1
                soldout = True
                strategy.clear_cache()
                time.sleep(2)
                total_cash = client.get_balance()
                remaining_slots = target_buy_count - len(bought_list)
                buy_amount = total_cash // remaining_slots if remaining_slots > 0 else 0
                notifier.send(
                    f"✅ 이월 처리 완료 — 매도 {sold_count}건 / 유지 {hold_count}건\n"
                    f"  💵 현금: {total_cash:,}원"
                )

            # ── 09:05~15:20 : 매수 + 리스크 관리 ──
            if t_start < t_now < t_sell:

                # 일일 최대 손실 체크
                if risk_mgr.is_daily_loss_exceeded():
                    if not hasattr(risk_mgr, '_loss_notified'):
                        notifier.send("⛔ 일일 최대 손실 초과 — 매매 중단")
                        risk_mgr._loss_notified = True
                    time.sleep(60)
                    continue

                # 손절/익절/트레일링 스톱 체크 (매 루프마다)
                sell_targets = risk_mgr.check_stop_loss_take_profit()
                for target in sell_targets:
                    code = target["code"]
                    stock_name = target.get("name", client.get_stock_name(code))
                    sell_price = client.get_current_price(code)  # 매도 직전 현재가
                    result = client.sell(code, target["qty"])
                    if result:
                        notifier.send(
                            f"🛑 {target['reason']}: "
                            f"{stock_name} {target['qty']}주 @ {sell_price:,}원"
                        )
                        recorder.record(
                            code, stock_name, "매도",
                            target["qty"], sell_price, target["reason"]
                        )
                        today_trades.append({
                            "action": "매도", "code": code,
                            "name": stock_name, "qty": target["qty"],
                            "price": sell_price, "reason": target["reason"],
                        })
                        # 학습 데이터 기록 (매도 현재가 + 손익률)
                        buy_data = analytics._buy_records.get(code, {})
                        buy_price = buy_data.get("price", 0)
                        profit_rate = (sell_price - buy_price) / buy_price if buy_price > 0 else 0
                        analytics.record_sell(
                            code, stock_name, target["qty"], sell_price,
                            target["reason"], profit_rate
                        )
                        if code in bought_list:
                            bought_list.remove(code)
                        risk_mgr.unregister(code)

                        # 손절/트레일링 매도 → 모두 재매수 방지
                        if "손절" in target["reason"] or "트레일링" in target["reason"]:
                            sold_today.add(code)
                            logger.info(
                                "[재매수 방지] %s(%s) 당일 재매수 차단",
                                stock_name, code
                            )

                # v4: 잔액 부족 시 매수 루프 전체 스킵
                if total_cash < MIN_BUY_CASH:
                    pass  # 매수 불가 — 리스크 관리만 수행
                elif len(bought_list) >= target_buy_count:
                    pass  # 매수 슬롯 전부 사용
                else:
                    # 매수 로직 (복합 필터 적용)
                    for sym in symbol_list:
                        if len(bought_list) >= target_buy_count:
                            break
                        if sym in bought_list:
                            continue
                        # 당일 매도 종목 재매수 방지
                        if sym in sold_today:
                            continue
                        # v4: 매수 실패 쿨다운 체크
                        if sym in buy_fail_tracker:
                            fail_info = buy_fail_tracker[sym]
                            # 최대 실패 횟수 초과 → 당일 매수 중단
                            if fail_info["count"] >= BUY_FAIL_MAX_RETRY:
                                continue
                            # 쿨다운 기간 내 → 스킵
                            elapsed = (t_now - fail_info["last_fail"]).total_seconds() / 60
                            if elapsed < BUY_FAIL_COOLDOWN_MIN:
                                continue

                        result = strategy.should_buy(sym)
                        if result["signal"]:
                            current_price = result["price"]
                            stock_name = client.get_stock_name(sym)
                            buy_qty = strategy.calculate_buy_qty(
                                sym, buy_amount, current_price
                            )
                            # 종목당 예산으로 1주도 못 사면 잔여 현금으로 1주 매수 시도
                            # (SK하이닉스 110만원 등 고가주: 자금 부족 시 자연스럽게 스킵)
                            if buy_qty == 0 and current_price <= total_cash:
                                buy_qty = strategy.calculate_buy_qty(
                                    sym, total_cash, current_price
                                )
                            if buy_qty > 0:
                                # v4.2: 매수가능수량 사전 검증
                                buyable = client.get_buyable_qty(sym, current_price)
                                if buyable == 0:
                                    logger.info(
                                        "[매수 스킵] %s: 매수가능수량 0 (사전검증)",
                                        stock_name
                                    )
                                    analytics.record_buy_fail(
                                        sym, stock_name, "매수가능수량 0 (사전검증)",
                                        total_cash, current_price, buy_qty, 0
                                    )
                                    continue
                                if buyable > 0:
                                    buy_qty = min(buy_qty, buyable)

                                buy_total = buy_qty * current_price
                                notifier.send(
                                    f"📈 매수 시도: {stock_name} "
                                    f"{buy_qty}주 × {current_price:,}원 "
                                    f"= {buy_total:,}원\n"
                                    f"  → {result['reason']}"
                                )
                                buy_result = client.buy(sym, buy_qty)
                                if buy_result:
                                    soldout = False
                                    bought_list.append(sym)
                                    risk_mgr.register_buy(
                                        sym, result.get("details", {})
                                    )
                                    recorder.record(
                                        sym, stock_name, "매수",
                                        buy_qty, current_price, result["reason"]
                                    )
                                    today_trades.append({
                                        "action": "매수", "code": sym,
                                        "name": stock_name, "qty": buy_qty,
                                        "price": current_price,
                                        "reason": result["reason"],
                                    })
                                    # 학습 데이터 기록
                                    analytics.record_buy(
                                        sym, stock_name, buy_qty,
                                        current_price,
                                        result.get("details", {}),
                                        result["reason"]
                                    )
                                    # 잔여 현금 기반 매수 금액 재계산
                                    time.sleep(1)
                                    total_cash = client.get_balance()
                                    remaining_slots = target_buy_count - len(bought_list)
                                    buy_amount = total_cash // remaining_slots if remaining_slots > 0 else 0
                                    notifier.send(
                                        f"✅ 매수 완료: {stock_name} {buy_qty}주\n"
                                        f"  💵 잔여 현금: {total_cash:,}원 "
                                        f"| 남은 슬롯: {remaining_slots}"
                                    )
                                    # 매수 성공 → 실패 트래커 초기화
                                    buy_fail_tracker.pop(sym, None)
                                else:
                                    # v4: 매수 실패 기록
                                    if sym not in buy_fail_tracker:
                                        buy_fail_tracker[sym] = {"count": 0, "last_fail": t_now}
                                    buy_fail_tracker[sym]["count"] += 1
                                    buy_fail_tracker[sym]["last_fail"] = t_now
                                    fail_count = buy_fail_tracker[sym]["count"]
                                    logger.warning(
                                        "[매수 실패 %d/%d] %s(%s) — %d분 쿨다운",
                                        fail_count, BUY_FAIL_MAX_RETRY,
                                        stock_name, sym, BUY_FAIL_COOLDOWN_MIN
                                    )
                                    # v4.1: 매수 실패 학습 데이터
                                    analytics.record_buy_fail(
                                        sym, stock_name, "주문가능금액 초과",
                                        total_cash, current_price, buy_qty,
                                        fail_count
                                    )
                                    if fail_count >= BUY_FAIL_MAX_RETRY:
                                        notifier.send(
                                            f"⛔ {stock_name}({sym}) 매수 {BUY_FAIL_MAX_RETRY}회 실패 "
                                            f"— 당일 매수 중단"
                                        )
                        else:
                            # 필터 거부 로깅 (학습 데이터용 — 목표가 미달과 매수마감/장초반 제외)
                            reason = result["reason"]
                            skip_reasons = ("목표가 미달",)
                            skip_keywords = ("매수 마감", "장 초반")
                            if (reason not in skip_reasons
                                    and not any(kw in reason for kw in skip_keywords)):
                                stock_name = client.get_stock_name(sym)
                                logger.info(
                                    "[필터 거부] %s(%s): %s",
                                    stock_name, sym, reason
                                )
                                analytics.record_filter_reject(
                                    sym, stock_name, reason,
                                    result.get("details", {})
                                )

                        time.sleep(1)  # API 호출 간격

                # ── 정기 현황 보고 (매 N분) ──
                current_hour = t_now.hour
                if (t_now.minute % status_interval == 0
                        and current_hour != last_status_hour
                        and t_now.second < scan_interval + 2):
                    last_status_hour = current_hour
                    _send_status_report(
                        client, risk_mgr, notifier,
                        t_now, today_trades
                    )
                    # v4.2: 포트폴리오 스냅샷 + KOSPI 지수 학습 데이터
                    try:
                        snap_dict = client.get_stock_balance()
                        kospi = client.get_kospi_index()
                        if snap_dict:
                            analytics.record_portfolio_snapshot(
                                snap_dict,
                                risk_mgr._peak_profit_rate,
                                risk_mgr._volatility_stops,
                            )
                        if kospi:
                            analytics.record_market_context(kospi)
                    except Exception:
                        pass
                    time.sleep(3)

                time.sleep(scan_interval)

            # ── 15:20~15:30 : 보유 종목 조건부 매도/이월 (v4.1) ──
            elif t_sell < t_now < t_exit:
                if not soldout:
                    notifier.send("🔔 장 마감 — 보유 종목 조건부 매도/이월 판단")
                    stock_dict = client.get_stock_balance()
                    sold_count = 0
                    hold_count = 0
                    for sym, info in stock_dict.items():
                        profit_rate = info["profit_rate"] / 100
                        stock_name = info["name"]

                        # 판단 로직: 손실 종목만 매도, 수익 종목은 이월
                        if profit_rate < -0.01:  # -1% 이하 → 매도
                            reason = f"장마감매도 (손실 {profit_rate:.1%})"
                            do_sell = True
                        elif profit_rate >= 0.005:  # +0.5% 이상 → 이월
                            reason = f"이월 (수익 {profit_rate:.1%})"
                            do_sell = False
                        else:  # 보합 (-1%~+0.5%) → 매도
                            reason = f"장마감매도 (보합 {profit_rate:.1%})"
                            do_sell = True

                        # 학습 데이터: 판단 기록
                        analytics.record_eod_decision(
                            sym, stock_name,
                            "sell" if do_sell else "hold",
                            profit_rate, reason
                        )

                        if do_sell:
                            result = client.sell(sym, info["qty"])
                            if result:
                                recorder.record(
                                    sym, stock_name, "매도",
                                    info["qty"], info["current_price"], reason
                                )
                                today_trades.append({
                                    "action": "매도", "code": sym,
                                    "name": stock_name, "qty": info["qty"],
                                    "price": info["current_price"],
                                    "reason": reason,
                                })
                                analytics.record_sell(
                                    sym, stock_name, info["qty"],
                                    info["current_price"], reason,
                                    profit_rate
                                )
                                risk_mgr.unregister(sym)
                                if sym in bought_list:
                                    bought_list.remove(sym)
                                sold_count += 1
                                notifier.send(
                                    f"🔴 {reason}: {stock_name}({sym}) {info['qty']}주"
                                )
                        else:
                            hold_count += 1
                            notifier.send(
                                f"📦 {reason}: {stock_name}({sym}) {info['qty']}주 → 내일 이월"
                            )

                    soldout = True
                    notifier.send(
                        f"✅ 장마감 처리 완료 — 매도 {sold_count}건 / 이월 {hold_count}건"
                    )
                    time.sleep(1)

            # ── 15:30~ : 일일 리포트 & 종료 ──
            elif t_now > t_exit:
                _send_daily_report(
                    client, risk_mgr, notifier, today_trades, analytics
                )
                notifier.send("🏁 프로그램을 종료합니다. 내일 뵙겠습니다! 💪")
                break

            else:
                # 장 시작 전 대기
                time.sleep(30)

        except KeyboardInterrupt:
            notifier.send("⏹️ 사용자에 의해 프로그램이 중단되었습니다.")
            break
        except Exception as e:
            logger.error("메인 루프 오류: %s", e, exc_info=True)
            notifier.send(f"❌ 오류 발생: {e}")
            time.sleep(10)


def _send_status_report(client, risk_mgr, notifier, t_now, today_trades):
    """정기 현황 보고 (매 N분)"""
    try:
        stock_dict = client.get_stock_balance()
        ev = client.get_total_evaluation()
        cash = client.get_balance()

        day_pnl = ev["total_eval"] - risk_mgr.initial_total
        day_pnl_pct = (
            day_pnl / risk_mgr.initial_total * 100
            if risk_mgr.initial_total > 0 else 0
        )

        buy_count = sum(1 for t in today_trades if t["action"] == "매수")
        sell_count = sum(1 for t in today_trades if t["action"] == "매도")

        lines = [
            f"📊 === {t_now.strftime('%H:%M')} 현황 ===",
            f"💰 총 평가: {ev['total_eval']:,}원 "
            f"({'📈' if day_pnl >= 0 else '📉'} "
            f"{day_pnl:+,}원, {day_pnl_pct:+.2f}%)",
            f"💵 현금: {cash:,}원",
            f"📝 오늘 매매: 매수 {buy_count}건 / 매도 {sell_count}건",
        ]

        if stock_dict:
            lines.append("📦 보유:")
            for code, info in stock_dict.items():
                sign = "📈" if info["profit_rate"] >= 0 else "📉"
                lines.append(
                    f"  {sign} {info['name']}({code}): "
                    f"{info['qty']}주, {info['profit_rate']:+.2f}%"
                )
        else:
            lines.append("📦 보유 종목 없음")

        notifier.send("\n".join(lines))
    except Exception as e:
        logger.error("현황 보고 실패: %s", e)


def _send_daily_report(client, risk_mgr, notifier, today_trades, analytics):
    """장 마감 후 상세 일일 리포트 (v4.2: 체결 내역 + 실현 손익)"""
    try:
        ev = client.get_total_evaluation()
        cash = client.get_balance()

        # v4.1: 실제 체결 내역 조회
        daily_orders = []
        try:
            daily_orders = client.get_daily_orders()
        except Exception as e:
            logger.warning("체결 내역 조회 실패 (리포트 계속): %s", e)

        # v4.2: 실현 손익 조회
        realized = {}
        try:
            realized = client.get_realized_pnl()
        except Exception as e:
            logger.warning("실현 손익 조회 실패: %s", e)

        day_pnl = ev["total_eval"] - risk_mgr.initial_total
        day_pnl_pct = (
            day_pnl / risk_mgr.initial_total * 100
            if risk_mgr.initial_total > 0 else 0
        )

        buy_count = sum(1 for t in today_trades if t["action"] == "매수")
        sell_count = sum(1 for t in today_trades if t["action"] == "매도")
        pnl_icon = "📈" if day_pnl >= 0 else "📉"

        lines = [
            "📊 === 일일 리포트 ===",
            f"💰 총 평가: {ev['total_eval']:,}원",
            f"{pnl_icon} 일일 손익: {day_pnl:+,}원 ({day_pnl_pct:+.2f}%)",
            f"📈 주식 평가: {ev['stock_eval']:,}원",
            f"💵 현금 잔고: {cash:,}원",
            f"📝 매매 횟수: 매수 {buy_count}건 / 매도 {sell_count}건",
        ]

        # v4.2: 실현 손익 표시
        if realized:
            rpnl = realized.get("realized_pnl", 0)
            rpnl_icon = "💰" if rpnl >= 0 else "💸"
            lines.append(
                f"{rpnl_icon} 실현 손익 (세후): {rpnl:+,}원"
            )

        # 매매 내역 상세
        if today_trades:
            lines.append("")
            lines.append("📝 매매 내역:")
            for t in today_trades:
                icon = "🟢" if t["action"] == "매수" else "🔴"
                name_display = t.get("name", t["code"]) or t["code"]
                code = t["code"]
                price_str = f" @ {t['price']:,}원" if t["price"] > 0 else ""
                lines.append(
                    f"  {icon} [{t['action']}] {name_display}({code}) "
                    f"{t['qty']}주{price_str} ({t['reason']})"
                )

        # v4.1: 실제 체결 내역 표시
        if daily_orders:
            lines.append("")
            lines.append("📋 실제 체결 내역:")
            for order in daily_orders:
                icon = "🟢" if order["side"] == "매수" else "🔴"
                lines.append(
                    f"  {icon} [{order['side']}] {order['name']}({order['code']}) "
                    f"{order['qty']}주 @ {order['price']:,}원 "
                    f"({order['amount']:,}원)"
                )

        # 보유 종목 현황
        stock_dict = client.get_stock_balance()
        if stock_dict:
            lines.append("")
            lines.append("📦 이월 종목:")
            for code, info in stock_dict.items():
                sign = "📈" if info["profit_rate"] >= 0 else "📉"
                lines.append(
                    f"  {sign} {info['name']}({code}): "
                    f"{info['qty']}주, {info['profit_rate']:+.2f}%"
                )

        lines.append("")
        lines.append("========================")
        notifier.send("\n".join(lines))

        # 학습 데이터: 일일 요약 기록
        analytics.record_daily_summary(
            ev["total_eval"], risk_mgr.initial_total,
            buy_count, sell_count, today_trades
        )

    except Exception as e:
        logger.error("일일 리포트 생성 실패: %s", e)
        notifier.send(f"❌ 일일 리포트 생성 실패: {e}")


if __name__ == "__main__":
    run()
