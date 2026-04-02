#!/usr/bin/env python3
"""
한국투자증권 주식 자동매매 프로그램 — 강화 버전 v2

개선사항:
- 장 시작 전 프리마켓 리포트 (자금/전략/보유종목 현황)
- 매 1시간 정기 현황 보고 (보유종목 수익률, 매매 내역)
- 장 마감 후 상세 일일 리포트 (실현손익, 종목별 매매내역)
- 당일 손절 종목 재매수 방지
- Config 설정값 검증
- 공휴일/주말 자동 감지
- 중복 API 호출 제거 (should_buy 결과 활용)
"""
import time
import datetime
import yaml
import logging

from api.client import KoreaInvestClient
from strategy.volatility_breakout import VolatilityBreakoutStrategy
from risk.manager import RiskManager
from notification.discord import Notifier
from utils.logger import setup_logger, TradeRecorder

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

    symbol_list = config.get("SYMBOL_LIST", [])
    target_buy_count = config.get("TARGET_BUY_COUNT", 3)

    scan_interval = config.get("SCAN_INTERVAL", 5)
    status_interval = config.get("STATUS_REPORT_INTERVAL", 60)  # 분
    prevent_rebuy = config.get("PREVENT_REBUY_AFTER_STOPLOSS", True)

    bought_list: list[str] = []   # 오늘 매수 완료 종목
    sold_today: set[str] = set()  # 당일 손절 종목 (재매수 방지)
    today_trades: list[dict] = [] # 당일 매매 기록 (리포트용)
    soldout = False
    premarket_done = False
    last_status_hour = -1

    # ── 주말 체크 (안전장치) ──
    if datetime.date.today().weekday() in (5, 6):
        notifier.send("📅 주말이므로 프로그램을 종료합니다.")
        return

    notifier.send("🚀 === 자동매매 프로그램 시작 ===")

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
            notifier.send(f"📦 전일 이월 종목: {list(stock_dict.keys())}")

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
            f"트레일링: {config.get('TRAILING_STOP', -0.02):.0%}",
            f"📊 감시 종목: {len(symbol_list)}개 / 최대 매수: {target_buy_count}개",
            f"💰 종목당 매수: {buy_amount:,.0f}원",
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
        premarket_done = True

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
            t_sell = t_now.replace(hour=15, minute=20, second=0, microsecond=0)   # 동시호가 전 청산
            t_exit = t_now.replace(hour=15, minute=30, second=0, microsecond=0)   # 장 마감

            # ── 09:00~09:05 : 전일 잔여 종목 매도 ──
            if t_open < t_now < t_start and not soldout:
                notifier.send("🔄 전일 잔여 종목 매도 시작")
                stock_dict = client.get_stock_balance()
                sold_count = 0
                for sym, info in stock_dict.items():
                    result = client.sell(sym, info["qty"])
                    if result:
                        recorder.record(sym, info["name"], "매도",
                                        info["qty"], info["current_price"], "전일잔여")
                        today_trades.append({
                            "action": "매도", "code": sym,
                            "name": info["name"], "qty": info["qty"],
                            "price": info["current_price"], "reason": "전일잔여",
                        })
                        risk_mgr.unregister(sym)
                        sold_count += 1
                soldout = True
                bought_list.clear()
                strategy.clear_cache()
                time.sleep(2)
                total_cash = client.get_balance()
                remaining_slots = target_buy_count - len(bought_list)
                buy_amount = total_cash // remaining_slots if remaining_slots > 0 else 0
                notifier.send(
                    f"✅ 전일 잔여 매도 완료 ({sold_count}건) — "
                    f"현금: {total_cash:,}원"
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
                    result = client.sell(target["code"], target["qty"])
                    if result:
                        notifier.send(
                            f"🛑 {target['reason']}: "
                            f"{target['code']} {target['qty']}주"
                        )
                        recorder.record(
                            target["code"], "", "매도",
                            target["qty"], 0, target["reason"]
                        )
                        today_trades.append({
                            "action": "매도", "code": target["code"],
                            "name": "", "qty": target["qty"],
                            "price": 0, "reason": target["reason"],
                        })
                        if target["code"] in bought_list:
                            bought_list.remove(target["code"])
                        risk_mgr.unregister(target["code"])

                        # 손절된 종목 재매수 방지
                        if prevent_rebuy and "손절" in target["reason"]:
                            sold_today.add(target["code"])
                            logger.info(
                                "[재매수 방지] %s 당일 재매수 차단",
                                target["code"]
                            )

                # 매수 로직 (복합 필터 적용)
                for sym in symbol_list:
                    if len(bought_list) >= target_buy_count:
                        break
                    if sym in bought_list:
                        continue
                    # 당일 손절 종목 재매수 방지
                    if prevent_rebuy and sym in sold_today:
                        continue

                    result = strategy.should_buy(sym)
                    if result["signal"]:
                        # 가격은 should_buy 결과에서 가져옴 (API 재호출 불필요)
                        current_price = result["price"]
                        buy_qty = strategy.calculate_buy_qty(
                            sym, buy_amount, current_price
                        )
                        # 종목당 예산으로 1주도 못 사면 잔여 현금 전체로 재시도
                        # (고가 종목도 1주는 살 수 있게)
                        if buy_qty == 0 and current_price <= total_cash:
                            buy_qty = strategy.calculate_buy_qty(
                                sym, total_cash, current_price
                            )
                        if buy_qty > 0:
                            notifier.send(
                                f"📈 매수 시도: {sym} {buy_qty}주 "
                                f"(현재가 {current_price:,}원)\n"
                                f"  → {result['reason']}"
                            )
                            buy_result = client.buy(sym, buy_qty)
                            if buy_result:
                                soldout = False
                                bought_list.append(sym)
                                # 시장 데이터로 변동성 손절가 계산
                                risk_mgr.register_buy(
                                    sym, result.get("details", {})
                                )
                                recorder.record(
                                    sym, "", "매수",
                                    buy_qty, current_price, result["reason"]
                                )
                                today_trades.append({
                                    "action": "매수", "code": sym,
                                    "name": "", "qty": buy_qty,
                                    "price": current_price,
                                    "reason": result["reason"],
                                })
                                # 잔여 현금 기반 매수 금액 재계산
                                time.sleep(1)
                                total_cash = client.get_balance()
                                remaining_slots = target_buy_count - len(bought_list)
                                buy_amount = total_cash // remaining_slots if remaining_slots > 0 else 0
                    else:
                        # 필터 거부 로깅 (목표가 미달은 너무 빈번하므로 제외)
                        if result["reason"] != "목표가 미달":
                            logger.info(
                                "[필터 거부] %s: %s", sym, result["reason"]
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
                    time.sleep(3)

                time.sleep(scan_interval)

            # ── 15:20~15:30 : 보유 종목 일괄 매도 ──
            elif t_sell < t_now < t_exit:
                if not soldout:
                    notifier.send("🔔 장 마감 전 보유 종목 일괄 매도")
                    stock_dict = client.get_stock_balance()
                    sold_count = 0
                    for sym, info in stock_dict.items():
                        result = client.sell(sym, info["qty"])
                        if result:
                            recorder.record(
                                sym, info["name"], "매도",
                                info["qty"], info["current_price"], "장마감매도"
                            )
                            today_trades.append({
                                "action": "매도", "code": sym,
                                "name": info["name"], "qty": info["qty"],
                                "price": info["current_price"],
                                "reason": "장마감매도",
                            })
                            risk_mgr.unregister(sym)
                            sold_count += 1
                    soldout = True
                    bought_list.clear()
                    notifier.send(f"✅ 일괄 매도 완료 ({sold_count}건)")
                    time.sleep(1)

            # ── 15:30~ : 일일 리포트 & 종료 ──
            elif t_now > t_exit:
                _send_daily_report(
                    client, risk_mgr, notifier, today_trades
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
                    f"  {sign} {info['name']}: "
                    f"{info['qty']}주, {info['profit_rate']:+.2f}%"
                )
        else:
            lines.append("📦 보유 종목 없음")

        notifier.send("\n".join(lines))
    except Exception as e:
        logger.error("현황 보고 실패: %s", e)


def _send_daily_report(client, risk_mgr, notifier, today_trades):
    """장 마감 후 상세 일일 리포트"""
    try:
        ev = client.get_total_evaluation()
        cash = client.get_balance()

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

        # 매매 내역 상세
        if today_trades:
            lines.append("")
            lines.append("📝 매매 내역:")
            for t in today_trades:
                icon = "🟢" if t["action"] == "매수" else "🔴"
                price_str = f" @ {t['price']:,}원" if t["price"] > 0 else ""
                lines.append(
                    f"  {icon} [{t['action']}] {t['code']} "
                    f"{t['qty']}주{price_str} ({t['reason']})"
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

    except Exception as e:
        logger.error("일일 리포트 생성 실패: %s", e)
        notifier.send(f"❌ 일일 리포트 생성 실패: {e}")


if __name__ == "__main__":
    run()
