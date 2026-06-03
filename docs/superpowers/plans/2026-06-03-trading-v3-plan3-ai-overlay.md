# Trading v3 — Plan 3: AI 오버레이 (Implementation Plan)

> **For agentic workers:** REQUIRED SUB-SKILL: superpowers:executing-plans (inline). Steps use `- [ ]`.

**Goal:** 백테스트로 검증된 baseline 위에, Claude(Cowork)가 `decision.json v2`로 **노출 양방향 조정(하드 천장 불가침)·종목 틸트·veto**를 얹는 오버레이를 구현한다. 룰은 모든 것을 최종 클램프하고, AI는 직접 주문하지 않는다.

**Architecture:** 순수 함수 `apply_overlay`(engine/overlay.py)가 baseline(ranked+scores+floor)과 decision을 병합해 (ranked, weights, exposure)를 산출. planner가 호출, trader는 weights로 사이징. 백테스트는 오버레이를 쓰지 않음(AI 비결정적 → 검증 불가, 라이브 저널로 측정).

**Tech Stack:** Python, pandas, pytest.

> 스펙 §5. 선행: Plan 1·2(완료, 파라미터 튜닝됨).

---

### Task 1: decision.json v2 스키마

**Files:** Modify `src/agent/schema.py` · Test `tests/test_decision_schema.py`

- [ ] **Step 1: 실패 테스트**

`tests/test_decision_schema.py`:
```python
from src.agent.schema import validate


def test_v2_clamps_tilts_and_exposure():
    d = validate({"target_exposure": 1.5, "tilts": {"005930": 2.0, "000270": 0.1},
                  "vetoes": ["035720"], "regime_level": 5})
    assert d["target_exposure"] == 1.0           # [0,1] 클램프
    assert d["tilts"]["005930"] == 1.5           # [0.5,1.5] 클램프
    assert d["tilts"]["000270"] == 0.5
    assert d["vetoes"] == ["035720"]
    assert d["regime_level"] == 3


def test_backward_compat_max_exposure():
    d = validate({"max_exposure": 0.4})
    assert d["target_exposure"] == 0.4           # 구 필드 매핑
    assert d["tilts"] == {} and d["vetoes"] == []
```

- [ ] **Step 2: 실패 확인** — `python -m pytest tests/test_decision_schema.py -q` → FAIL

- [ ] **Step 3: 구현** — `src/agent/schema.py`의 `validate` 교체 + `write_decision` 확장:
```python
def validate(d: dict) -> dict:
    """필드를 안전 범위로 클램프한 정규화 dict 반환(v2)."""
    tilts = {}
    for k, v in (d.get("tilts") or {}).items():
        try:
            tilts[str(k)] = max(0.5, min(1.5, float(v)))
        except (TypeError, ValueError):
            continue
    vetoes = [str(c) for c in (d.get("vetoes") or [])]
    tgt = d.get("target_exposure", d.get("max_exposure", 1.0))  # 구 필드 호환
    return {
        "ts": d.get("ts") or dt.datetime.now(KST).isoformat(),
        "regime_level": max(0, min(3, int(d.get("regime_level", 1)))),
        "target_exposure": max(0.0, min(1.0, float(tgt))),
        "tilts": tilts,
        "vetoes": vetoes,
        "reason": str(d.get("reason", ""))[:300],
        "news_summary": str(d.get("news_summary", ""))[:500],
        "source": str(d.get("source", "cowork")),
    }


def write_decision(*, target_exposure: float, regime_level: int = 1,
                   tilts: dict | None = None, vetoes: list | None = None,
                   reason: str = "", news_summary: str = "", source: str = "cowork") -> dict:
    d = validate({"target_exposure": target_exposure, "regime_level": regime_level,
                  "tilts": tilts or {}, "vetoes": vetoes or [],
                  "reason": reason, "news_summary": news_summary, "source": source})
    state.save_json(DECISION_FILE, d)
    logger.info("[decision] 저장: 노출 %.0f%% 레짐 %d tilt%d veto%d (%s)",
                d["target_exposure"] * 100, d["regime_level"], len(d["tilts"]),
                len(d["vetoes"]), d["source"])
    return d
```
(`load_decision`의 `validate(raw)` 호출은 그대로 — age_hours 부가 로직 유지.)

- [ ] **Step 4: 통과 확인** — PASS

- [ ] **Step 5: 커밋** — `git add src/agent/schema.py tests/test_decision_schema.py && git commit -m "feat: decision.json v2 schema (target_exposure, tilts, vetoes)"`

---

### Task 2: build_baseline 가 scores 반환

**Files:** Modify `src/engine/baseline.py` · Test `tests/test_baseline_engine.py` (보강)

- [ ] **Step 1: 테스트 보강** — `tests/test_baseline_engine.py`의 `test_build_baseline_picks_uptrend` 끝에 추가:
```python
    assert "scores" in b and b["scores"][b["ranked"][0]] >= 0
```

- [ ] **Step 2: 실패 확인** — `python -m pytest tests/test_baseline_engine.py -q` → FAIL (KeyError scores)

- [ ] **Step 3: 구현** — `build_baseline` return 직전에 scores 추가:
```python
    ranked = (rank_candidates(elig_df.loc[last], score_df.loc[last])
              if exposure > 0 else [])
    scores = {c: float(score_df.loc[last][c]) for c in ranked}
    reason = f"레짐 레벨 {level}, 적격후보 {len(ranked)}종, baseline노출 {exposure:.0%}"
    return {"level": level, "exposure": exposure, "ranked": ranked,
            "scores": scores, "reason": reason}
```

- [ ] **Step 4: 통과 확인** — PASS

- [ ] **Step 5: 커밋** — `git add src/engine/baseline.py tests/test_baseline_engine.py && git commit -m "feat: build_baseline returns per-candidate scores"`

---

### Task 3: apply_overlay (engine/overlay.py)

**Files:** Create `src/engine/overlay.py` · Test `tests/test_overlay.py`

- [ ] **Step 1: 실패 테스트**

`tests/test_overlay.py`:
```python
from src.engine.overlay import apply_overlay


def test_no_decision_uses_floor():
    ov = apply_overlay(["B", "A"], {"A": 0.1, "B": 0.2}, floor=0.7, ceiling=0.9, decision=None)
    assert ov["exposure"] == 0.7
    assert ov["ranked"] == ["B", "A"]
    assert ov["weights"] == {"B": 1.0, "A": 1.0}


def test_veto_and_tilt_reorder():
    dec = {"target_exposure": 1.0, "tilts": {"A": 1.5}, "vetoes": ["C"]}
    ov = apply_overlay(["B", "A", "C"], {"A": 0.10, "B": 0.12, "C": 0.30},
                       floor=0.7, ceiling=0.9, decision=dec)
    assert "C" not in ov["ranked"]                 # veto
    assert ov["ranked"] == ["A", "B"]              # A tilt 1.5*0.10=0.15 > B 0.12
    assert ov["exposure"] == 0.9                   # 1.0 → ceiling 클램프


def test_ai_can_lower_exposure():
    dec = {"target_exposure": 0.3}
    ov = apply_overlay(["A"], {"A": 0.1}, floor=0.7, ceiling=0.9, decision=dec)
    assert ov["exposure"] == 0.3                   # 하향 허용
```

- [ ] **Step 2: 실패 확인** — FAIL

- [ ] **Step 3: 구현** — `src/engine/overlay.py`:
```python
"""AI 오버레이 — baseline(ranked+scores)에 decision(틸트/veto/노출)을 병합.
순수 함수. 룰이 하드 천장으로 노출을 클램프, AI는 직접 주문하지 않는다.
"""
from __future__ import annotations


def apply_overlay(ranked: list, scores: dict, floor: float, ceiling: float,
                  decision: dict | None) -> dict:
    """반환 {ranked, weights{code:rel}, exposure, note}."""
    if not decision:
        return {"ranked": list(ranked), "weights": {c: 1.0 for c in ranked},
                "exposure": floor, "note": ""}
    vetoes = set(decision.get("vetoes", []))
    tilts = decision.get("tilts", {})
    r = [c for c in ranked if c not in vetoes]
    eff = {c: float(scores.get(c, 0.0)) * float(tilts.get(c, 1.0)) for c in r}
    r.sort(key=lambda c: eff[c], reverse=True)
    weights = {c: float(tilts.get(c, 1.0)) for c in r}
    ai_exp = float(decision.get("target_exposure", floor))
    exposure = min(max(ai_exp, 0.0), ceiling)     # 양방향, 하드 천장 불가침
    return {"ranked": r, "weights": weights, "exposure": exposure,
            "note": str(decision.get("reason", ""))}
```

- [ ] **Step 4: 통과 확인** — PASS

- [ ] **Step 5: 커밋** — `git add src/engine/overlay.py tests/test_overlay.py && git commit -m "feat: apply_overlay merges AI decision (tilt/veto/exposure) onto baseline"`

---

### Task 4: size_positions 가중치 지원

**Files:** Modify `src/portfolio/sizing.py` · Test `tests/test_sizing.py` (보강)

- [ ] **Step 1: 테스트 보강** — `tests/test_sizing.py`에 추가:
```python
def test_weighted_allocation_tilts_budget():
    ranked = ["A", "B"]
    prices = {"A": 100, "B": 100}
    # investable 1,000,000, n=2, weights A:2 B:1 → A 2/3, B 1/3 (per_name_cap 큼)
    got = size_positions(ranked, prices, 1_000_000, n=2, per_name_cap=0.9,
                         equity=1_000_000, weights={"A": 2.0, "B": 1.0})
    assert got["A"] > got["B"]
    assert got["A"] == int(1_000_000 * (2/3) // 100)
```

- [ ] **Step 2: 실패 확인** — `python -m pytest tests/test_sizing.py -q` → FAIL (weights 인자 없음)

- [ ] **Step 3: 구현** — `size_positions`를 선택(equal budget 기준 affordability)과 배분(weights) 2단계로 교체:
```python
def size_positions(ranked_codes: list[str], prices: dict[str, int],
                   investable: float, n: int, per_name_cap: float,
                   equity: float, weights: dict | None = None) -> dict[str, int]:
    """점수 상위순 최대 n종 선택(equal budget로 매수가능 판정) 후,
    weights 가 있으면 예산을 가중배분(없으면 균등). 정수주."""
    if n <= 0 or investable <= 0:
        return {}
    eq_budget = min(investable / n, per_name_cap * equity)
    chosen: list[str] = []
    for code in ranked_codes:
        if len(chosen) >= n:
            break
        p = prices.get(code, 0)
        if p > 0 and int(eq_budget // p) >= 1:
            chosen.append(code)
    if not chosen:
        return {}
    cap_value = per_name_cap * equity
    out: dict[str, int] = {}
    if weights:
        wsum = sum(max(float(weights.get(c, 1.0)), 0.0) for c in chosen) or 1.0
    for c in chosen:
        p = prices[c]
        if weights:
            val = min(investable * (max(float(weights.get(c, 1.0)), 0.0) / wsum), cap_value)
        else:
            val = eq_budget
        sh = int(val // p)
        if sh >= 1:
            out[c] = sh
    return out
```
그리고 `baseline_target_shares`에 weights 전달 인자 추가:
```python
def baseline_target_shares(ranked_codes, prices, exposure, equity, cfg, weights=None):
    scfg = cfg.get("strategy", {})
    rcfg = cfg.get("risk", {})
    investable = exposure * equity
    n = target_position_count(investable, float(scfg.get("min_position_value", 250000)),
                              int(scfg.get("max_positions", 5)))
    return size_positions(ranked_codes, prices, investable, n,
                          float(rcfg.get("per_name_cap", 0.35)), equity, weights)
```

- [ ] **Step 4: 통과 확인** — `python -m pytest tests/test_sizing.py tests/test_baseline_shares.py -q` → PASS (기존 + 신규)

- [ ] **Step 5: 커밋** — `git add src/portfolio/sizing.py tests/test_sizing.py && git commit -m "feat: weighted budget allocation in size_positions (AI tilts)"`

---

### Task 5: planner 가 overlay 통합

**Files:** Modify `src/engine/planner.py`

- [ ] **Step 1: planner 갱신** — import에 `from src.regime.regime import exposure_ceiling_for_level`, `from src.engine.overlay import apply_overlay` 추가. `plan_today` 의 baseline 이후 + `_apply_ai_decision` 제거, 아래로:
```python
    b = build_baseline(panel_trade, index_close, cfg)
    level = b["level"]
    ceiling = exposure_ceiling_for_level(level, cfg)
    dec = schema.load_decision(float(cfg.get("ops", {}).get("decision_max_age_hours", 12)))
    ov = apply_overlay(b["ranked"], b["scores"], b["exposure"], ceiling, dec)
    reason = b["reason"] + (f" | AI({dec['source']}): {ov['note']}" if dec else "")
    plan = {"ranked": ov["ranked"], "weights": ov["weights"], "regime_level": level,
            "exposure": ov["exposure"], "reason": reason, "mode": "stock_momentum"}
    logger.info("[계획] 레짐=%d 노출=%.0f%% 후보=%s%s",
                level, plan["exposure"] * 100, plan["ranked"][:5],
                " (AI반영)" if dec else "")
    return plan
```
(`_apply_ai_decision` 함수 삭제.)

- [ ] **Step 2: import 확인** — `python -c "import src.engine.planner; print('OK')"` → OK

- [ ] **Step 3: 커밋** — `git add src/engine/planner.py && git commit -m "refactor: planner integrates apply_overlay (bidirectional exposure + tilt/veto)"`

---

### Task 6: trader 가 weights 사용

**Files:** Modify `src/engine/trader.py`

- [ ] **Step 1: 사이징 호출에 weights 전달** — `baseline_target_shares(...)` 한 줄을:
```python
        target_shares = baseline_target_shares(plan["ranked"], prices,
                                               plan["exposure"], equity, cfg,
                                               plan.get("weights"))
```

- [ ] **Step 2: import·구조 확인** — `python -c "import src.engine.trader; print('OK')"` → OK

- [ ] **Step 3: 커밋** — `git add src/engine/trader.py && git commit -m "refactor: trader passes AI weights to sizing"`

---

### Task 7: collect 스냅샷 enrich + decide CLI v2

**Files:** Modify `src/engine/collect.py` · Modify `main.py`

- [ ] **Step 1: collect.py 종목별 신호 추가** — universe(ETF 제외) 각 종목의 모멘텀·MA상태를 캐시 일봉으로 계산해 `snap["stocks"]`에 추가:
```python
    # 종목별 신호(AI 참고용) — 캐시 일봉 기반, 추가 API 없음
    from src.data.indicators import sma, momentum as mom_ind
    proxy = cfg["strategy"].get("etf_code", "069500")
    mom_n = int(cfg["strategy"].get("momentum_lookback", 120))
    stocks = {}
    for u in cfg["universe"]:
        code = u["code"]
        if code == proxy:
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
            }
        except Exception:  # noqa: BLE001
            continue
    snap["stocks"] = stocks
```
(이 블록을 `state.save_json("market_snapshot.json", snap)` 직전에 삽입.)

- [ ] **Step 2: main.py decide v2** — `cmd_decide`와 argparse를 tilts/vetoes/news 지원으로 확장:
```python
def cmd_decide(args):
    import json
    from src.agent import schema
    if args.exposure is None:
        print("사용법: python main.py decide --exposure 0.0~1.0 [--level 0~3] "
              "[--reason '...'] [--vetoes 005930,000270] [--tilts '{\"005930\":1.3}']")
        sys.exit(2)
    tilts = json.loads(args.tilts) if args.tilts else {}
    vetoes = args.vetoes.split(",") if args.vetoes else []
    d = schema.write_decision(target_exposure=args.exposure,
                              regime_level=args.level if args.level is not None else 1,
                              tilts=tilts, vetoes=vetoes,
                              reason=args.reason or "", news_summary=args.news or "")
    print(f"✅ decision.json: 노출 {d['target_exposure']*100:.0f}% 레짐 {d['regime_level']} "
          f"틸트{len(d['tilts'])} veto{len(d['vetoes'])}")
```
argparse에 추가: `ap.add_argument("--tilts"); ap.add_argument("--vetoes"); ap.add_argument("--news")`.

- [ ] **Step 3: 확인** — `python -c "import main, src.engine.collect; print('OK')"` → OK

- [ ] **Step 4: 커밋** — `git add src/engine/collect.py main.py && git commit -m "feat: enrich market snapshot with per-stock signals; decide v2 CLI (tilts/vetoes)"`

---

### Task 8: Cowork 프롬프트 v2

**Files:** Modify `scripts/cowork_morning.md`

- [ ] **Step 1: 프롬프트 재작성** — v2 의사결정(노출 양방향·틸트·veto) + 수급/뉴스/의견을 AI가 직접 조사하도록 지시. 핵심 명령 예:
```
python main.py decide --exposure <0.0~1.0> --level <0~3> \
  --vetoes <쉼표구분 코드(선택)> --tilts '{"005930":1.3,"000270":0.7}' \
  --reason "<한 줄>" --news "<시장/종목 뉴스 요약>"
```
규칙 명시: ⒜ 평소엔 exposure 1.0(룰 천장까지) ⒝ 위험 신호(미국 급락·VIX 급등·원달러 급등·악재 뉴스) 시 노출↓ ⒞ 강한 외국인·기관 순매수 + 호재 종목은 tilt>1, 약한 수급/악재는 tilt<1 또는 veto ⒟ **절대 직접 매수/매도 명령 실행 금지**(decide만).

- [ ] **Step 2: 커밋** — `git add scripts/cowork_morning.md && git commit -m "docs: Cowork prompt v2 (bidirectional exposure + tilt/veto + news)"`

---

### Task 9: 전체 그린 + 런타임 확인

- [ ] **Step 1: 전체 테스트** — `python -m pytest -q` → all PASS
- [ ] **Step 2: 런타임(주문 0)** — `python main.py plan` → 후보·노출 정상 출력(AI decision 있으면 반영)
- [ ] **Step 3: 백테스트 불변 확인** — `python main.py backtest 20200101` 요약이 직전과 동일(오버레이는 baseline 미사용 → 수치 불변)

---

## Self-Review 메모
- 스펙 §5 커버: decision v2(T1)·overlay 병합(T3·T5)·weighted 사이징(T4)·trader(T6)·collect enrich(T7)·Cowork(T8). build_baseline scores(T2)는 overlay 입력.
- 백테스트는 오버레이 미적용(weights=None, exposure=floor) → Plan 2 수치 불변(T9-S3로 검증). AI 효과는 라이브 저널로 측정(Plan 5).
- 타입 일관성: `apply_overlay(ranked,scores,floor,ceiling,decision)→{ranked,weights,exposure,note}`; `size_positions(...,weights=None)`; `baseline_target_shares(...,weights=None)`; `validate→{...,target_exposure,tilts,vetoes,news_summary}`.
- 보류(후속): `data/flows.py`(외국인·기관 수급 KIS 수집) — Cowork이 당장은 직접 조사. flows를 baseline score에 넣는 건 history 수집 검증 후.
