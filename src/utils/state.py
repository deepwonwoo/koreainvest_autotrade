"""상태 영속화 — JSON 파일 기반(재시작 복구용)."""
from __future__ import annotations

import json
import datetime as dt
from pathlib import Path

STATE_DIR = Path("state")
KST = dt.timezone(dt.timedelta(hours=9))

# PAPER(dryrun) 실행이 LIVE 상태·학습데이터를 오염시키지 않도록 스코프 분리.
# 공유 입력(AI 결정·시장 스냅샷·킬스위치)은 모드 무관 루트 유지.
_SCOPE = ""  # "" = LIVE(루트) | "paper" = state/paper/
_SHARED = {"decision.json", "market_snapshot.json", "HALT"}


def set_scope(scope: str) -> None:
    """trader가 모드 진입 시 호출: live → "", paper(dryrun) → "paper"."""
    global _SCOPE
    _SCOPE = scope or ""


def _path(name: str) -> Path:
    base = STATE_DIR if (not _SCOPE or name in _SHARED) else STATE_DIR / _SCOPE
    base.mkdir(parents=True, exist_ok=True)
    return base / name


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
