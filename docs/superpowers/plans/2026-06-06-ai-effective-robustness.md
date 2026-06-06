# AI-Effective + Exit Improvement + Robustness — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: superpowers:executing-plans (inline). Steps use `- [ ]`.

**Goal:** AI(Cowork)를 자본인지·자가복기·단호한 방어로 실효화(A), 트레일링 손절 −18%→−10%로 청산 개선(E), KIS 오류 견고성(D)을 더해 더 안정적으로 수익 내는 시스템으로.

**Architecture:** 순수함수(`affordable_map`·`summarize_brief`·`safe_run`)를 TDD로 만들고, collect 스냅샷 enrich·`main.py brief`·Cowork 프롬프트 v4·KIS 재시도 강화를 얹는다. E는 config 한 줄(검증된 값).

**Tech Stack:** Python, pandas, pytest, KIS REST.

> 스펙: [../specs/2026-06-06-ai-effective-robustness-design.md](../specs/2026-06-06-ai-effective-robustness-design.md). 선행: v3(main).

---

### Task 1: (E) 트레일링 손절 −18% → −10%

**Files:** Modify `config/config.yaml`

- [ ] **Step 1: config 변경** — `risk.trailing_stop` 를 교체:
```yaml
  trailing_stop: -0.10   # 트레일링(고점 대비). 백테스트 검증: -18→-10이 Sharpe·MDD 개선
```

- [ ] **Step 2: 검증 로드** — `python -c "import yaml; assert yaml.safe_load(open('config/config.yaml'))['risk']['trailing_stop']==-0.10; print('OK')"`

- [ ] **Step 3: 백테스트 재생성 + 확인** — `python main.py backtest 20200101 2>/dev/null | grep -A3 "② 종목"` → Sharpe≈1.54·MDD≈−20.5% 확인(벤치 우위 유지).

- [ ] **Step 4: 커밋** — `git add config/config.yaml docs/backtest_report.md && git commit -m "tune: tighten trailing stop -18%->-10% (better Sharpe+MDD, backtested)"`

---

### Task 2: (A) affordable_map — 매수가능 종목 판정

**Files:** Modify `src/portfolio/sizing.py` · Test `tests/test_affordable.py`

- [ ] **Step 1: 실패 테스트**

`tests/test_affordable.py`:
```python
from src.portfolio.sizing import affordable_map


def test_affordable_map(cfg):
    # equity 1,000,000 → N=4, budget=min(250000, 350000)=250000
    prices = {"A": 360_500, "B": 16_690}     # A>250k 불가, B 가능
    m = affordable_map(prices, 1_000_000, cfg)
    assert m["A"] is False and m["B"] is True


def test_affordable_map_zero_equity(cfg):
    assert affordable_map({"A": 100}, 0, cfg) == {"A": False}
```

- [ ] **Step 2: 실패 확인** — `python -m pytest tests/test_affordable.py -q` → FAIL (ImportError)

- [ ] **Step 3: 구현** — `src/portfolio/sizing.py` 끝에 추가:
```python
def affordable_map(prices: dict, equity: float, cfg: dict) -> dict[str, bool]:
    """현 평가액으로 각 종목을 1주 이상 의미있게 살 수 있나(sizing과 동일 예산 기준)."""
    scfg = cfg.get("strategy", {})
    rcfg = cfg.get("risk", {})
    n = target_position_count(equity, float(scfg.get("min_position_value", 250000)),
                              int(scfg.get("max_positions", 5)))
    if n <= 0 or equity <= 0:
        return {c: False for c in prices}
    budget = min(equity / n, float(rcfg.get("per_name_cap", 0.35)) * equity)
    return {c: bool(p > 0 and budget >= p) for c, p in prices.items()}
```

- [ ] **Step 4: 통과 확인** — PASS

- [ ] **Step 5: 커밋** — `git add src/portfolio/sizing.py tests/test_affordable.py && git commit -m "feat: affordable_map (which stocks are buyable at current capital)"`

---

### Task 3: (A) collect 스냅샷에 계좌·매수가능 추가

**Files:** Modify `src/engine/collect.py`

- [ ] **Step 1: 계좌·affordable enrich** — `snap["stocks"] = stocks` 다음, `state.save_json(...)` 전에:
```python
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
```
(주의: 기존 `snap["stocks"] = stocks` 한 줄을 위 블록으로 교체 — 중복 대입 제거.)

- [ ] **Step 2: import 확인** — `python -c "import src.engine.collect; print('OK')"` → OK

- [ ] **Step 3: 커밋** — `git add src/engine/collect.py && git commit -m "feat: collect adds account equity + per-stock affordable flag"`

---

### Task 4: (A) summarize_brief — 자가복기 집계

**Files:** Modify `src/engine/review.py` · Test `tests/test_brief.py`

- [ ] **Step 1: 실패 테스트**

`tests/test_brief.py`:
```python
from src.engine.review import summarize_brief


def test_summarize_brief():
    decisions = [{"target_exposure": 1.0, "tilts": {}, "vetoes": []},
                 {"target_exposure": 0.6, "tilts": {"A": 1.3}, "vetoes": ["B"]}]
    daily = [{"equity": 1_000_000}, {"equity": 980_000}]
    s = summarize_brief(decisions, daily, days=7)
    assert s["n_decisions"] == 2
    assert s["ai_active_days"] == 1          # 두번째만 노출↓/틸트/veto
    assert s["equity_start"] == 1_000_000 and s["equity_end"] == 980_000
```

- [ ] **Step 2: 실패 확인** — `python -m pytest tests/test_brief.py -q` → FAIL

- [ ] **Step 3: 구현** — `src/engine/review.py` 에 추가:
```python
def summarize_brief(decisions: list, daily: list, days: int = 7) -> dict:
    """최근 days일 AI 결정 + 일별 평가액 요약."""
    rec_dec = decisions[-days:]
    rec_day = daily[-days:]
    eqs = [d["equity"] for d in rec_day if isinstance(d.get("equity"), (int, float))]
    active = sum(1 for d in rec_dec
                 if float(d.get("target_exposure", 1.0)) < 1.0 or d.get("tilts") or d.get("vetoes"))
    return {"n_decisions": len(rec_dec), "n_days": len(rec_day), "ai_active_days": active,
            "equity_start": eqs[0] if eqs else None, "equity_end": eqs[-1] if eqs else None}
```

- [ ] **Step 4: 통과 확인** — PASS

- [ ] **Step 5: 커밋** — `git add src/engine/review.py tests/test_brief.py && git commit -m "feat: summarize_brief (recent AI decisions + outcomes)"`

---

### Task 5: (A) main.py brief 모드 — AI 자가복기 리포트

**Files:** Modify `src/engine/review.py` · Modify `main.py`

- [ ] **Step 1: build_brief 작성** — `src/engine/review.py` 에 추가(파일들 읽어 텍스트 리포트):
```python
def build_brief(journal_dir: str = "journal", state_dir: str = "state", days: int = 7) -> str:
    import json
    from pathlib import Path
    decisions = _read_daily(Path(journal_dir) / "decisions.jsonl")
    daily = _read_daily(Path(journal_dir) / "daily.jsonl")
    s = summarize_brief(decisions, daily, days)
    lines = [f"# AI 장전 브리핑 (최근 {days}일 자가복기)", ""]
    if s["equity_start"] and s["equity_end"]:
        chg = (s["equity_end"] / s["equity_start"] - 1) * 100
        lines.append(f"- 평가액: {s['equity_start']:,.0f} → {s['equity_end']:,.0f}원 ({chg:+.1f}%)")
    lines.append(f"- AI 개입 결정: {s['ai_active_days']}/{s['n_decisions']}건 (노출↓·틸트·veto)")
    lines.append("")
    lines.append("## 최근 AI 결정 (내 판단이 맞았는지 복기)")
    for d in decisions[-days:]:
        lines.append(f"- {str(d.get('ts',''))[:10]} 노출 {d.get('target_exposure')} "
                     f"tilt{len(d.get('tilts') or {})} veto{d.get('vetoes') or []} | {(d.get('reason') or '')[:60]}")
    pos = json.loads((Path(state_dir) / "positions.json").read_text()) \
        if (Path(state_dir) / "positions.json").exists() else {}
    if pos.get("holdings"):
        lines.append("\n## 현재 보유(손익)")
        for c, h in pos["holdings"].items():
            lines.append(f"- {h.get('name', c)} {h.get('qty')}주 손익 {h.get('pnl_rate', 0)*100:+.1f}%")
    return "\n".join(lines)
```

- [ ] **Step 2: main.py 에 brief 모드** — `cmd_review` 다음에 추가 + 라우팅·choices:
```python
def cmd_brief(cfg):
    from src.engine.review import build_brief
    print("\n" + build_brief() + "\n")
```
`choices` 에 `"brief"` 추가, 라우팅에 `elif args.mode == "brief": cmd_brief(cfg)`.

- [ ] **Step 3: 확인** — `python -c "import main, src.engine.review; print('OK')"` && `python main.py brief 2>/dev/null | head -5`

- [ ] **Step 4: 커밋** — `git add src/engine/review.py main.py && git commit -m "feat: main.py brief (AI morning self-review report)"`

---

### Task 6: (D) safe_run — 크래시 대신 안전중단+알림

**Files:** Modify `src/engine/trader.py` · Modify `main.py` · Test `tests/test_safe_run.py`

- [ ] **Step 1: 실패 테스트**

`tests/test_safe_run.py`:
```python
from src.engine.trader import safe_run


class _N:
    def __init__(self): self.msgs = []
    def send(self, m): self.msgs.append(m)


def test_safe_run_catches_and_alerts():
    n = _N()
    out = safe_run(lambda: (_ for _ in ()).throw(RuntimeError("boom")), n, "LIVE")
    assert out is None and any("실패" in m for m in n.msgs)


def test_safe_run_passes_through():
    assert safe_run(lambda: 42, None, "X") == 42
```

- [ ] **Step 2: 실패 확인** — `python -m pytest tests/test_safe_run.py -q` → FAIL

- [ ] **Step 3: 구현** — `src/engine/trader.py` 에 추가:
```python
def safe_run(fn, notifier=None, label: str = "run"):
    """fn 실행 중 예외 시 크래시 대신 로그+알림+None 반환(무인 안정성)."""
    try:
        return fn()
    except Exception as e:  # noqa: BLE001
        logger.exception("[%s] 실행 실패", label)
        if notifier is not None:
            try:
                notifier.send(f"⚠️ [{label}] 점검 실패(주문 없음): {e}")
            except Exception:  # noqa: BLE001
                pass
        return None
```

- [ ] **Step 4: main.py live/guard 가 safe_run 사용** — `cmd_live` 의 실행부를:
```python
    from src.engine.trader import run_once, safe_run
    from src.notify.discord import Notifier
    logger.warning("⚠️ LIVE 모드 — 실제 주문이 발생합니다.")
    notifier = Notifier(cfg["secrets"].get("DISCORD_WEBHOOK_URL", ""))
    snap = safe_run(lambda: run_once(cfg, live=True, enable_orders=True), notifier, "LIVE")
    if snap:
        logger.info("LIVE 완료. 평가액 %s원", f"{snap['equity']:,.0f}")
```
그리고 `cmd_guard` 도 동일 패턴(`run_guard` 를 `safe_run(lambda: run_guard(...), notifier, "GUARD")`).

- [ ] **Step 5: 통과 확인** — `python -m pytest tests/test_safe_run.py -q` → PASS && `python -c "import main; print('OK')"`

- [ ] **Step 6: 커밋** — `git add src/engine/trader.py main.py tests/test_safe_run.py && git commit -m "feat: safe_run wrapper — live/guard fail-safe with alert instead of crash"`

---

### Task 7: (D) KIS 요청 5xx 재시도 강화

**Files:** Modify `src/kis/client.py`

- [ ] **Step 1: 재시도 횟수↑** — `_request` 시그니처의 `max_retries=4` 를 `max_retries=6` 으로, 그리고 백오프 상한을 추가:
```python
    def _request(self, method: str, path: str, tr_id: str, *,
                 params: dict | None = None, body: dict | None = None,
                 hashkey: bool = False, max_retries: int = 6) -> dict:
```
그리고 백오프 라인 `wait = 0.5 * (2 ** attempt)` 를:
```python
                wait = min(0.5 * (2 ** attempt), 8.0)  # 상한 8초
```

- [ ] **Step 2: import·동작 확인** — `python -c "import src.kis.client; print('OK')"` && `python main.py status 2>&1 | tail -3` (정상 조회).

- [ ] **Step 3: 커밋** — `git add src/kis/client.py && git commit -m "feat: harden KIS request retries (4->6, capped backoff) for transient 5xx"`

---

### Task 8: (A) Cowork 프롬프트 v4

**Files:** Modify `scripts/cowork_morning.md`

- [ ] **Step 1: 프롬프트 개정** — "1. 데이터 수집" 에 `brief` 추가, "2. 종합 판단" 에 자본인지·단호한 방어 추가:
  - 데이터 수집 순서: `python main.py collect` → `python main.py brief`(자가복기) 읽기 → 웹으로 뉴스·이벤트 리스크 조사.
  - **자본 인지**: `stocks[code].affordable == false` 종목엔 틸트/veto 낭비 금지(어차피 못 삼). `account.equity` 참고.
  - **단호한 방어**: 평소 1.0이되, **이벤트 리스크(지정학 충돌·美선물 급락·VIX급등·섹터/개별 악재) 의심 시 주저없이 0.5/0.3/0**. "애매하면 정상조정으로 넘기지 말고 줄여라."
  - **자가복기**: brief의 과거 결정·성과를 보고 반복 실수 교정(예: 지난 틸트가 안 먹혔으면 이유 점검).

- [ ] **Step 2: 커밋** — `git add scripts/cowork_morning.md && git commit -m "docs: Cowork prompt v4 (brief self-review + capital-aware + decisive event-risk defense)"`

---

### Task 9: 전체 그린 + 스모크

- [ ] **Step 1: 전체 테스트** — `python -m pytest -q` → all PASS (기존 + 신규 affordable/brief/safe_run)
- [ ] **Step 2: collect 스모크** — `python main.py collect` → `stocks[*].affordable`·`account.equity` 포함 확인
- [ ] **Step 3: brief 스모크** — `python main.py brief` → 최근 결정·보유 요약 출력
- [ ] **Step 4: dryrun 스모크** — `python main.py dryrun` → 정상(트레일링 −10% 반영)
- [ ] **Step 5: 백테스트 확인** — `python main.py backtest 20200101` 요약 Sharpe≈1.54

---

## Self-Review 메모
- 스펙 커버: A(affordable T2·T3 / brief T4·T5 / 프롬프트 T8 / 측정=기존) · E(트레일링 T1) · D(safe_run T6 / KIS재시도 T7). 
- E는 baseline 변경 → 백테스트 재생성(T1·T9-S5)으로 검증, 나머지는 baseline 불변.
- 타입 일관성: `affordable_map(prices,equity,cfg)→{code:bool}`, `summarize_brief(decisions,daily,days)`, `build_brief(journal_dir,state_dir,days)`, `safe_run(fn,notifier,label)`.
