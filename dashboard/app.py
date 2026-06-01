"""
대시보드 v2 — 상태파일 기반(라이브 API 호출/키 노출 0).
trader가 남긴 state/positions.json, decision.json, journal/trades.csv 를 읽어 표시.
실행: python dashboard/app.py  → http://<이PC IP>:5000
보안: 집 네트워크(LAN) 노출. 외부 인터넷에 포트포워딩하지 말 것.
"""
from __future__ import annotations

import csv
import json
from pathlib import Path

from flask import Flask, jsonify, render_template

ROOT = Path(__file__).resolve().parents[1]
app = Flask(__name__)


def _load_json(rel: str, default=None):
    p = ROOT / rel
    if not p.exists():
        return default
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except Exception:
        return default


def _recent_trades(n: int = 20) -> list[dict]:
    p = ROOT / "journal" / "trades.csv"
    if not p.exists():
        return []
    with open(p, encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    return rows[-n:][::-1]


@app.route("/")
def index():
    return render_template("index.html")


@app.route("/api/state")
def state():
    snap = _load_json("state/positions.json", {}) or {}
    dec = _load_json("state/decision.json", None)
    snapshot_market = _load_json("state/market_snapshot.json", {}) or {}
    return jsonify({
        "snapshot": snap,
        "decision": dec,
        "market": snapshot_market,
        "trades": _recent_trades(),
    })


if __name__ == "__main__":
    # 0.0.0.0 = 같은 집 네트워크의 다른 기기(폰/노트북)에서도 접속 가능
    app.run(host="0.0.0.0", port=5000, debug=False)
