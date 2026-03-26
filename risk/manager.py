"""
리스크 관리 모듈
- 손절/익절 자동 처리
- 일일 최대 손실 제한
- 포지션 사이즈 관리
"""
import logging
from api.client import KoreaInvestClient

logger = logging.getLogger(__name__)


class RiskManager:
    """리스크 관리"""

    def __init__(self, config: dict, client: KoreaInvestClient):
        self.client = client
        self.stop_loss = config.get("STOP_LOSS", -0.03)       # -3%
        self.take_profit = config.get("TAKE_PROFIT", 0.05)    # +5%
        self.max_daily_loss = config.get("MAX_DAILY_LOSS", -0.05)  # -5%
        self.initial_total = 0  # 당일 시작 총 평가금액
        self._daily_loss_triggered = False

    def set_initial_total(self, total: int):
        """당일 시작 총 평가금액 설정 (매일 장 시작 시 호출)"""
        self.initial_total = total
        self._daily_loss_triggered = False
        logger.info("[리스크] 당일 기준 총 평가금액: %s원", f"{total:,}")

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
        """보유 종목의 손절/익절 대상 반환
        Returns: [{"code": str, "qty": int, "reason": str}, ...]
        """
        sell_targets = []
        try:
            stocks = self.client.get_stock_balance()
            for code, info in stocks.items():
                profit_rate = info["profit_rate"] / 100  # API는 %단위
                if profit_rate <= self.stop_loss:
                    sell_targets.append({
                        "code": code,
                        "qty": info["qty"],
                        "reason": f"손절 ({profit_rate:.2%})",
                    })
                    logger.warning(
                        "[리스크] 손절 대상: %s (%s) 수익률 %.2f%%",
                        info["name"], code, profit_rate * 100
                    )
                elif profit_rate >= self.take_profit:
                    sell_targets.append({
                        "code": code,
                        "qty": info["qty"],
                        "reason": f"익절 ({profit_rate:.2%})",
                    })
                    logger.info(
                        "[리스크] 익절 대상: %s (%s) 수익률 %.2f%%",
                        info["name"], code, profit_rate * 100
                    )
        except Exception as e:
            logger.error("[리스크] 손절/익절 체크 실패: %s", e)
        return sell_targets

    def reset_daily(self):
        """일일 리스크 상태 초기화"""
        self._daily_loss_triggered = False
