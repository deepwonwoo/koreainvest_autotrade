"""
변동성 돌파 전략 (Volatility Breakout Strategy) — 강화 버전 v2
- 래리 윌리엄스의 변동성 돌파 전략 기반
- 목표가 = 시가 + (전일 고가 - 전일 저가) × K
- 현재가가 목표가를 돌파하면 매수

필터:
1. 거래량 필터: 당일 거래량 ≥ 전일 거래량 × N배
2. 5일 이동평균 추세 필터: 현재가 > 5일 MA
3. 시가 대비 상한 제한: 시가 대비 +X% 이상 급등 시 매수 금지

v2 개선:
- TTL 기반 시장 데이터 캐시 (5분마다 갱신, 실시간 거래량 반영)
- 중복 API 호출 제거 (should_buy 결과에 현재가 포함)
"""
import time
import logging
from api.client import KoreaInvestClient

logger = logging.getLogger(__name__)


class VolatilityBreakoutStrategy:
    """변동성 돌파 전략 (필터 강화 + TTL 캐시)"""

    def __init__(self, client: KoreaInvestClient, config: dict):
        self.client = client
        self.k = config.get("VOLATILITY_K", 0.4)
        self.volume_ratio = config.get("VOLUME_FILTER_RATIO", 1.5)
        self.max_buy_from_open = config.get("MAX_BUY_FROM_OPEN", 0.05)
        self._market_data_ttl = config.get("MARKET_DATA_TTL", 300)  # 5분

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
            logger.info(
                "[전략] %s 목표가: %s원 (K=%.2f)",
                code, f"{self._target_cache[code]:,.0f}", self.k
            )
        return self._target_cache[code]

    def should_buy(self, code: str) -> dict:
        """매수 신호 판단 (복합 필터 적용).

        Returns:
            {"signal": bool, "reason": str, "details": dict, "price": int}
            - signal=True이면 매수, False이면 매수 금지
            - reason: 판단 사유 (로깅/알림용)
            - details: 상세 수치 (디버깅용 + 리스크 매니저 전달용)
            - price: 판단 시점의 현재가 (재호출 불필요)
        """
        try:
            target = self.get_target_price(code)
            current = self.client.get_current_price(code)

            # ── 필터 1: 변동성 돌파 (가장 빈번한 거부 → 먼저 체크) ──
            if current <= target:
                return {
                    "signal": False, "reason": "목표가 미달",
                    "details": {"current": current, "target": target},
                    "price": current,
                }

            # 목표가 돌파 시에만 시장 데이터 조회 (API 호출 최소화)
            market = self._get_market_data(code)

            details = {
                "current": current,
                "target": target,
                "today_open": market["today_open"],
                "volume_ratio": (market["current_volume"] / market["prev_volume"]
                                 if market["prev_volume"] > 0 else 0),
                "ma5": market["ma5"],
                "rise_from_open": ((current - market["today_open"]) / market["today_open"]
                                   if market["today_open"] > 0 else 0),
                "prev_high": market["prev_high"],
                "prev_low": market["prev_low"],
            }

            # ── 필터 2: 거래량 필터 ──
            if market["prev_volume"] > 0:
                vol_ratio = market["current_volume"] / market["prev_volume"]
                if vol_ratio < self.volume_ratio:
                    return {
                        "signal": False,
                        "reason": f"거래량 부족 ({vol_ratio:.1f}x < {self.volume_ratio}x)",
                        "details": details, "price": current,
                    }
            else:
                return {
                    "signal": False, "reason": "전일 거래량 데이터 없음",
                    "details": details, "price": current,
                }

            # ── 필터 3: 5일 이동평균 추세 ──
            if market["ma5"] > 0 and current < market["ma5"]:
                return {
                    "signal": False,
                    "reason": f"이평선 하회 (현재 {current:,} < MA5 {market['ma5']:,.0f})",
                    "details": details, "price": current,
                }

            # ── 필터 4: 시가 대비 상한 제한 ──
            if market["today_open"] > 0:
                rise = (current - market["today_open"]) / market["today_open"]
                if rise > self.max_buy_from_open:
                    return {
                        "signal": False,
                        "reason": f"시가 대비 과열 (+{rise:.1%} > +{self.max_buy_from_open:.0%})",
                        "details": details, "price": current,
                    }

            # ── 모든 필터 통과: 매수 신호! ──
            logger.info(
                "[매수 신호] %s: 현재가 %s > 목표가 %s, "
                "거래량 %.1fx, MA5 %s, 시가대비 +%.1f%%",
                code, f"{current:,}", f"{target:,.0f}",
                details["volume_ratio"], f"{market['ma5']:,.0f}",
                details["rise_from_open"] * 100
            )
            return {
                "signal": True,
                "reason": "변동성 돌파 + 거래량 + 추세 확인",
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
