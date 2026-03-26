"""
로깅 설정
- 콘솔 + 일별 파일 로깅
- 매매 기록 CSV 저장
"""
import os
import csv
import logging
import datetime


def setup_logger(log_dir: str = "logs") -> logging.Logger:
    """로거 설정: 콘솔 + 파일 동시 출력"""
    os.makedirs(log_dir, exist_ok=True)

    today = datetime.date.today().strftime("%Y-%m-%d")
    log_file = os.path.join(log_dir, f"{today}.log")

    # 루트 로거 설정
    root_logger = logging.getLogger()
    root_logger.setLevel(logging.INFO)

    # 기존 핸들러 제거 (중복 방지)
    root_logger.handlers.clear()

    formatter = logging.Formatter(
        "%(asctime)s [%(levelname)s] %(name)s: %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )

    # 콘솔 핸들러
    console = logging.StreamHandler()
    console.setFormatter(formatter)
    root_logger.addHandler(console)

    # 파일 핸들러
    file_handler = logging.FileHandler(log_file, encoding="utf-8")
    file_handler.setFormatter(formatter)
    root_logger.addHandler(file_handler)

    return root_logger


class TradeRecorder:
    """매매 기록 CSV 저장"""

    def __init__(self, record_dir: str = "records"):
        os.makedirs(record_dir, exist_ok=True)
        today = datetime.date.today().strftime("%Y-%m-%d")
        self.filepath = os.path.join(record_dir, f"{today}.csv")
        self._init_file()

    def _init_file(self):
        """CSV 파일 초기화 (헤더 작성)"""
        if not os.path.exists(self.filepath):
            with open(self.filepath, "w", newline="", encoding="utf-8") as f:
                writer = csv.writer(f)
                writer.writerow([
                    "시각", "종목코드", "종목명", "구분",
                    "수량", "가격", "사유",
                ])

    def record(self, code: str, name: str, action: str,
               qty: int, price: int, reason: str = ""):
        """매매 기록 추가"""
        now = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        with open(self.filepath, "a", newline="", encoding="utf-8") as f:
            writer = csv.writer(f)
            writer.writerow([now, code, name, action, qty, price, reason])
