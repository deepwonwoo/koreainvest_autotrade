"""
알림 모듈 (Discord 웹훅)
"""
import datetime
import logging
import requests

logger = logging.getLogger(__name__)


class Notifier:
    """Discord 웹훅 알림 + 콘솔 출력"""

    def __init__(self, webhook_url: str = ""):
        self.webhook_url = webhook_url
        self.enabled = bool(webhook_url)
        if not self.enabled:
            logger.info("[알림] Discord 웹훅 미설정 → 콘솔 출력만 사용")

    def send(self, msg: str):
        """메시지 전송 (Discord + 콘솔)"""
        timestamp = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        full_msg = f"[{timestamp}] {msg}"
        logger.info(full_msg)

        if self.enabled:
            try:
                requests.post(
                    self.webhook_url,
                    json={"content": full_msg},
                    timeout=5,
                )
            except Exception as e:
                logger.error("[알림] Discord 전송 실패: %s", e)

    def send_daily_report(self, data: dict):
        """일일 리포트 전송"""
        lines = [
            "📊 === 일일 리포트 ===",
            f"💰 총 평가금액: {data.get('total_eval', 0):,}원",
            f"📈 주식 평가액: {data.get('stock_eval', 0):,}원",
            f"{'📈' if data.get('profit_loss', 0) >= 0 else '📉'} "
            f"평가 손익: {data.get('profit_loss', 0):,}원",
            f"💵 현금 잔고: {data.get('cash', 0):,}원",
            "========================",
        ]
        self.send("\n".join(lines))
