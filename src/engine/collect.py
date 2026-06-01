"""
레짐 입력 데이터 수집 → state/market_snapshot.json.
Cowork(AI)가 이 스냅샷을 읽고 decision.json 을 작성한다.
KIS(국내) + yfinance(미국, 선택) 사용. yfinance 없으면 국내만으로 동작.
"""
from __future__ import annotations

import datetime as dt
import logging

from src.kis.client import KISClient
from src.data.history import get_history
from src.regime.regime import confirmed_regime, raw_regime
from src.data.indicators import sma
from src.utils import state

logger = logging.getLogger(__name__)
KST = dt.timezone(dt.timedelta(hours=9))


def _us_data():
    """미국 지수·VIX (yfinance). 없으면 빈 dict."""
    try:
        import yfinance as yf
    except ImportError:
        logger.info("[collect] yfinance 미설치 → 미국지표 생략 (pip install yfinance)")
        return {}
    out = {}
    tickers = {"sp500": "^GSPC", "nasdaq": "^IXIC", "nasdaq_fut": "NQ=F", "vix": "^VIX"}
    try:
        for k, t in tickers.items():
            h = yf.Ticker(t).history(period="1mo")
            if len(h) >= 2:
                last, prev = h["Close"].iloc[-1], h["Close"].iloc[-2]
                out[k] = {"last": round(float(last), 2),
                          "change_pct": round(float(last / prev - 1) * 100, 2)}
    except Exception as e:  # noqa: BLE001
        logger.warning("[collect] 미국지표 수집 실패: %s", e)
    return out


def collect_market(cfg: dict) -> dict:
    client = KISClient(cfg["secrets"], enable_orders=False)
    end = dt.datetime.now(KST).strftime("%Y%m%d")
    start = (dt.datetime.now(KST) - dt.timedelta(days=500)).strftime("%Y%m%d")

    etf = cfg["strategy"].get("etf_code", "069500")
    df = get_history(client, etf, start, end)
    close = df.set_index("date")["close"].astype(float)
    level = int(confirmed_regime(close, cfg).iloc[-1])
    raw = int(raw_regime(close, cfg).iloc[-1])
    ma200 = sma(close, cfg["regime"].get("index_ma_long", 200)).iloc[-1]
    ma60 = sma(close, cfg["regime"].get("index_ma_mid", 60)).iloc[-1]

    try:
        kospi = client.get_index_price("0001")
    except Exception:  # noqa: BLE001
        kospi = None

    snap = {
        "ts": dt.datetime.now(KST).isoformat(),
        "regime_level": level,
        "regime_raw": raw,
        "kospi": kospi,
        "etf_proxy": {
            "code": etf,
            "close": float(close.iloc[-1]),
            "ma60": round(float(ma60), 1) if ma60 == ma60 else None,
            "ma200": round(float(ma200), 1) if ma200 == ma200 else None,
            "above_ma200": bool(close.iloc[-1] > ma200) if ma200 == ma200 else None,
        },
        "us": _us_data(),
        "note": "Cowork/AI는 이 데이터로 decision.json(regime_level,max_exposure,reason) 작성. "
                "노출은 하향만 권장(안전).",
    }
    state.save_json("market_snapshot.json", snap)
    return snap
