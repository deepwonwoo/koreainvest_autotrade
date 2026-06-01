"""상태 영속화 — JSON 파일 기반(재시작 복구용)."""
from __future__ import annotations

import json
import datetime as dt
from pathlib import Path

STATE_DIR = Path("state")
KST = dt.timezone(dt.timedelta(hours=9))


def _path(name: str) -> Path:
    STATE_DIR.mkdir(parents=True, exist_ok=True)
    return STATE_DIR / name


def load_json(name: str, default=None):
    p = _path(name)
    if not p.exists():
        return default if default is not None else {}
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except Exception:
        return default if default is not None else {}


def save_json(name: str, data) -> None:
    _path(name).write_text(
        json.dumps(data, ensure_ascii=False, indent=2, default=str), encoding="utf-8"
    )


def now_kst() -> dt.datetime:
    return dt.datetime.now(KST)


def today_str() -> str:
    return now_kst().strftime("%Y-%m-%d")
