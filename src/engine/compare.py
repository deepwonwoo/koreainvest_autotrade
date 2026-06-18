# src/engine/compare.py
"""비교 리포트 — 실돈(루트) vs 각 paper 슬리브 vs KODEX200.

각 저널 daily.jsonl 의 평가액 시계열에서 누적수익·MDD·일간 샤프를 계산하고,
trades.csv 로 체결수·승률을 더한다. 벤치마크는 캐시된 069500 일봉으로 산출.
순수 파일 읽기 → 라이브 API 호출 0.
"""
from __future__ import annotations

import math
from pathlib import Path

from src.engine.review import _read_daily, _read_trades, realized_trades, summarize
from src.data.history import load_cached


def equity_series(daily: list[dict]) -> list[tuple[str, float]]:
    out = []
    for r in daily:
        eq = r.get("equity")
        ts = str(r.get("ts", ""))[:10]
        if isinstance(eq, (int, float)) and ts:
            out.append((ts, float(eq)))
    return out


def series_metrics(series: list[tuple[str, float]]) -> dict:
    if len(series) < 2:
        return {"days": len(series), "cum_return": 0.0, "mdd": 0.0, "sharpe": 0.0,
                "equity_end": series[-1][1] if series else 0.0}
    eqs = [v for _, v in series]
    rets = [eqs[i] / eqs[i - 1] - 1 for i in range(1, len(eqs)) if eqs[i - 1] > 0]
    cum = eqs[-1] / eqs[0] - 1
    peak, mdd = eqs[0], 0.0
    for v in eqs:
        peak = max(peak, v)
        mdd = min(mdd, v / peak - 1)
    if rets:
        mean = sum(rets) / len(rets)
        var = sum((x - mean) ** 2 for x in rets) / len(rets)
        std = math.sqrt(var)
        sharpe = mean / std * math.sqrt(252) if std > 0 else 0.0
    else:
        sharpe = 0.0
    return {"days": len(series), "cum_return": cum, "mdd": mdd, "sharpe": sharpe,
            "equity_end": eqs[-1]}


def benchmark_cum(start: str, end: str, code: str = "069500") -> float | None:
    df = load_cached(code)
    if df is None or df.empty:
        return None
    s, e = start.replace("-", ""), end.replace("-", "")
    sub = df[(df["date"] >= s) & (df["date"] <= e)].sort_values("date")
    if len(sub) < 2:
        return None
    c = sub["close"].astype(float).tolist()
    return c[-1] / c[0] - 1


def relative_perf(journal_dir: str = "journal", code: str = "069500") -> dict:
    """실돈 운영기간의 시스템 누적수익 vs 같은 날짜 KODEX200 → '벤치 대비'로 빠르게 평가.

    짧은 기간엔 절대수익은 노이즈지만, 벤치 대비 초과수익은 '시스템이 일하는지'를
    더 빨리 보여준다(예: 시스템 −1%인데 지수 −3%면 방어가 작동한 것)."""
    series = equity_series(_read_daily(Path(journal_dir) / "daily.jsonl"))
    if len(series) < 2:
        return {"days": len(series), "system_ret": 0.0, "bench_ret": None,
                "excess": None, "span": None}
    sys_ret = series[-1][1] / series[0][1] - 1 if series[0][1] else 0.0
    bc = benchmark_cum(series[0][0], series[-1][0], code)
    excess = (sys_ret - bc) if bc is not None else None
    return {"days": len(series), "system_ret": sys_ret, "bench_ret": bc,
            "excess": excess, "span": (series[0][0], series[-1][0])}


def _row(label: str, daily_path: Path, trades_path: Path) -> dict:
    series = equity_series(_read_daily(daily_path))
    m = series_metrics(series)
    closed = realized_trades([{"code": t["code"], "side": t["side"],
                               "qty": t["qty"], "price": t["price"]}
                              for t in _read_trades(trades_path)])
    s = summarize(closed)
    m.update({"label": label, "win_rate": s["win_rate"], "n_closed": s["n_closed"],
              "span": (series[0][0], series[-1][0]) if series else None})
    return m


def build_compare(cfg: dict) -> str:
    rows = [_row("실돈(LIVE)", Path("journal/daily.jsonl"), Path("journal/trades.csv"))]
    for sl in cfg.get("paper_sleeves", []):
        d = Path("journal/paper") / sl["name"]
        rows.append(_row(sl["name"], d / "daily.jsonl", d / "trades.csv"))

    lines = ["# 비교 리포트 — 실돈 vs 액티브 슬리브 vs 벤치마크", ""]
    lines.append(f"{'전략':<18}{'일수':>5}{'누적%':>9}{'MDD%':>8}{'샤프':>7}{'승률%':>7}{'평가액':>13}")
    lines.append("-" * 70)
    span = None
    for m in rows:
        if m.get("span"):
            span = m["span"]
        lines.append(f"{m['label']:<18}{m['days']:>5}{m['cum_return']*100:>8.1f}"
                     f"{m['mdd']*100:>8.1f}{m['sharpe']:>7.2f}{m['win_rate']*100:>7.0f}"
                     f"{m['equity_end']:>13,.0f}")
    bench = cfg.get("backtest", {}).get("benchmark", "069500")
    if span:
        bc = benchmark_cum(span[0], span[1], bench)
        if bc is not None:
            lines.append(f"{'KODEX200(벤치)':<18}{'':>5}{bc*100:>8.1f}{'':>8}{'':>7}{'':>7}{'':>13}")
        else:
            lines.append(f"KODEX200(벤치): 캐시 데이터 없음 (먼저 backtest/collect 로 069500 수집)")
    return "\n".join(lines)
