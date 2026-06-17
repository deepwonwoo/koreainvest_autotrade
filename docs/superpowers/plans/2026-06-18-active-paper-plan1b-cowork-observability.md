# Active Cowork Co-pilot + AI Logging + Daily Report — Plan 1B Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Turn Cowork from a once-a-morning advisor into an always-on **defensive co-pilot** — hourly intraday checkpoints that can only *reduce* real-money risk, with every AI judgment logged and an AI-generated **daily report** — while the deterministic 30-min cron `guard` stays the execution floor.

**Architecture:** Reuses the existing safety asymmetry — `run_guard` already executes *sells-only* via `derisk_shares` (so intraday AI can only reduce exposure on real money; invariant #6 is structural). 1B adds: `decision.json` schema fields (`intent`/`checkpoint`), per-checkpoint AI judgment logging to `decisions.jsonl` (what the AI saw + decided), an intraday-flavored `collect`, a deterministic `daily-report` (file + Discord) that a Cowork end-of-day task expands into narrative, dashboard read-APIs, and the two Cowork prompts. Plus the spec §5-1 pre-backtest of the active ruleset.

**Tech Stack:** Python 3, pandas, Flask (existing dashboard), pytest. No new deps. Builds on Plan 1A (`src/engine/compare.py`) and existing `src/agent/schema.py`, `src/engine/collect.py`, `src/utils/logger.Journal`, `src/backtest/engine.py`.

**Prerequisite:** Plan 1A merged (provides `src/engine/compare.py` used by the dashboard compare API in Task B6).

---

## File Structure

| File | Responsibility | Action |
|---|---|---|
| `scripts/bt_active.py` | §5-1 validation: backtest the active ruleset vs slow vs benchmark | Create |
| `src/agent/schema.py` | Add `intent`/`checkpoint` fields to decision validate/write | Modify |
| `src/engine/ailog.py` | `log_decision_checkpoint()` — append AI judgment + market_state to `decisions.jsonl` | Create |
| `src/engine/collect.py` | `intraday` branch + pure `build_intraday_snapshot()` | Modify |
| `src/engine/daily_report.py` | `build_daily_report()` / `write_daily_report()` — deterministic EOD report | Create |
| `dashboard/app.py` | `/api/compare`, `/api/report` read-only endpoints + `_latest_report()` | Modify |
| `main.py` | `--intent`/`--checkpoint`/`--intraday` args; `daily-report` command; wire ailog into `decide` | Modify |
| `scripts/cowork_intraday.md` | Hourly defensive checkpoint prompt | Create |
| `scripts/cowork_report.md` | End-of-day narrative report prompt | Create |
| `docs/RUN_GUIDE.md` | Cowork scheduling (intraday + report) + new commands | Modify |
| `tests/test_bt_active.py`, `tests/test_decision_intent.py`, `tests/test_ailog.py`, `tests/test_intraday_snapshot.py`, `tests/test_daily_report.py`, `tests/test_dashboard_api.py`, `tests/test_guard_reduce_only.py` | Tests | Create |

---

## Task B1: Active-ruleset pre-backtest (spec §5-1)

**Files:**
- Create: `scripts/bt_active.py`
- Test: `tests/test_bt_active.py`

- [ ] **Step 1: Write the failing test**

```python
# tests/test_bt_active.py
from scripts import bt_active


def test_active_backtest_cfg_overrides_without_mutating_input():
    cfg = {
        "strategy": {"ma_fast": 20, "ma_slow": 60, "momentum_lookback": 120,
                     "rebalance_days": 20, "min_position_value": 250000, "etf_code": "069500"},
        "risk": {"trailing_stop": -0.10, "stop_loss": -0.20},
        "regime": {"exposure_floor_by_level": {0: 0.0, 1: 0.7, 2: 1.0, 3: 1.0}},
        "active_swing": {"trailing_stop": -0.05, "min_position_value": 150000},
    }
    c = bt_active.active_backtest_cfg(cfg)
    assert c["strategy"]["ma_fast"] == 5 and c["strategy"]["ma_slow"] == 20
    assert c["strategy"]["momentum_lookback"] == 20
    assert c["strategy"]["rebalance_days"] == 1            # daily
    assert c["strategy"]["min_position_value"] == 150000
    assert c["risk"]["trailing_stop"] == -0.05
    # 입력 불변
    assert cfg["strategy"]["ma_fast"] == 20 and cfg["risk"]["trailing_stop"] == -0.10
```

- [ ] **Step 2: Run test to verify it fails**

Run: `python -m pytest tests/test_bt_active.py -v`
Expected: FAIL with `ModuleNotFoundError: No module named 'scripts.bt_active'`

- [ ] **Step 3: Write minimal implementation**

```python
# scripts/bt_active.py
"""액티브 룰셋 사전 백테스트(검증, 스펙 §5-1).

느린 전략과 '동일한' 백테스트 엔진을 액티브 파라미터(MA5/MA20/모멘텀20/매일리밸/
트레일−5%)로 액티브 유니버스 위에서 돌려 — 느린 전략·벤치마크와 비교한다.
액티브가 Sharpe·MDD에서 열위면: paper로만 운용(실돈 전환 보류)의 데이터 근거.
  python scripts/bt_active.py [START_YYYYMMDD]
"""
from __future__ import annotations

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

logging.basicConfig(level=logging.WARNING, format="%(message)s")
KST = dt.timezone(dt.timedelta(hours=9))
HIGH = {0: 0.0, 1: 0.70, 2: 1.00, 3: 1.00}


def active_backtest_cfg(cfg: dict) -> dict:
    """액티브 룰셋 cfg(깊은복사): 빠른 MA·짧은 모멘텀·매일 리밸·타이트 트레일·고노출."""
    a = cfg.get("active_swing", {})
    c = copy.deepcopy(cfg)
    c["strategy"]["ma_fast"] = 5
    c["strategy"]["ma_slow"] = 20
    c["strategy"]["momentum_lookback"] = 20
    c["strategy"]["rebalance_days"] = 1
    c["strategy"]["min_position_value"] = int(a.get("min_position_value", 150000))
    c["risk"]["trailing_stop"] = float(a.get("trailing_stop", -0.05))
    c["risk"]["stop_loss"] = -0.20
    c["regime"]["exposure_floor_by_level"] = HIGH
    return c


def main():
    cfg = load_config("config")
    start = sys.argv[1] if len(sys.argv) > 1 else "20200101"
    end = dt.datetime.now(KST).strftime("%Y%m%d")
    proxy = cfg["strategy"].get("etf_code", "069500")
    active = list(cfg.get("universes", {}).get("active", []))
    trade = [c for c in active if c != proxy]
    client = KISClient(cfg["secrets"], enable_orders=False)
    print(f"수집 {len(trade)}종 + {proxy}, {start}~{end}", file=sys.stderr)
    panel = build_price_panel(client, trade + [proxy], start, end)
    index_close = panel[proxy].set_index("date")["close"].astype(float)
    panel_trade = {c: panel[c] for c in trade if c in panel}

    bench = metrics.compute(buy_and_hold(proxy, panel, cfg))
    slow = run_backtest(panel_trade, index_close, cfg, use_regime=True)
    fast = run_backtest(panel_trade, index_close, active_backtest_cfg(cfg), use_regime=True)
    ms, mf = metrics.compute(slow["equity"]), metrics.compute(fast["equity"])

    print(f"\n{'전략':22s}{'CAGR':>8s}{'MDD':>8s}{'Sharpe':>8s}{'회전':>8s}")
    print("-" * 54)
    print(f"{'벤치 KODEX200':22s}{bench['cagr']*100:7.1f}%{bench['mdd']*100:7.1f}%"
          f"{bench['sharpe']:8.2f}{'보유':>8s}")
    print(f"{'느린(액티브유니버스)':22s}{ms['cagr']*100:7.1f}%{ms['mdd']*100:7.1f}%"
          f"{ms['sharpe']:8.2f}{slow['turnover_x']:7.0f}x")
    print(f"{'액티브 룰셋':22s}{mf['cagr']*100:7.1f}%{mf['mdd']*100:7.1f}%"
          f"{mf['sharpe']:8.2f}{fast['turnover_x']:7.0f}x")
    print("\n해석: 액티브가 Sharpe·MDD 열위면 = paper로만(실돈 전환 보류)의 데이터 근거.")


if __name__ == "__main__":
    main()
```

- [ ] **Step 4: Run test to verify it passes**

Run: `python -m pytest tests/test_bt_active.py -v`
Expected: PASS (1 passed)

- [ ] **Step 5: Commit**

```bash
git add scripts/bt_active.py tests/test_bt_active.py
git commit -m "feat(backtest): active-ruleset pre-backtest vs slow vs benchmark (spec 5-1)

Co-Authored-By: Claude Opus 4.8 <noreply@anthropic.com>"
```

---

## Task B2: decision.json schema — intent + checkpoint fields

**Files:**
- Modify: `src/agent/schema.py` (`validate`, `write_decision`)
- Test: `tests/test_decision_intent.py`

- [ ] **Step 1: Write the failing test**

```python
# tests/test_decision_intent.py
from src.agent import schema


def test_validate_defaults_intent_full_and_keeps_checkpoint():
    d = schema.validate({"target_exposure": 0.8})
    assert d["intent"] == "full"
    assert d["checkpoint"] == ""


def test_validate_clamps_unknown_intent_to_full():
    d = schema.validate({"target_exposure": 0.5, "intent": "yolo"})
    assert d["intent"] == "full"


def test_validate_accepts_defensive_and_checkpoint():
    d = schema.validate({"target_exposure": 0.3, "intent": "defensive",
                         "checkpoint": "intraday-11h"})
    assert d["intent"] == "defensive"
    assert d["checkpoint"] == "intraday-11h"


def test_write_decision_persists_intent(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    d = schema.write_decision(target_exposure=0.4, intent="defensive", checkpoint="intraday-13h")
    again = schema.load_decision(max_age_hours=24)
    assert again["intent"] == "defensive" and again["checkpoint"] == "intraday-13h"
```

- [ ] **Step 2: Run test to verify it fails**

Run: `python -m pytest tests/test_decision_intent.py -v`
Expected: FAIL with `KeyError: 'intent'`

- [ ] **Step 3: Modify `src/agent/schema.py`**

In `validate`, change the returned dict to include `intent` and `checkpoint`. Replace the `return {` block (lines ~31-40) with:

```python
    intent = str(d.get("intent", "full"))
    if intent not in ("defensive", "full"):
        intent = "full"
    return {
        "ts": d.get("ts") or dt.datetime.now(KST).isoformat(),
        "regime_level": max(0, min(3, int(d.get("regime_level", 1)))),
        "target_exposure": max(0.0, min(1.0, float(tgt))),
        "tilts": tilts,
        "vetoes": vetoes,
        "reason": str(d.get("reason", ""))[:300],
        "news_summary": str(d.get("news_summary", ""))[:500],
        "source": str(d.get("source", "cowork")),
        "intent": intent,
        "checkpoint": str(d.get("checkpoint", "")),
    }
```

In `write_decision`, add the two params and thread them through. Replace the signature + body (lines ~43-53):

```python
def write_decision(*, target_exposure: float, regime_level: int = 1,
                   tilts: dict | None = None, vetoes: list | None = None,
                   reason: str = "", news_summary: str = "", source: str = "cowork",
                   intent: str = "full", checkpoint: str = "") -> dict:
    d = validate({"target_exposure": target_exposure, "regime_level": regime_level,
                  "tilts": tilts or {}, "vetoes": vetoes or [],
                  "reason": reason, "news_summary": news_summary, "source": source,
                  "intent": intent, "checkpoint": checkpoint})
    state.save_json(DECISION_FILE, d)
    logger.info("[decision] 저장: 노출 %.0f%% 레짐 %d tilt%d veto%d (%s/%s/%s)",
                d["target_exposure"] * 100, d["regime_level"], len(d["tilts"]),
                len(d["vetoes"]), d["source"], d["intent"], d["checkpoint"] or "-")
    return d
```

- [ ] **Step 4: Run test to verify it passes**

Run: `python -m pytest tests/test_decision_intent.py -v`
Expected: PASS (4 passed)

- [ ] **Step 5: Commit**

```bash
git add src/agent/schema.py tests/test_decision_intent.py
git commit -m "feat(schema): decision.json intent + checkpoint fields

Co-Authored-By: Claude Opus 4.8 <noreply@anthropic.com>"
```

---

## Task B3: Per-checkpoint AI judgment logging

**Files:**
- Create: `src/engine/ailog.py`
- Test: `tests/test_ailog.py`

- [ ] **Step 1: Write the failing test**

```python
# tests/test_ailog.py
import json
from pathlib import Path
from src.engine import ailog
from src.utils import state


def test_log_decision_checkpoint_writes_judgment_with_market_state(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    state.set_scope("")  # 루트(LIVE)
    state.save_json("market_snapshot.json",
                    {"kospi": {"last": 2700.0, "change_pct": -1.2}, "regime_level": 1,
                     "account": {"equity": 980000}})
    decision = {"target_exposure": 0.5, "intent": "defensive", "checkpoint": "intraday-11h",
                "tilts": {}, "vetoes": ["005930"], "reason": "코스피 약세, 방어"}
    rec = ailog.log_decision_checkpoint(decision, journal_dir=str(tmp_path / "journal"))

    assert rec["checkpoint"] == "intraday-11h" and rec["intent"] == "defensive"
    assert rec["market_state"]["kospi"]["change_pct"] == -1.2
    assert rec["market_state"]["equity"] == 980000
    lines = (tmp_path / "journal" / "decisions.jsonl").read_text(encoding="utf-8").strip().splitlines()
    last = json.loads(lines[-1])
    assert last["scope"] == "live" and last["vetoes"] == ["005930"]
```

- [ ] **Step 2: Run test to verify it fails**

Run: `python -m pytest tests/test_ailog.py -v`
Expected: FAIL with `ModuleNotFoundError: No module named 'src.engine.ailog'`

- [ ] **Step 3: Write minimal implementation**

```python
# src/engine/ailog.py
"""AI 판단 로그 — 매 체크포인트(아침/장중)의 결정 + 그때 본 시장상태를 쌍으로 보존.

향후 알고리즘 개선·히스토리 추적의 학습 코퍼스(스펙 §6-2). 엔진의 실제 집행결과는
daily.jsonl(final_targets/skipped)에 별도로 남으므로, 여기서는 'AI가 무엇을 보고
무엇을 왜 결정했나'를 기록한다.
"""
from __future__ import annotations

from src.utils import state
from src.utils.logger import Journal


def log_decision_checkpoint(decision: dict, journal_dir: str = "journal") -> dict:
    """현재 market_snapshot.json 의 핵심을 곁들여 decisions.jsonl 에 1줄 append."""
    snap = state.load_json("market_snapshot.json", {}) or {}
    market_state = {
        "kospi": snap.get("kospi"),
        "regime_level": snap.get("regime_level"),
        "equity": (snap.get("account") or {}).get("equity"),
    }
    rec = {
        "scope": "live",
        "checkpoint": decision.get("checkpoint", ""),
        "intent": decision.get("intent", "full"),
        "target_exposure": decision.get("target_exposure"),
        "tilts": decision.get("tilts", {}) or {},
        "vetoes": decision.get("vetoes", []) or [],
        "reason": decision.get("reason", ""),
        "market_state": market_state,
    }
    Journal(journal_dir=journal_dir).archive("decisions.jsonl", rec)
    return rec
```

- [ ] **Step 4: Run test to verify it passes**

Run: `python -m pytest tests/test_ailog.py -v`
Expected: PASS (1 passed)

- [ ] **Step 5: Commit**

```bash
git add src/engine/ailog.py tests/test_ailog.py
git commit -m "feat(ailog): per-checkpoint AI judgment logging with market_state

Co-Authored-By: Claude Opus 4.8 <noreply@anthropic.com>"
```

---

## Task B4: Intraday-flavored `collect`

**Files:**
- Modify: `src/engine/collect.py` (add pure `build_intraday_snapshot` + `intraday` branch in `collect_market`)
- Test: `tests/test_intraday_snapshot.py`

- [ ] **Step 1: Write the failing test**

```python
# tests/test_intraday_snapshot.py
from src.engine.collect import build_intraday_snapshot


def test_intraday_snapshot_is_light_and_has_holdings_pnl():
    positions = {"holdings": {
        "005930": {"name": "삼성전자", "pnl_rate": -0.03, "value": 300000},
        "000660": {"name": "SK하이닉스", "pnl_rate": 0.05, "value": 250000}}}
    snap = build_intraday_snapshot(regime_level=1,
                                   kospi={"last": 2700.0, "change_pct": -1.5},
                                   us={"nasdaq_fut": {"change_pct": -0.8}},
                                   positions=positions,
                                   etf_proxy={"code": "069500", "close": 30000.0})
    assert snap["intraday"] is True
    assert snap["regime_level"] == 1
    assert snap["kospi"]["change_pct"] == -1.5
    assert snap["holdings_pnl"]["005930"]["pnl_rate"] == -0.03
    assert "stocks" not in snap          # 무거운 종목 루프 생략(경량)
    assert "방어" in snap["note"]


def test_intraday_snapshot_handles_no_positions():
    snap = build_intraday_snapshot(1, None, {}, {}, {"code": "069500", "close": 1.0})
    assert snap["holdings_pnl"] == {}
```

- [ ] **Step 2: Run test to verify it fails**

Run: `python -m pytest tests/test_intraday_snapshot.py -v`
Expected: FAIL with `ImportError: cannot import name 'build_intraday_snapshot'`

- [ ] **Step 3: Modify `src/engine/collect.py`**

Add this pure function near the top (after `_us_data`, before `collect_market`):

```python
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
```

Change `collect_market` signature and add an intraday short-circuit. Replace the signature line (line ~42):

```python
def collect_market(cfg: dict, intraday: bool = False) -> dict:
```

Then, immediately after the `snap = { ... }` base dict is built and before the per-stock loop comment `# 종목별 신호...` (around line 78), insert:

```python
    if intraday:
        positions = state.load_json("positions.json", {})
        light = build_intraday_snapshot(level, kospi, snap["us"], positions, snap["etf_proxy"])
        state.save_json("market_snapshot.json", light)
        from src.utils.logger import Journal
        Journal().archive("snapshots.jsonl", {"regime": level, "intraday": True})
        return light
```

- [ ] **Step 4: Run test to verify it passes**

Run: `python -m pytest tests/test_intraday_snapshot.py -v`
Expected: PASS (2 passed)

- [ ] **Step 5: Commit**

```bash
git add src/engine/collect.py tests/test_intraday_snapshot.py
git commit -m "feat(collect): intraday light snapshot (holdings P&L, defense-focused)

Co-Authored-By: Claude Opus 4.8 <noreply@anthropic.com>"
```

---

## Task B5: Deterministic daily report

**Files:**
- Create: `src/engine/daily_report.py`
- Test: `tests/test_daily_report.py`

- [ ] **Step 1: Write the failing test**

```python
# tests/test_daily_report.py
import json
from pathlib import Path
from src.engine import daily_report


def _write_jsonl(path, rows):
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        for r in rows:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")


def test_build_daily_report_compiles_facts(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    _write_jsonl(Path("journal/daily.jsonl"),
                 [{"ts": "2026-06-18T09:05:00", "equity": 1_010_000, "regime_level": 1,
                   "exposure": 0.7, "drawdown": -0.01}])
    _write_jsonl(Path("journal/paper/active-daily-1m/daily.jsonl"),
                 [{"ts": "2026-06-18T09:10:00", "equity": 1_025_000}])
    _write_jsonl(Path("journal/decisions.jsonl"),
                 [{"ts": "2026-06-18T11:00:00", "checkpoint": "intraday-11h",
                   "intent": "defensive", "target_exposure": 0.6, "reason": "코스피 약세"}])
    Path("journal/trades.csv").write_text(
        "ts,mode,code,name,side,qty,price,reason\n"
        "2026-06-18 09:06,LIVE,005930,삼성전자,BUY,2,70000,리밸런스\n", encoding="utf-8")

    cfg = {"paper_sleeves": [{"name": "active-daily-1m"}]}
    text = daily_report.build_daily_report(cfg, today="2026-06-18")
    assert "2026-06-18" in text
    assert "1,010,000" in text                 # 실돈 평가액
    assert "active-daily-1m" in text
    assert "intraday-11h" in text              # AI 판단 타임라인
    assert "삼성전자" in text                   # 오늘 체결


def test_write_daily_report_saves_file(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    Path("journal").mkdir()
    cfg = {"paper_sleeves": []}
    text, path = daily_report.write_daily_report(cfg, today="2026-06-18")
    assert path == Path("journal/reports/2026-06-18.md")
    assert path.exists() and path.read_text(encoding="utf-8") == text
```

- [ ] **Step 2: Run test to verify it fails**

Run: `python -m pytest tests/test_daily_report.py -v`
Expected: FAIL with `ModuleNotFoundError: No module named 'src.engine.daily_report'`

- [ ] **Step 3: Write minimal implementation**

```python
# src/engine/daily_report.py
"""일일 리포트(결정론적 바닥) — 그날의 사실을 컴파일(스펙 §6-3).

Cowork 없이도 항상 생성된다. Cowork 마감 작업(scripts/cowork_report.md)이 이 파일을
읽어 서술형으로 확장한다. 순수 파일 읽기 → 라이브 API 호출 0.
"""
from __future__ import annotations

import csv
from pathlib import Path

from src.engine.review import _read_daily
from src.utils import state


def _last_equity(daily_path: Path, today: str) -> dict | None:
    rows = [r for r in _read_daily(daily_path) if str(r.get("ts", "")).startswith(today)]
    return rows[-1] if rows else (_read_daily(daily_path)[-1] if _read_daily(daily_path) else None)


def _today_rows_csv(path: Path, today: str) -> list[dict]:
    if not path.exists():
        return []
    with open(path, encoding="utf-8") as f:
        return [r for r in csv.DictReader(f) if str(r.get("ts", "")).startswith(today)]


def _today_decisions(path: Path, today: str) -> list[dict]:
    return [r for r in _read_daily(path) if str(r.get("ts", "")).startswith(today)]


def build_daily_report(cfg: dict, today: str | None = None,
                       journal_dir: str = "journal") -> str:
    today = today or state.today_str()
    j = Path(journal_dir)
    lines = [f"# 일일 리포트 — {today}", ""]

    live = _last_equity(j / "daily.jsonl", today)
    if live:
        lines.append(f"## 실돈(LIVE)")
        lines.append(f"- 평가액 {live.get('equity', 0):,.0f}원 · 레짐 L{live.get('regime_level', '-')} "
                     f"· 목표노출 {float(live.get('exposure', 0))*100:.0f}% "
                     f"· 낙폭 {float(live.get('drawdown', 0))*100:.1f}%")
    else:
        lines.append("## 실돈(LIVE)\n- (오늘 스냅샷 없음)")

    lines.append("\n## 모의 슬리브")
    for sl in cfg.get("paper_sleeves", []):
        row = _last_equity(j / "paper" / sl["name"] / "daily.jsonl", today)
        if row:
            lines.append(f"- {sl['name']}: 평가액 {row.get('equity', 0):,.0f}원")
        else:
            lines.append(f"- {sl['name']}: (기록 없음)")

    trades = _today_rows_csv(j / "trades.csv", today)
    lines.append(f"\n## 오늘 체결 ({len(trades)}건)")
    for t in trades:
        lines.append(f"- [{t.get('mode')}] {t.get('side')} {t.get('name')}({t.get('code')}) "
                     f"{t.get('qty')}주 @{int(float(t.get('price', 0))):,} — {t.get('reason', '')}")
    if not trades:
        lines.append("- 체결 없음")

    decs = _today_decisions(j / "decisions.jsonl", today)
    lines.append(f"\n## AI 판단 타임라인 ({len(decs)}건)")
    for d in decs:
        ck = d.get("checkpoint") or "morning"
        lines.append(f"- {str(d.get('ts',''))[11:16]} [{ck}/{d.get('intent','full')}] "
                     f"노출 {d.get('target_exposure')} — {(d.get('reason') or '')[:80]}")
    if not decs:
        lines.append("- AI 결정 없음(룰 폴백)")

    lines.append("\n> 이 리포트는 결정론적으로 생성됨. Cowork 마감 작업이 서술형 분석으로 확장.")
    return "\n".join(lines)


def write_daily_report(cfg: dict, today: str | None = None,
                       journal_dir: str = "journal") -> tuple[str, Path]:
    today = today or state.today_str()
    text = build_daily_report(cfg, today=today, journal_dir=journal_dir)
    path = Path(journal_dir) / "reports" / f"{today}.md"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return text, path
```

- [ ] **Step 4: Run test to verify it passes**

Run: `python -m pytest tests/test_daily_report.py -v`
Expected: PASS (2 passed)

- [ ] **Step 5: Commit**

```bash
git add src/engine/daily_report.py tests/test_daily_report.py
git commit -m "feat(daily-report): deterministic end-of-day report builder

Co-Authored-By: Claude Opus 4.8 <noreply@anthropic.com>"
```

---

## Task B6: Dashboard read-APIs (compare + latest report)

**Files:**
- Modify: `dashboard/app.py` (add `_latest_report` + `/api/compare` + `/api/report`)
- Test: `tests/test_dashboard_api.py`

- [ ] **Step 1: Write the failing test**

```python
# tests/test_dashboard_api.py
from pathlib import Path
import dashboard.app as dash


def test_latest_report_returns_newest(tmp_path):
    rep = tmp_path / "journal" / "reports"
    rep.mkdir(parents=True)
    (rep / "2026-06-17.md").write_text("old", encoding="utf-8")
    (rep / "2026-06-18.md").write_text("# 일일 리포트 — 2026-06-18", encoding="utf-8")
    date, text = dash._latest_report(tmp_path)
    assert date == "2026-06-18" and "2026-06-18" in text


def test_latest_report_empty(tmp_path):
    date, text = dash._latest_report(tmp_path)
    assert date is None


def test_report_endpoint_returns_json():
    client = dash.app.test_client()
    r = client.get("/api/report")
    assert r.status_code == 200
    assert "text" in r.get_json()
```

- [ ] **Step 2: Run test to verify it fails**

Run: `python -m pytest tests/test_dashboard_api.py -v`
Expected: FAIL with `AttributeError: module 'dashboard.app' has no attribute '_latest_report'`

- [ ] **Step 3: Modify `dashboard/app.py`**

Add the helper after `_recent_trades` (around line 36):

```python
def _latest_report(base: Path = ROOT):
    rep_dir = base / "journal" / "reports"
    reports = sorted(rep_dir.glob("*.md")) if rep_dir.exists() else []
    if not reports:
        return None, "아직 일일 리포트가 없습니다."
    latest = reports[-1]
    return latest.stem, latest.read_text(encoding="utf-8")
```

Add two routes after the `/api/state` route (around line 53):

```python
@app.route("/api/report")
def api_report():
    date, text = _latest_report()
    return jsonify({"date": date, "text": text})


@app.route("/api/compare")
def api_compare():
    try:
        from src.kis.client import load_config
        from src.engine.compare import build_compare
        return jsonify({"text": build_compare(load_config("config"))})
    except Exception as e:  # 키 없음/데이터 없음 등은 화면용 메시지로
        return jsonify({"text": f"compare 생성 보류: {e}"})
```

- [ ] **Step 4: Run test to verify it passes**

Run: `python -m pytest tests/test_dashboard_api.py -v`
Expected: PASS (3 passed)

- [ ] **Step 5: Commit**

```bash
git add dashboard/app.py tests/test_dashboard_api.py
git commit -m "feat(dashboard): /api/report + /api/compare read endpoints

Co-Authored-By: Claude Opus 4.8 <noreply@anthropic.com>"
```

---

## Task B7: CLI wiring (`decide` intent/checkpoint + logging, `collect --intraday`, `daily-report`)

**Files:**
- Modify: `main.py`
- Test: `tests/test_cli_1b.py`

- [ ] **Step 1: Write the failing test**

```python
# tests/test_cli_1b.py
import json
from pathlib import Path
import main
from src.utils import state


def test_decide_logs_checkpoint(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    state.set_scope("")
    state.save_json("market_snapshot.json", {"kospi": {"change_pct": -2.0}, "regime_level": 1,
                                             "account": {"equity": 1_000_000}})

    class Args:
        exposure = 0.5; level = 1; reason = "방어"; tilts = None; vetoes = "005930"
        news = None; intent = "defensive"; checkpoint = "intraday-13h"
    main.cmd_decide(Args())

    lines = Path("journal/decisions.jsonl").read_text(encoding="utf-8").strip().splitlines()
    rec = json.loads(lines[-1])
    assert rec["checkpoint"] == "intraday-13h" and rec["intent"] == "defensive"
    assert rec["market_state"]["kospi"]["change_pct"] == -2.0


def test_daily_report_cmd_writes_and_prints(tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    Path("journal").mkdir()
    main.cmd_daily_report({"paper_sleeves": []})
    out = capsys.readouterr().out
    assert "일일 리포트" in out
    assert (Path("journal/reports")).exists()
```

- [ ] **Step 2: Run test to verify it fails**

Run: `python -m pytest tests/test_cli_1b.py -v`
Expected: FAIL with `AttributeError: 'Args' object has no attribute ...` or `module 'main' has no attribute 'cmd_daily_report'`

- [ ] **Step 3: Modify `main.py`**

**(a)** Update `cmd_decide` to read intent/checkpoint and log the checkpoint. Replace its body (lines ~110-125) with:

```python
def cmd_decide(args):
    import json
    from src.agent import schema
    from src.engine.ailog import log_decision_checkpoint
    if args.exposure is None:
        print("사용법: python main.py decide --exposure 0.0~1.0 [--level 0~3] [--reason '...'] "
              "[--vetoes 005930,000270] [--tilts '{\"005930\":1.3}'] [--news '...'] "
              "[--intent defensive|full] [--checkpoint intraday-11h]")
        sys.exit(2)
    tilts = json.loads(args.tilts) if args.tilts else {}
    vetoes = args.vetoes.split(",") if args.vetoes else []
    d = schema.write_decision(target_exposure=args.exposure,
                              regime_level=args.level if args.level is not None else 1,
                              tilts=tilts, vetoes=vetoes,
                              reason=args.reason or "", news_summary=args.news or "",
                              intent=getattr(args, "intent", None) or "full",
                              checkpoint=getattr(args, "checkpoint", None) or "")
    log_decision_checkpoint(d)   # 매 체크포인트 판단 로그(§6-2)
    print(f"✅ decision.json: 노출 {d['target_exposure']*100:.0f}% 레짐 {d['regime_level']} "
          f"틸트{len(d['tilts'])} veto{len(d['vetoes'])} intent={d['intent']} "
          f"ck={d['checkpoint'] or '-'} (엔진은 레짐 천장·하향만 반영, AI 직접주문 없음)")
```

**(b)** Update `cmd_collect` to support intraday. Replace it (lines ~104-107):

```python
def cmd_collect(cfg, intraday=False):
    from src.engine.collect import collect_market
    snap = collect_market(cfg, intraday=intraday)
    logger.info("market_snapshot.json 저장: 레짐 %s%s", snap.get("regime_level"),
                " (intraday)" if intraday else "")
```

**(c)** Add `cmd_daily_report` after `cmd_compare`:

```python
def cmd_daily_report(cfg):
    from src.engine.daily_report import write_daily_report
    from src.notify.discord import Notifier
    text, path = write_daily_report(cfg)
    print("\n" + text + "\n")
    logger.info("일일 리포트 저장: %s", path)
    Notifier(cfg.get("secrets", {}).get("DISCORD_WEBHOOK_URL", "")).send(text[:1800])
```

**(d)** Add `daily-report` to mode choices (the line already lists `paper-run`, `compare` from Plan 1A):

```python
    ap.add_argument("mode", choices=["status", "plan", "dryrun", "live", "guard",
                                     "backtest", "collect", "decide", "review", "brief",
                                     "paper-run", "compare", "daily-report"])
```

**(e)** Add the new args (after `--all` from Plan 1A):

```python
    ap.add_argument("--intent", type=str, help="decide: defensive|full (실돈은 방어전용 권장)")
    ap.add_argument("--checkpoint", type=str, help="decide: 체크포인트 id 예 intraday-11h")
    ap.add_argument("--intraday", action="store_true", help="collect: 장중 경량 방어 스냅샷")
```

**(f)** Update dispatch: change the `collect` branch and add `daily-report`:

```python
    elif args.mode == "collect":
        cmd_collect(cfg, intraday=args.intraday)
    elif args.mode == "daily-report":
        cmd_daily_report(cfg)
```

- [ ] **Step 4: Run test to verify it passes**

Run: `python -m pytest tests/test_cli_1b.py -v`
Expected: PASS (2 passed)

- [ ] **Step 5: Commit**

```bash
git add main.py tests/test_cli_1b.py
git commit -m "feat(cli): decide intent/checkpoint+logging, collect --intraday, daily-report

Co-Authored-By: Claude Opus 4.8 <noreply@anthropic.com>"
```

---

## Task B8: Reduce-only safety test (invariant #6) + Cowork prompts + docs

**Files:**
- Test: `tests/test_guard_reduce_only.py` (Create)
- Create: `scripts/cowork_intraday.md`, `scripts/cowork_report.md`
- Modify: `docs/RUN_GUIDE.md`

- [ ] **Step 1: Write the failing test (encodes invariant #6)**

```python
# tests/test_guard_reduce_only.py
from src.engine.baseline import derisk_shares, plan_orders


def test_intraday_ai_can_only_reduce_never_buy():
    """실돈 장중: AI가 노출↑를 원해도 derisk(sell-only)는 보유를 늘리지 않는다(불변식 #6)."""
    holdings = {"005930": 3, "000660": 2}
    prices = {"005930": 70000, "000660": 120000}
    equity = 1_000_000.0
    # 현재 노출 = (210000 + 240000)/1e6 = 0.45. AI가 1.0(증가) 요구.
    tgt = derisk_shares(holdings, prices, equity, target_exposure=1.0, band=0.05)
    assert tgt == holdings                       # 증가 무시(그대로)
    orders = plan_orders(holdings, tgt, prices, equity, 0.05, {})
    assert all(o[0] != "BUY" for o in orders)    # 매수 0


def test_intraday_ai_reduce_is_applied():
    holdings = {"005930": 4}
    prices = {"005930": 70000}
    equity = 1_000_000.0   # 노출 0.28
    tgt = derisk_shares(holdings, prices, equity, target_exposure=0.1, band=0.05)
    assert tgt["005930"] < 4                      # 방어 축소 반영
    orders = plan_orders(holdings, tgt, prices, equity, 0.05, {})
    assert any(o[0] == "SELL" for o in orders)
```

- [ ] **Step 2: Run test to verify it fails or passes**

Run: `python -m pytest tests/test_guard_reduce_only.py -v`
Expected: PASS immediately (the invariant is already structural via `derisk_shares`). This test **locks in** invariant #6 so future changes can't silently break it. If it FAILS, stop — the reduce-only guarantee regressed.

- [ ] **Step 3: Create `scripts/cowork_intraday.md`**

```markdown
# Cowork 장중 방어 체크포인트 (매시간, ~6회/일)

너는 실돈 계좌의 **방어 전용 리스크 코파일럿**이다. 신규매수·노출 확대는
하지 않는다(그건 아침 리밸런스의 몫). 너의 권한은 **위험을 줄이는 방향만**이다.

## 매시간 할 일
1. 최신 시장상태 수집:
   `python main.py collect --intraday`
   (KOSPI 등락·보유 손익·미국 선물/전일·레짐을 state/market_snapshot.json 으로 갱신)
2. `state/market_snapshot.json` 과 `state/positions.json`(보유·손익)을 읽는다.
3. 직접 조사: 장중 급변 뉴스, 지수 급락, 보유종목 악재/VI 여부.
4. **판단 — 방어가 필요한가?**
   - 평온하면 **아무것도 하지 않는다**(저회전 유지가 미덕. 과매매 금지).
   - 하락/악재 신호면 노출을 낮춰 선제 방어:
     ```
     python main.py decide --exposure <낮춘값 0~1> --intent defensive \
       --checkpoint intraday-<시각>h --vetoes <위험종목코드> \
       --reason "<무엇을 보고 왜 줄이는지 1~2문장>"
     ```
   - 노출은 **현재보다 낮게만** 의미가 있다(엔진이 상향은 무시).
5. 30분마다 도는 cron `guard` 가 이 decision 을 읽어 **매도로 방어 집행**한다.
   너는 판단만, 집행은 결정론적 cron 이 한다.

## 원칙
- "수비는 적극적으로, 공격은 인내심 있게." 자주 보되, 자주 사지 마라.
- 확신이 없으면 노출을 건드리지 마라(현 상태 유지).
- 모든 판단은 자동으로 `journal/decisions.jsonl` + `journal/ai_notes/` 에 기록된다.
```

- [ ] **Step 4: Create `scripts/cowork_report.md`**

```markdown
# Cowork 마감 일일 리포트 (장 마감 후, 예: 15:40)

장 마감 후 하루를 복기하는 **서술형 일일 리포트**를 작성한다.

## 할 일
1. 결정론적 리포트를 먼저 생성:
   `python main.py daily-report`
   (사실 컴파일 → journal/reports/<오늘>.md + Discord)
2. 다음 파일들을 읽는다:
   - `journal/reports/<오늘>.md` (오늘의 사실)
   - `journal/decisions.jsonl` (오늘 내가 한 AI 판단들)
   - `journal/daily.jsonl`, `journal/paper/*/daily.jsonl` (실돈·슬리브 성과)
3. **서술형 분석을 `journal/ai_notes/<오늘>.md` 에 append** 한다:
   - 오늘 시장 해석(무슨 일이 있었나)
   - 시스템이 한 일(매수/방어/무동작)과 그 적절성
   - **내 판단 자가복기**: 장중 방어 결정이 맞았나/과했나/늦었나
   - 액티브 슬리브 vs 실돈 vs KODEX200 (`python main.py compare`)
   - 내일 관전포인트 · 오늘 배운 점
4. 핵심 3~5줄 요약을 Discord 로 전송(선택).

## 원칙
- 숫자(daily-report)는 결정론이 만든다. 너는 **의미·교훈·내일 대비**를 더한다.
- 이 노트는 향후 알고리즘 개선의 학습 코퍼스다 — 솔직한 자가복기가 가치.
```

- [ ] **Step 5: Update `docs/RUN_GUIDE.md`**

In §1 (체크리스트), under the Cowork scheduling item, add:

```markdown
   - **장중 방어**: 평일 09:30~15:00 매시간, 프롬프트=[scripts/cowork_intraday.md](../scripts/cowork_intraday.md) (실돈 방어 전용 — 노출↓/veto만).
   - **마감 리포트**: 평일 15:40, 프롬프트=[scripts/cowork_report.md](../scripts/cowork_report.md) (서술형 일일 리포트).
```

In §3 (명령어 레퍼런스 table), add rows:

```markdown
| `collect --intraday` | 장중 경량 방어 스냅샷 갱신 | ❌ |
| `decide --intent defensive --checkpoint intraday-11h` | 장중 방어 결정 기록(+판단 로그) | ❌ |
| `daily-report` | 결정론적 일일 리포트 생성(파일+Discord) | ❌ |
```

Optionally add a cron line for the deterministic report (Cowork-independent floor):

```cron
40 15 * * 1-5 cd ~/koreainvest_autotrade && /home/deepwonwoo/miniconda3/bin/python main.py daily-report >> logs/cron.log 2>&1
```

- [ ] **Step 6: Commit**

```bash
git add tests/test_guard_reduce_only.py scripts/cowork_intraday.md scripts/cowork_report.md docs/RUN_GUIDE.md
git commit -m "feat(cowork): intraday/report prompts + reduce-only invariant test + RUN_GUIDE

Co-Authored-By: Claude Opus 4.8 <noreply@anthropic.com>"
```

---

## Task B9: Full regression

- [ ] **Step 1: Run the entire suite**

Run: `python -m pytest -q`
Expected: PASS — all Plan 1A + 1B tests plus the pre-existing suite. Live behavior (`run_once`) is untouched; `run_guard` reduce-only is now locked by `tests/test_guard_reduce_only.py`.

- [ ] **Step 2: Manual smoke (offline-safe paths)**

```bash
python main.py daily-report      # writes journal/reports/<today>.md, prints, no crash
python main.py decide --exposure 0.6 --intent defensive --checkpoint intraday-11h --reason "test"
```
Expected: `daily-report` prints a report; `decide` prints the intent/checkpoint line and appends to `journal/decisions.jsonl`.

- [ ] **Step 3: Commit (if any doc tweaks)**

```bash
git add -A && git commit -m "chore: Plan 1B regression pass

Co-Authored-By: Claude Opus 4.8 <noreply@anthropic.com>" || echo "nothing to commit"
```

---

## Self-Review (completed during authoring)

**1. Spec coverage (§ → task):**
- §3-5 hourly intraday checkpoints update `decision.json` → `decide --intent --checkpoint` (B2, B7) + `cowork_intraday.md` (B8).
- §3-5 intraday `collect` → B4 (`collect --intraday`, `build_intraday_snapshot`).
- §3-5 execution = deterministic 30-min cron guard floor → unchanged existing `run_guard`; reduce-only locked by B8 test.
- §3-5 asymmetric mandate (live=reduce-only / paper=full dynamic) → live reduce-only is structural (`derisk_shares`) + B8 test (invariant #6); paper full-dynamic delivered in Plan 1A (`active_exposure` clamps to ceiling but follows AI within it).
- §3-5 schema `intent`/`checkpoint`/`ts` → B2 (`ts` already existed in schema).
- §3-5 per-checkpoint judgment logging → B3 (`ailog.log_decision_checkpoint`) wired in B7 `cmd_decide`.
- §3-5 reliability (Cowork sleep → cron floor) → documented in `cowork_intraday.md` (B8) and the optional deterministic `daily-report` cron (B8).
- §6-2 AI judgment log (decisions.jsonl + ai_notes) → B3 + `cowork_report.md`/`cowork_intraday.md` (ai_notes appends).
- §6-3 daily report: deterministic floor + Cowork narrative → B5 (`daily_report`), B7 (`daily-report` cmd), B8 (`cowork_report.md`); dashboard exposure → B6 (`/api/report`).
- §6-1 dashboard compare tab → B6 (`/api/compare`). (HTML/JS tab rendering of these APIs is a thin follow-up; the data is now served — kept minimal per YAGNI and to avoid editing the unread `index.html` blind.)
- §5-1 pre-backtest of active ruleset → B1 (`scripts/bt_active.py`).
- §5-4 defensive-layer measurement → supported by the data B3/B5 now capture (checkpoint timing + MDD/drawdown in daily.jsonl); the measurement itself is an analysis activity over these logs, not new product code.
- §7 invariant #6 (live intraday reduce-only) → B8 test.

**Known minor follow-up (not a gap):** rendering the new `/api/report` and `/api/compare` data as visible tabs in `dashboard/templates/index.html`. Deferred deliberately — requires reading the template; the APIs make the data available now. Flagged so it is not forgotten.

**2. Placeholder scan:** none — every code/test step has complete content.

**3. Type consistency:** `schema.write_decision(..., intent, checkpoint)` / `validate` keys, `log_decision_checkpoint(decision, journal_dir)`, `build_intraday_snapshot(regime_level, kospi, us, positions, etf_proxy, ts)`, `build_daily_report(cfg, today, journal_dir)` / `write_daily_report(...) -> (text, path)`, `_latest_report(base)`, and the `main.py` arg names (`--intent`/`--checkpoint`/`--intraday`) are consistent across tasks and tests.
