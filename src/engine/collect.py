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


def build_intraday_snapshot(regime_level, kospi, us, positions, etf_proxy, ts=None) -> dict:
    """장중 방어 체크포인트용 경량 스냅샷(무거운 종목 루프 생략). 순수 함수."""
    holdings = (positions or {}).get("holdings") or {}
    return {
        "ts": ts or dt.datetime.now(KST).isoformat(),
        "intraday": True,
        "regime_level": regime_level,
        "kospi": kospi,
        "us": us or {},
        "etf_proxy": etf_proxy,
        "holdings_pnl": {c: {"name": h.get("name"), "pnl_rate": h.get("pnl_rate"),
                             "value": h.get("value")} for c, h in holdings.items()},
        "note": "장중 방어 체크포인트 경량 스냅샷 — 실돈은 노출↓/veto만(방어 전용). "
                "Cowork는 decision.json 에 intent='defensive' 로 기록.",
    }


def aggregate_breadth(stocks: dict) -> dict:
    """종목별 신호를 시장 폭(breadth)으로 집계 — AI가 상승장 강도를 한눈에 보게. 순수 함수."""
    n = len(stocks)
    if n == 0:
        return {"n": 0, "above_ma20": 0, "above_ma60": 0, "mom_pos": 0,
                "above_ma20_pct": 0.0, "above_ma60_pct": 0.0, "foreign_buy": 0}
    a20 = sum(1 for v in stocks.values() if v.get("above_ma20"))
    a60 = sum(1 for v in stocks.values() if v.get("above_ma60"))
    mompos = sum(1 for v in stocks.values() if float(v.get("mom_pct") or 0) > 0)
    fbuy = sum(1 for v in stocks.values()
               if (v.get("flows") or {}).get("foreign_trend") == "buy")
    return {"n": n, "above_ma20": a20, "above_ma60": a60, "mom_pos": mompos,
            "above_ma20_pct": round(a20 / n, 2), "above_ma60_pct": round(a60 / n, 2),
            "foreign_buy": fbuy}


def collect_market(cfg: dict, intraday: bool = False) -> dict:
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
        "note": "Cowork/AI는 이 데이터 + 직접 조사(수급·뉴스·투자의견)로 decision.json v2"
                "(target_exposure 0~1, tilts{code:0.5~1.5}, vetoes[]) 작성. "
                "노출은 레짐 하드 천장까지만 반영, AI는 직접 주문 금지.",
    }

    if intraday:
        positions = state.load_json("positions.json", {})
        light = build_intraday_snapshot(level, kospi, snap["us"], positions, snap["etf_proxy"])
        state.save_json("market_snapshot.json", light)
        from src.utils.logger import Journal
        Journal().archive("snapshots.jsonl", {"regime": level, "intraday": True})
        return light

    # 종목별 신호(AI 참고용) — 캐시 일봉 기반, 추가 API 없음
    from src.data.indicators import momentum as mom_ind
    from src.data.flows import get_flows
    mom_n = int(cfg["strategy"].get("momentum_lookback", 120))
    stocks = {}
    for u in cfg["universe"]:
        code = u["code"]
        if code == etf:
            continue
        try:
            sdf = get_history(client, code, start, end)
            s = sdf.set_index("date")["close"].astype(float)
            stocks[code] = {
                "name": u["name"],
                "close": float(s.iloc[-1]),
                "mom_pct": round(float(mom_ind(s, mom_n).iloc[-1]) * 100, 1),
                "above_ma20": bool(s.iloc[-1] > sma(s, 20).iloc[-1]),
                "above_ma60": bool(s.iloc[-1] > sma(s, 60).iloc[-1]),
                "flows": get_flows(client, code),
            }
        except Exception:  # noqa: BLE001
            continue
    # 계좌 평가액 + 종목별 매수가능 플래그(AI가 못 사는 종목에 틸트 낭비 방지)
    from src.portfolio.sizing import affordable_map
    try:
        equity = float(client.get_balance_summary().get("total_eval", 0)) or float(client.get_cash())
    except Exception:  # noqa: BLE001
        equity = 0.0
    snap["account"] = {"equity": equity}
    aff = affordable_map({c: v["close"] for c, v in stocks.items()}, equity, cfg)
    for c in stocks:
        stocks[c]["affordable"] = aff.get(c, False)
    snap["stocks"] = stocks
    snap["breadth"] = aggregate_breadth(stocks)   # 시장 폭 집계(AI 입력 강화)

    state.save_json("market_snapshot.json", snap)
    from src.utils.logger import Journal
    Journal().archive("snapshots.jsonl", {"regime": snap["regime_level"],
                                          "etf_close": snap["etf_proxy"]["close"]})
    return snap
