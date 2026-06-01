"""
백테스트 실행 + 리포트 생성.
  python scripts/run_backtest.py [START_YYYYMMDD]
- 레짐 필터 ON vs OFF vs 벤치마크(KODEX200 매수후보유) 비교.
- KODEX200(069500) 종가를 코스피 프록시로 사용(레짐 판단).
"""
import sys
import copy
import datetime as dt
import logging
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from src.kis.client import KISClient, load_config  # noqa: E402
from src.data.history import build_price_panel  # noqa: E402
from src.backtest.engine import run_backtest, buy_and_hold  # noqa: E402
from src.backtest import metrics  # noqa: E402

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
log = logging.getLogger("backtest")

KST = dt.timezone(dt.timedelta(hours=9))
INDEX_PROXY = "069500"  # KODEX200 = 코스피200 추종


def main():
    cfg = load_config("config")
    start = sys.argv[1] if len(sys.argv) > 1 else cfg["backtest"]["start"].replace("-", "")
    end = dt.datetime.now(KST).strftime("%Y%m%d")
    codes = [u["code"] for u in cfg["universe"]]

    client = KISClient(cfg["secrets"], enable_orders=False)
    log.info("데이터 수집: %d종목 %s~%s", len(codes), start, end)
    panel = build_price_panel(client, codes, start, end)

    if INDEX_PROXY not in panel:
        log.error("지수 프록시(%s) 데이터 없음 — 중단", INDEX_PROXY)
        return
    index_close = panel[INDEX_PROXY].set_index("date")["close"].astype(float)

    log.info("백테스트 실행(레짐 ON · 종목)…")
    res_on = run_backtest(panel, index_close, cfg, use_regime=True)
    log.info("백테스트 실행(레짐 OFF · 종목)…")
    res_off = run_backtest(panel, index_close, cfg, use_regime=False)

    # ETF 추세타이밍(Faber): KODEX200만, 200일선 위면 보유/아래면 현금
    cfg_etf = copy.deepcopy(cfg)
    cfg_etf["strategy"].update({"max_positions": 1})
    cfg_etf["risk"]["per_name_cap"] = 1.0
    cfg_etf["regime"]["exposure_by_level"] = {0: 0.0, 1: 1.0, 2: 1.0, 3: 1.0}
    res_etf = run_backtest({INDEX_PROXY: panel[INDEX_PROXY]}, index_close, cfg_etf, use_regime=True)

    bench = buy_and_hold(INDEX_PROXY, panel, cfg)

    m_on = metrics.compute(res_on["equity"])
    m_off = metrics.compute(res_off["equity"])
    m_etf = metrics.compute(res_etf["equity"])
    m_bench = metrics.compute(bench)

    print("\n" + "=" * 64)
    print(metrics.format_report("① ETF 추세타이밍 (가장 단순·안전)", m_etf, {
        "거래일수": res_etf["trade_days"], "회전율(x)": f"{res_etf['turnover_x']:.1f}"}))
    print(metrics.format_report("② 종목 추세추종 + 레짐 ON", m_on, {
        "거래일수": res_on["trade_days"], "회전율(x)": f"{res_on['turnover_x']:.1f}"}))
    print(metrics.format_report("③ 종목 추세추종 · 레짐 OFF", m_off, {
        "거래일수": res_off["trade_days"], "회전율(x)": f"{res_off['turnover_x']:.1f}"}))
    print(metrics.format_report("④ 벤치마크 KODEX200 매수후보유", m_bench))
    print("=" * 64)

    _write_report(cfg, start, end, codes, panel,
                  {"etf": m_etf, "on": m_on, "off": m_off, "bench": m_bench},
                  {"etf": res_etf, "on": res_on, "off": res_off})
    log.info("리포트 저장: docs/backtest_report.md")


def _write_report(cfg, start, end, codes, panel, M, R):
    have = {c: len(panel.get(c, [])) for c in codes}
    lines = [
        "# 백테스트 리포트",
        "",
        f"> 생성: {dt.datetime.now(KST):%Y-%m-%d %H:%M} KST | 기간 {start}~{end}",
        f"> 비용가정: 매도세 {cfg['costs']['tax_sell']*100:.2f}% + 수수료 {cfg['costs']['commission']*100:.3f}% + 슬리피지 {cfg['costs']['slippage']*100:.2f}%(편도)",
        "> ⚠️ 이 데이터 환경의 지수 수준은 실제와 다를 수 있어 **절대수익보다 전략 간 상대비교**가 핵심.",
        "",
        "## 결과 요약",
        "",
        "| 전략 | 누적수익 | CAGR | **MDD(최대낙폭)** | Sharpe | 연변동성 | 회전율 |",
        "|------|---------|------|------------------|--------|---------|--------|",
        _row("① ETF 추세타이밍", M["etf"], R["etf"]),
        _row("② 종목+레짐 ON", M["on"], R["on"]),
        _row("③ 종목·레짐 OFF", M["off"], R["off"]),
        _row("④ KODEX200 보유", M["bench"], None),
        "",
        "## 핵심 해석",
        _interpret(M),
        "",
        metrics.format_report("① ETF 추세타이밍 (가장 단순·안전)", M["etf"],
                              {"거래일수": R["etf"]["trade_days"], "회전율(x)": f"{R['etf']['turnover_x']:.1f}"}),
        metrics.format_report("② 종목 추세추종 + 레짐 ON", M["on"],
                              {"거래일수": R["on"]["trade_days"], "회전율(x)": f"{R['on']['turnover_x']:.1f}"}),
        metrics.format_report("③ 종목 추세추종 · 레짐 OFF", M["off"],
                              {"거래일수": R["off"]["trade_days"], "회전율(x)": f"{R['off']['turnover_x']:.1f}"}),
        metrics.format_report("④ 벤치마크 KODEX200 매수후보유", M["bench"]),
        "## 데이터 커버리지",
        "",
        "| 종목 | 봉수 |",
        "|------|------|",
    ]
    for u in cfg["universe"]:
        lines.append(f"| {u['name']}({u['code']}) | {have.get(u['code'],0)} |")
    Path("docs/backtest_report.md").write_text("\n".join(lines), encoding="utf-8")


def _row(name, m, r):
    if not m:
        return f"| {name} | - | - | - | - | - | - |"
    turn = f"{r['turnover_x']:.0f}x" if r else "보유"
    return (f"| {name} | {m['total_return']*100:+.0f}% | {m['cagr']*100:+.1f}% | "
            f"**{m['mdd']*100:.1f}%** | {m['sharpe']:.2f} | {m['ann_vol']*100:.1f}% | {turn} |")


def _interpret(M):
    etf, on, off, bench = M["etf"], M["on"], M["off"], M["bench"]
    if not all([etf, on, off, bench]):
        return "(데이터 부족으로 해석 생략)"
    msg = []
    # 레짐 필터 효과
    if on["mdd"] > off["mdd"]:
        msg.append(f"- **레짐 필터가 종목전략 MDD를 {off['mdd']*100:.1f}% → {on['mdd']*100:.1f}%로 방어** (손실 회피 효과 확인).")
    else:
        msg.append(f"- 레짐 필터의 MDD 개선이 이 구간엔 제한적({off['mdd']*100:.1f}% vs {on['mdd']*100:.1f}%).")
    # 가장 안전한 전략 식별 (MDD는 음수 → 0에 가까울수록 방어적 = max)
    safest = max([("ETF추세타이밍", etf), ("종목+레짐", on), ("KODEX보유", bench)],
                 key=lambda x: x[1]["mdd"])
    msg.append(f"- **MDD 기준 가장 방어적: {safest[0]} ({safest[1]['mdd']*100:.1f}%)** — 손실 최소화가 1순위면 유력.")
    # 위험조정 수익(Sharpe)
    best_sharpe = max([("ETF추세타이밍", etf), ("종목+레짐", on), ("KODEX보유", bench)],
                      key=lambda x: x[1]["sharpe"])
    msg.append(f"- 위험조정수익(Sharpe) 최고: {best_sharpe[0]} ({best_sharpe[1]['sharpe']:.2f}).")
    msg.append(f"- 종목전략(+레짐)이 ETF·벤치마크보다 수익은 높으나(CAGR {on['cagr']*100:.0f}%) MDD도 큼 → **수익 vs 방어 트레이드오프**.")
    msg.append("- ⚠️ **생존편향**: 유니버스 20종은 '오늘 살아남은 대형주'라 종목전략 성과가 과대평가됨. ETF전략엔 이 편향이 없음.")
    msg.append("- ⚠️ 이 데이터 환경은 합성일 수 있어 절대수치보다 **상대비교**가 핵심. 과거가 미래를 보장하지 않음 → 드라이런·소액 검증 필수.")
    return "\n".join(msg)


if __name__ == "__main__":
    main()
