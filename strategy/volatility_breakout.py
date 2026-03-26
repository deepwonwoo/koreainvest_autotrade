"""
변동성 돌파 전략 (Volatility Breakout Strategy)
- 래리 윌리엄스의 변동성 돌파 전략 기반
- 목표가 = 시가 + (전일 고가 - 전일 저가) × K
- 현재가가 목표가를 돌파하면 매수
"""
import logging
from api.client import KoreaInvestClient

logger = logging.getLogger(__name__)


class VolatilityBreakoutStrategy:
    """변동성 돌파 전략"""

    def __init__(self, client: KoreaInvestClient, k: float = 0.5):
        """
        Args:
            client: 한국투자증권 API 클라이언트
            k: 변동성 계수 (0.3~0.7 권장, 기본 0.5)
        """
        self.client = client
        self.k = k
        self._target_cache: dict[str, float] = {}  # 종목별 목표가 캐시

    def get_target_price(self, code: str) -> float:
        """목표가 계산 (하루에 한 번만 계산하고 캐시)"""
        if code not in self._target_cache:
            self._target_cache[code] = self.client.get_target_price(code, self.k)
            logger.info(
                "[전략] %s 목표가: %s원 (K=%.2f)",
                code, f"{self._target_cache[code]:,.0f}", self.k
            )
        return self._target_cache[code]

    def should_buy(self, code: str) -> bool:
        """매수 신호: 현재가 > 목표가"""
        try:
            target = self.get_target_price(code)
            current = self.client.get_current_price(code)
            if current > target:
                logger.info(
                    "[매수 신호] %s: 현재가 %s > 목표가 %s",
                    code, f"{current:,}", f"{target:,.0f}"
                )
                return True
            return False
        except Exception as e:
            logger.error("[전략 오류] %s 매수 판단 실패: %s", code, e)
            return False

    def calculate_buy_qty(self, code: str, budget: float) -> int:
        """매수 수량 계산"""
        try:
            price = self.client.get_current_price(code)
            if price <= 0:
                return 0
            qty = int(budget // price)
            return qty
        except Exception as e:
            logger.error("[전략 오류] %s 수량 계산 실패: %s", code, e)
            return 0

    def clear_cache(self):
        """목표가 캐시 초기화 (매일 장 시작 전 호출)"""
        self._target_cache.clear()
        logger.info("[전략] 목표가 캐시 초기화")
