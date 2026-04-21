"""
변동성 돌파 전략 (Volatility Breakout Strategy) — v4.2

핵심 공식: 목표가 = 시가 + (전일 고가 - 전일 저가) × K

필터 체인 (모두 통과해야 매수):
1. 변동성 돌파: 현재가 > 목표가
2. 최소 돌파 강도: 현재가 > 목표가 × (1 + MIN_BREAKOUT_RATIO)
3. 거래량 필터: 시간 보정 거래량 ≥ 전일 거래량 × N배
4. 5일 이동평균 추세: 현재가 > 5일 MA
5. 시가 대비 상한: 시가 대비 +X% 이상 급등 시 매수 금지
6. 호가 스프레드: 매수/매도 호가 차이 > N% 이면 유동성 부족으로 매수 금지 (v4.2)
7. 매수 마감 시간: BUY_CUTOFF_HOUR 이후 신규 매수 금지
8. 장 초반 매수 금지: 09:00 + BUY_START_MINUTE 후부터 매수 허용

v4 개선:
- 장 초반 매수 금지 (BUY_START_MINUTE, 기본 15분)
- 시가 대비 상한 7% (기존 5%)

v3 개선:
- 최소 돌파 강도 필터 (가짜 돌파 방지)
- 매수 마감 시간 필터 (수익 실현 시간 확보)
- TTL 기반 시장 데이터 캐시 (5분마다 갱신)
"""
import time
import datetime
import logging
from api.client import KoreaInvestClient

logger = logging.getLogger(__name__)


class VolatilityBreakoutStrategy:
    """변동성 돌파 전략 (필터 강화 v4)"""

    def __init__(self, client: KoreaInvestClient, config: dict):
        self.client = client
        self.k = config.get("VOLATILITY_K", 0.4)
        self.volume_ratio = config.get("VOLUME_FILTER_RATIO", 1.5)
        self.max_buy_from_open = config.get("MAX_BUY_FROM_OPEN", 0.05)
        self.min_breakout_ratio = config.get("MIN_BREAKOUT_RATIO", 0.003)
        self.buy_cutoff_hour = config.get("BUY_CUTOFF_HOUR", 14)
        self.buy_start_minute = config.get("BUY_START_MINUTE", 15)
        self._market_data_ttl = config.get("MARKET_DATA_TTL", 300)  # 5분
        self.max_spread_rate = config.get("MAX_SPREAD_RATE", 0.005)  # 호가 스프레드 0.5%

        self._target_cache: dict[str, float] = {}
        # TTL 기반 캐시: {code: (data_dict, cached_timestamp)}
        self._market_data_cache: dict[str, tuple[dict, float]] = {}

    def _get_market_data(self, code: str) -> dict:
        """시장 데이터 조회 (TTL 기반 캐시 — 설정 주기마다 갱신)"""
        now = time.monotonic()
        if code in self._market_data_cache:
            data, cached_at = self._market_data_cache[code]
            if now - cached_at < self._market_data_ttl:
                return data
        data = self.client.get_market_data(code)
        self._market_data_cache[code] = (data, now)
        return data

    def get_target_price(self, code: str) -> float:
        """목표가 계산 (하루에 한 번만 계산하고 캐시)"""
        if code not in self._target_cache:
            self._target_cache[code] = self.client.get_target_price(code, self.k)
            name = self.client.get_stock_name(code)
            logger.info(
                "[전략] %s(%s) 목표가: %s원 (K=%.2f)",
                name, code, f"{self._target_cache[code]:,.0f}", self.k
            )
        return self._target_cache[code]

    def should_buy(self, code: str) -> dict:
        """매수 신호 판단 (6단계 필터).

        Returns:
            {"signal": bool, "reason": str, "details": dict, "price": int}
        """
        try:
            # ── 필터 0a: 장 초반 매수 금지 (API 호출 없이 즉시 판단) ──
            now = datetime.datetime.now()
            market_open = now.replace(hour=9, minute=0, second=0, microsecond=0)
            minutes_since_open = max((now - market_open).total_seconds() / 60, 0)
            if minutes_since_open < self.buy_start_minute:
                return {
                    "signal": False,
                    "reason": f"장 초반 매수 금지 (09:{self.buy_start_minute:02d} 이후 허용)",
                    "details": {}, "price": 0,
                }

            # ── 필터 0b: 매수 마감 시간 체크 ──
            if now.hour >= self.buy_cutoff_hour:
                return {
                    "signal": False,
                    "reason": f"매수 마감 ({self.buy_cutoff_hour}시 이후)",
                    "details": {}, "price": 0,
                }

            # 현재가를 먼저 조회 (종목명 캐시도 함께 저장됨)
            current = self.client.get_current_price(code)
            target = self.get_target_price(code)

            # ── 필터 1: 변동성 돌파 (가장 빈번한 거부 → 먼저 체크) ──
            if current <= target:
                return {
                    "signal": False, "reason": "목표가 미달",
                    "details": {"current": current, "target": target},
                    "price": current,
                }

            # ── 필터 2: 최소 돌파 강도 (가짜 돌파 방지) ──
            breakout_strength = (current - target) / target if target > 0 else 0
            if breakout_strength < self.min_breakout_ratio:
                name = self.client.get_stock_name(code)
                return {
                    "signal": False,
                    "reason": (
                        f"돌파 강도 부족 "
                        f"({name} +{breakout_strength:.2%} < +{self.min_breakout_ratio:.1%})"
                    ),
                    "details": {"current": current, "target": target,
                                "breakout_strength": breakout_strength},
                    "price": current,
                }

            # 목표가 + 최소 돌파 통과 시에만 시장 데이터 조회 (API 호출 최소화)
            market = self._get_market_data(code)

            details = {
                "current": current,
                "target": target,
                "breakout_strength": breakout_strength,
                "today_open": market["today_open"],
                "volume_ratio": (market["current_volume"] / market["prev_volume"]
                                 if market["prev_volume"] > 0 else 0),
                "ma5": market["ma5"],
                "rise_from_open": ((current - market["today_open"]) / market["today_open"]
                                   if market["today_open"] > 0 else 0),
                "prev_high": market["prev_high"],
                "prev_low": market["prev_low"],
            }

            # ── 필터 3: 거래량 필터 (시간 보정) ──
            if market["prev_volume"] > 0:
                raw_vol_ratio = market["current_volume"] / market["prev_volume"]

                # 장 경과 시간 비율 (09:00~15:30 = 390분)
                market_open = now.replace(hour=9, minute=0, second=0, microsecond=0)
                elapsed_min = max((now - market_open).total_seconds() / 60, 1)
                time_ratio = min(elapsed_min / 390.0, 1.0)

                adj_vol_ratio = raw_vol_ratio / time_ratio if time_ratio > 0 else 0
                details["volume_ratio"] = adj_vol_ratio

                if adj_vol_ratio < self.volume_ratio:
                    return {
                        "signal": False,
                        "reason": (
                            f"거래량 부족 "
                            f"(보정 {adj_vol_ratio:.1f}x < {self.volume_ratio}x, "
                            f"원본 {raw_vol_ratio:.1f}x)"
                        ),
                        "details": details, "price": current,
                    }
            else:
                return {
                    "signal": False, "reason": "전일 거래량 데이터 없음",
                    "details": details, "price": current,
                }

            # ── 필터 4: 5일 이동평균 추세 ──
            if market["ma5"] > 0 and current < market["ma5"]:
                return {
                    "signal": False,
                    "reason": f"이평선 하회 (현재 {current:,} < MA5 {market['ma5']:,.0f})",
                    "details": details, "price": current,
                }

            # ── 필터 5: 시가 대비 상한 제한 ──
            if market["today_open"] > 0:
                rise = (current - market["today_open"]) / market["today_open"]
                if rise > self.max_buy_from_open:
                    return {
                        "signal": False,
                        "reason": f"시가 대비 과열 (+{rise:.1%} > +{self.max_buy_from_open:.0%})",
                        "details": details, "price": current,
                    }

            # ── 필터 6: 호가 스프레드 (유동성 체크, v4.2) ──
            try:
                asking = self.client.get_asking_price(code)
                if asking:
                    details["spread_rate"] = asking.get("spread_rate", 0)
                    details["bid_ask_ratio"] = asking.get("bid_ask_ratio", 0)
                    details["bid1_qty"] = asking.get("bid1_qty", 0)
                    details["ask1_qty"] = asking.get("ask1_qty", 0)
                    if asking.get("spread_rate", 0) > self.max_spread_rate:
                        name = self.client.get_stock_name(code)
                        return {
                            "signal": False,
                            "reason": (
                                f"호가 스프레드 과대 "
                                f"({name} {asking['spread_rate']:.2%} > {self.max_spread_rate:.1%})"
                            ),
                            "details": details, "price": current,
                        }
            except Exception:
                pass  # 호가 조회 실패 시 필터 스킵 (매수 기회 놓치지 않음)

            # ── 모든 필터 통과: 매수 신호! ──
            name = self.client.get_stock_name(code)
            logger.info(
                "[매수 신호] %s(%s): 현재가 %s > 목표가 %s (+%.2f%%), "
                "거래량 %.1fx, MA5 %s, 시가대비 +%.1f%%, "
                "스프레드 %.2f%%, 매수세 %.1f",
                name, code, f"{current:,}", f"{target:,.0f}",
                breakout_strength * 100,
                details["volume_ratio"], f"{market['ma5']:,.0f}",
                details["rise_from_open"] * 100,
                details.get("spread_rate", 0) * 100,
                details.get("bid_ask_ratio", 0),
            )
            return {
                "signal": True,
                "reason": f"변동성 돌파(+{breakout_strength:.1%}) + 거래량 + 추세",
                "details": details, "price": current,
            }

        except Exception as e:
            logger.error("[전략 오류] %s 매수 판단 실패: %s", code, e)
            return {"signal": False, "reason": f"오류: {e}", "details": {}, "price": 0}

    def calculate_buy_qty(self, code: str, budget: float, price: int = 0) -> int:
        """매수 수량 계산. price가 주어지면 API 재호출 없이 사용."""
        try:
            if price <= 0:
                price = self.client.get_current_price(code)
            if price <= 0:
                return 0
            qty = int(budget // price)
            return qty
        except Exception as e:
            logger.error("[전략 오류] %s 수량 계산 실패: %s", code, e)
            return 0

    def clear_cache(self):
        """목표가 및 시장데이터 캐시 초기화 (매일 장 시작 전 호출)"""
        self._target_cache.clear()
        self._market_data_cache.clear()
        logger.info("[전략] 목표가/시장데이터 캐시 초기화")
