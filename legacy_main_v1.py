#!/usr/bin/env python3
"""
한국투자증권 주식 자동매매 프로그램
- 변동성 돌파 전략 기반 데이 트레이딩
- 09:00~09:05 : 전일 잔여 종목 매도
- 09:05~15:15 : 전략 기반 매수
- 15:15~15:20 : 보유 종목 일괄 매도
- 15:20~       : 일일 리포트 후 종료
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


def run():
    """메인 트레이딩 루프"""
    # ── 초기화 ──
    setup_logger()
    config = load_config()
    client = KoreaInvestClient(config)
    strategy = VolatilityBreakoutStrategy(client, k=config.get("VOLATILITY_K", 0.5))
    risk_mgr = RiskManager(config, client)
    notifier = Notifier(config.get("DISCORD_WEBHOOK_URL", ""))
    recorder = TradeRecorder()

    symbol_list = config.get("SYMBOL_LIST", [])
    target_buy_count = config.get("TARGET_BUY_COUNT", 3)
    buy_percent = config.get("BUY_PERCENT", 0.33)

    bought_list: list[str] = []   # 오늘 매수 완료 종목
    soldout = False               # 전일 잔여 매도 완료 여부

    notifier.send("🚀 === 국내 주식 자동매매 프로그램 시작 ===")

    # 보유 현금 / 주식 조회
    try:
        total_cash = client.get_balance()
        stock_dict = client.get_stock_balance()
        ev = client.get_total_evaluation()
        risk_mgr.set_initial_total(ev["total_eval"])
        notifier.send(f"💵 주문 가능 현금: {total_cash:,}원")

        # 이미 보유 중인 종목은 bought_list에 추가
        for sym in stock_dict:
            bought_list.append(sym)
        if stock_dict:
            notifier.send(f"📦 보유 종목: {list(stock_dict.keys())}")

        buy_amount = total_cash * buy_percent  # 종목별 매수 금액
        notifier.send(f"💰 종목당 매수 금액: {buy_amount:,.0f}원")
    except Exception as e:
        notifier.send(f"❌ 초기화 실패: {e}")
        return

    # ── 트레이딩 루프 ──
    while True:
        try:
            t_now = datetime.datetime.now()
            today = t_now.weekday()

            # 주말 체크
            if today in (5, 6):
                notifier.send("📅 주말이므로 프로그램을 종료합니다.")
                break

            # 시간대 정의
            t_open = t_now.replace(hour=9, minute=0, second=0, microsecond=0)
            t_start = t_now.replace(hour=9, minute=5, second=0, microsecond=0)
            t_sell = t_now.replace(hour=15, minute=15, second=0, microsecond=0)
            t_exit = t_now.replace(hour=15, minute=20, second=0, microsecond=0)

            # ── 09:00~09:05 : 전일 잔여 종목 매도 ──
            if t_open < t_now < t_start and not soldout:
                notifier.send("🔄 전일 잔여 종목 매도 시작")
                stock_dict = client.get_stock_balance()
                for sym, info in stock_dict.items():
                    result = client.sell(sym, info["qty"])
                    if result:
                        recorder.record(sym, info["name"], "매도",
                                        info["qty"], info["current_price"], "전일잔여")
                soldout = True
                bought_list.clear()
                strategy.clear_cache()
                # 매도 후 현금 재조회
                time.sleep(2)
                total_cash = client.get_balance()
                buy_amount = total_cash * buy_percent

            # ── 09:05~15:15 : 매수 + 리스크 관리 ──
            if t_start < t_now < t_sell:

                # 일일 최대 손실 체크
                if risk_mgr.is_daily_loss_exceeded():
                    notifier.send("⛔ 일일 최대 손실 초과 — 매매 중단")
                    time.sleep(60)
                    continue

                # 손절/익절 체크 (매 루프마다)
                sell_targets = risk_mgr.check_stop_loss_take_profit()
                for target in sell_targets:
                    result = client.sell(target["code"], target["qty"])
                    if result:
                        notifier.send(
                            f"🛑 {target['reason']}: {target['code']} {target['qty']}주"
                        )
                        recorder.record(
                            target["code"], "", "매도",
                            target["qty"], 0, target["reason"]
                        )
                        if target["code"] in bought_list:
                            bought_list.remove(target["code"])

                # 매수 로직
                for sym in symbol_list:
                    if len(bought_list) >= target_buy_count:
                        break
                    if sym in bought_list:
                        continue

                    if strategy.should_buy(sym):
                        buy_qty = strategy.calculate_buy_qty(sym, buy_amount)
                        if buy_qty > 0:
                            current_price = client.get_current_price(sym)
                            notifier.send(
                                f"📈 매수 시도: {sym} {buy_qty}주 "
                                f"(현재가 {current_price:,}원)"
                            )
                            result = client.buy(sym, buy_qty)
                            if result:
                                soldout = False
                                bought_list.append(sym)
                                recorder.record(
                                    sym, "", "매수",
                                    buy_qty, current_price, "변동성돌파"
                                )
                    time.sleep(1)  # API 호출 제한 방지

                # 30분마다 잔고 로깅
                if t_now.minute % 30 == 0 and t_now.second <= 5:
                    stock_dict = client.get_stock_balance()
                    if stock_dict:
                        for code, info in stock_dict.items():
                            logger.info(
                                "보유: %s(%s) %d주 수익률 %.2f%%",
                                info["name"], code, info["qty"],
                                info["profit_rate"]
                            )
                    time.sleep(5)

                time.sleep(3)  # 메인 루프 주기: 3초

            # ── 15:15~15:20 : 보유 종목 일괄 매도 ──
            elif t_sell < t_now < t_exit:
                if not soldout:
                    notifier.send("🔔 장 마감 전 보유 종목 일괄 매도")
                    stock_dict = client.get_stock_balance()
                    for sym, info in stock_dict.items():
                        result = client.sell(sym, info["qty"])
                        if result:
                            recorder.record(
                                sym, info["name"], "매도",
                                info["qty"], info["current_price"], "장마감매도"
                            )
                    soldout = True
                    bought_list.clear()
                    time.sleep(1)

            # ── 15:20~ : 일일 리포트 & 종료 ──
            elif t_now > t_exit:
                try:
                    ev = client.get_total_evaluation()
                    cash = client.get_balance()
                    ev["cash"] = cash
                    notifier.send_daily_report(ev)
                except Exception as e:
                    logger.error("일일 리포트 생성 실패: %s", e)

                notifier.send("🏁 프로그램을 종료합니다.")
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
            time.sleep(10)  # 오류 발생 시 10초 대기 후 재시도


if __name__ == "__main__":
    run()
