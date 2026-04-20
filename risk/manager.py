"""
리스크 관리 모듈 — v3
- 손절/익절 자동 처리
- 트레일링 스톱 (고점 추적, 고점 대비 N% 하락 시 매도)
- 변동성 기반 손절가 (시가 - 전일변동폭 × 계수) — 완화된 계수
- 트레일링 발동 최소 고점 조건 (TRAILING_MIN_PEAK)
- 일일 최대 손실 제한
"""
import logging
from api.client import KoreaInvestClient

logger = logging.getLogger(__name__)


class RiskManager:
    """리스크 관리 (트레일링 스톱 + 변동성 손절 포함) v3"""

    def __init__(self, config: dict, client: KoreaInvestClient):
        self.client = client
        self.stop_loss = config.get("STOP_LOSS", -0.03)                # -3%
        self.take_profit = config.get("TAKE_PROFIT", 0.05)             # +5%
        self.trailing_stop = config.get("TRAILING_STOP", -0.025)       # 고점 대비 -2.5%
        self.trailing_min_peak = config.get("TRAILING_MIN_PEAK", 0.02) # 최소 고점 2%
        self.max_daily_loss = config.get("MAX_DAILY_LOSS", -0.05)      # -5%
        self.vol_stop_factor = config.get("VOLATILITY_STOP_FACTOR", 0.5)
        self.initial_total = 0
        self._daily_loss_triggered = False

        # 트레일링 스톱용: 종목별 최고 수익률 기록
        self._peak_profit_rate: dict[str, float] = {}
        # 변동성 기반 손절가: 종목별 절대 가격
        self._volatility_stops: dict[str, float] = {}

    def set_initial_total(self, total: int):
        """당일 시작 총 평가금액 설정 (매일 장 시작 시 호출)"""
        self.initial_total = total
        self._daily_loss_triggered = False
        self._peak_profit_rate.clear()
        self._volatility_stops.clear()
        logger.info("[리스크] 당일 기준 총 평가금액: %s원", f"{total:,}")

    def register_buy(self, code: str, market_data: dict = None):
        """매수 시 트레일링 스톱 + 변동성 손절가 초기화

        Args:
            code: 종목코드
            market_data: should_buy()의 details 딕셔너리 (prev_high, prev_low, today_open 포함)
        """
        self._peak_profit_rate[code] = 0.0

        if market_data and all(k in market_data for k in ("prev_high", "prev_low", "today_open")):
            # 변동성 기반 손절가 = 시가 - (전일고가 - 전일저가) × factor
            vol_range = market_data["prev_high"] - market_data["prev_low"]
            vol_stop = market_data["today_open"] - vol_range * self.vol_stop_factor
            self._volatility_stops[code] = vol_stop
            name = self.client.get_stock_name(code)
            logger.info(
                "[리스크] %s(%s) 트레일링+변동성 손절 시작 (변동성 손절가: %s원)",
                name, code, f"{vol_stop:,.0f}"
            )
        else:
            name = self.client.get_stock_name(code)
            logger.info("[리스크] %s(%s) 트레일링 스톱 추적 시작", name, code)

    def unregister(self, code: str):
        """종목 매도 후 추적 기록 제거"""
        self._peak_profit_rate.pop(code, None)
        self._volatility_stops.pop(code, None)

    def is_daily_loss_exceeded(self) -> bool:
        """일일 최대 손실 초과 여부"""
        if self._daily_loss_triggered:
            return True
        if self.initial_total <= 0:
            return False
        try:
            ev = self.client.get_total_evaluation()
            current_total = ev["total_eval"]
            daily_return = (current_total - self.initial_total) / self.initial_total
            if daily_return <= self.max_daily_loss:
                self._daily_loss_triggered = True
                logger.warning(
                    "[리스크] 일일 최대 손실 초과! (%.2f%% <= %.2f%%)",
                    daily_return * 100, self.max_daily_loss * 100
                )
                return True
        except Exception as e:
            logger.error("[리스크] 일일 손실 확인 실패: %s", e)
        return False

    def check_stop_loss_take_profit(self) -> list[dict]:
        """보유 종목의 손절/익절/트레일링/변동성 손절 대상 반환.

        우선순위:
        1. 고정 손절 (-3%): 가장 긴급한 방어
        2. 변동성 기반 손절: 현재가 < 변동성 손절가
        3. 트레일링 스톱: 고점(≥2%) 대비 -2.5% 하락
        4. 고정 익절 (+5%): 트레일링 미등록 종목용 백업

        Returns: [{"code": str, "qty": int, "reason": str, "name": str}, ...]
        """
        sell_targets = []
        try:
            stocks = self.client.get_stock_balance()
            for code, info in stocks.items():
                profit_rate = info["profit_rate"] / 100  # API는 %단위
                current_price = info["current_price"]
                stock_name = info["name"]

                # ── 1. 고정 손절 체크 (최우선) ──
                if profit_rate <= self.stop_loss:
                    sell_targets.append({
                        "code": code,
                        "qty": info["qty"],
                        "name": stock_name,
                        "reason": f"손절 ({profit_rate:.2%})",
                    })
                    logger.warning(
                        "[리스크] 손절 대상: %s (%s) 수익률 %.2f%%",
                        stock_name, code, profit_rate * 100
                    )
                    continue

                # ── 2. 변동성 기반 손절 체크 ──
                if code in self._volatility_stops:
                    vol_stop = self._volatility_stops[code]
                    if current_price > 0 and current_price <= vol_stop:
                        sell_targets.append({
                            "code": code,
                            "qty": info["qty"],
                            "name": stock_name,
                            "reason": (
                                f"변동성 손절 "
                                f"(현재 {current_price:,} ≤ 손절가 {vol_stop:,.0f})"
                            ),
                        })
                        logger.warning(
                            "[리스크] 변동성 손절: %s (%s) 현재가 %s ≤ %s",
                            stock_name, code,
                            f"{current_price:,}", f"{vol_stop:,.0f}"
                        )
                        continue

                # ── 3. 트레일링 스톱 체크 ──
                if code in self._peak_profit_rate:
                    # 고점 갱신
                    if profit_rate > self._peak_profit_rate[code]:
                        self._peak_profit_rate[code] = profit_rate
                        logger.debug(
                            "[리스크] %s 고점 갱신: %.2f%%", code, profit_rate * 100
                        )

                    peak = self._peak_profit_rate[code]

                    # 트레일링 발동 조건: 고점이 trailing_min_peak 이상이었을 때
                    if peak >= self.trailing_min_peak:
                        drop_from_peak = profit_rate - peak
                        if drop_from_peak <= self.trailing_stop:
                            sell_targets.append({
                                "code": code,
                                "qty": info["qty"],
                                "name": stock_name,
                                "reason": (
                                    f"트레일링 스톱 "
                                    f"(고점 {peak:.2%} → 현재 {profit_rate:.2%}, "
                                    f"하락폭 {drop_from_peak:.2%})"
                                ),
                            })
                            logger.info(
                                "[리스크] 트레일링 스톱: %s (%s) 고점 %.2f%% → %.2f%%",
                                stock_name, code, peak * 100, profit_rate * 100
                            )
                            continue

                # ── 4. 고정 익절 체크 (트레일링이 없는 종목용 백업) ──
                if code not in self._peak_profit_rate:
                    if profit_rate >= self.take_profit:
                        sell_targets.append({
                            "code": code,
                            "qty": info["qty"],
                            "name": stock_name,
                            "reason": f"익절 ({profit_rate:.2%})",
                        })
                        logger.info(
                            "[리스크] 익절 대상: %s (%s) 수익률 %.2f%%",
                            stock_name, code, profit_rate * 100
                        )

        except Exception as e:
            logger.error("[리스크] 손절/익절 체크 실패: %s", e)
        return sell_targets

    def reset_daily(self):
        """일일 리스크 상태 초기화"""
        self._daily_loss_triggered = False
        self._peak_profit_rate.clear()
        self._volatility_stops.clear()
