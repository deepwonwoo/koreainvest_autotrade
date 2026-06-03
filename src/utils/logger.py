"""로깅 설정 + 거래/이벤트 저널(학습용 데이터 축적)."""
from __future__ import annotations

import csv
import json
import logging
import datetime as dt
from pathlib import Path

KST = dt.timezone(dt.timedelta(hours=9))


def setup_logger(log_dir: str = "logs") -> None:
    Path(log_dir).mkdir(parents=True, exist_ok=True)
    today = dt.datetime.now(KST).strftime("%Y-%m-%d")
    root = logging.getLogger()
    root.setLevel(logging.INFO)
    root.handlers.clear()
    fmt = logging.Formatter("%(asctime)s [%(levelname)s] %(name)s: %(message)s",
                            datefmt="%Y-%m-%d %H:%M:%S")
    ch = logging.StreamHandler()
    ch.setFormatter(fmt)
    root.addHandler(ch)
    fh = logging.FileHandler(Path(log_dir) / f"{today}.log", encoding="utf-8")
    fh.setFormatter(fmt)
    root.addHandler(fh)


class Journal:
    """학습용 데이터 축적 — 거래·일일 스냅샷을 파일로."""

    def __init__(self, journal_dir: str = "journal"):
        self.dir = Path(journal_dir)
        self.dir.mkdir(parents=True, exist_ok=True)
        self.trades_csv = self.dir / "trades.csv"
        self.daily_jsonl = self.dir / "daily.jsonl"
        if not self.trades_csv.exists():
            with open(self.trades_csv, "w", newline="", encoding="utf-8") as f:
                csv.writer(f).writerow(
                    ["ts", "mode", "code", "name", "side", "qty", "price", "reason"])

    def trade(self, mode, code, name, side, qty, price, reason=""):
        ts = dt.datetime.now(KST).strftime("%Y-%m-%d %H:%M:%S")
        with open(self.trades_csv, "a", newline="", encoding="utf-8") as f:
            csv.writer(f).writerow([ts, mode, code, name, side, qty, price, reason])

    def daily(self, snapshot: dict):
        snapshot = {"ts": dt.datetime.now(KST).isoformat(), **snapshot}
        with open(self.daily_jsonl, "a", encoding="utf-8") as f:
            f.write(json.dumps(snapshot, ensure_ascii=False, default=str) + "\n")

    def archive(self, filename: str, record: dict):
        """임의 jsonl 아카이브에 ts와 함께 1줄 append (decisions/snapshots 등)."""
        rec = {"ts": dt.datetime.now(KST).isoformat(), **record}
        with open(self.dir / filename, "a", encoding="utf-8") as f:
            f.write(json.dumps(rec, ensure_ascii=False, default=str) + "\n")
