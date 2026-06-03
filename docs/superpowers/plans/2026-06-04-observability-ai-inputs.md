# Observability + AI Flows + Sector Cap — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: superpowers:executing-plans (inline). Steps use `- [ ]`.

**Goal:** 1주 운용 대비 — baseline vs AI 효과 측정 로깅, 외국인·기관 수급 AI 입력, 섹터 쏠림 하드 가드를 추가(baseline 로직 불변 → 백테스트 수치 동일).

**Architecture:** 순수함수(`apply_sector_cap`·flows 파서·review 집계)를 TDD로 만들고, planner가 baseline/final을 함께 노출, trader가 섹터캡 적용+양쪽 로깅+아카이브, collect가 수급 enrich.

**Tech Stack:** Python, pandas, pytest, KIS REST.

> 스펙: [../specs/2026-06-04-observability-ai-inputs-design.md](../specs/2026-06-04-observability-ai-inputs-design.md). 선행: v3(main).

---

### Task 1: apply_sector_cap (섹터 쏠림 트림)

**Files:** Modify `src/portfolio/sizing.py` · Test `tests/test_sector_cap.py`

- [ ] **Step 1: 실패 테스트**

`tests/test_sector_cap.py`:
```python
from src.portfolio.sizing import apply_sector_cap


def test_trims_over_cap_sector():
    target = {"005930": 4, "000660": 1, "035420": 1}      # semi, semi, internet
    prices = {"005930": 100, "000660": 300, "035420": 100}
    sectors = {"005930": "semi", "000660": "semi", "035420": "internet"}
    # equity 1000: semi=400+300=700(70%)>60% → 작은 종목(000660=300) 제거 → semi=400(40%)
    out = apply_sector_cap(target, prices, 1000, sectors, 0.6)
    assert "000660" not in out and "005930" in out and "035420" in out


def test_noop_when_within_cap():
    target = {"005930": 2, "035420": 2}
    prices = {"005930": 100, "035420": 100}
    sectors = {"005930": "semi", "035420": "internet"}
    assert apply_sector_cap(target, prices, 1000, sectors, 0.6) == target
```

- [ ] **Step 2: 실패 확인** — `python -m pytest tests/test_sector_cap.py -q` → FAIL

- [ ] **Step 3: 구현** — `src/portfolio/sizing.py` 끝에 추가:
```python
def apply_sector_cap(target_shares: dict, prices: dict, equity: float,
                     sectors: dict, max_pct: float) -> dict:
    """한 섹터 노출이 max_pct(평가액 대비) 초과면, 그 섹터 한계(최소금액) 종목부터
    제거해 상한 이내로. 종목당상한<섹터상한이라 한계 종목 제거만으로 항상 해소."""
    if equity <= 0 or max_pct <= 0 or not sectors:
        return dict(target_shares)
    out = dict(target_shares)
    cap = max_pct * equity
    while True:
        sect_val: dict[str, float] = {}
        for c, q in out.items():
            s = sectors.get(c, "_other")
            sect_val[s] = sect_val.get(s, 0.0) + prices.get(c, 0) * q
        over = [s for s, v in sect_val.items() if v > cap]
        if not over:
            return out
        s = over[0]
        members = [(c, prices.get(c, 0) * out[c]) for c in out if sectors.get(c, "_other") == s]
        members.sort(key=lambda x: x[1])      # 최소 금액(한계) 먼저
        del out[members[0][0]]
```

- [ ] **Step 4: 통과 확인** — PASS

- [ ] **Step 5: 커밋** — `git add src/portfolio/sizing.py tests/test_sector_cap.py && git commit -m "feat: apply_sector_cap (sector concentration hard guard)"`

---

### Task 2: config 섹터맵 + 상한

**Files:** Modify `config/config.yaml`

- [ ] **Step 1: risk 블록에 추가** — `risk:` 아래 `max_drawdown` 다음 줄에:
```yaml
  max_sector_exposure: 0.6   # 한 섹터(반도체 등) 노출 상한(평가액 대비)
```

- [ ] **Step 2: 파일 끝(ops 위)에 섹터맵 추가**:
```yaml
# --- 섹터 분류 (쏠림 가드용) ---
sectors:
  "005930": semi
  "000660": semi
  "009150": semi
  "011070": semi
  "034220": semi
  "051910": battery_chem
  "373220": battery_chem
  "009830": battery_chem
  "207940": bio
  "068270": bio
  "005380": auto
  "000270": auto
  "035420": internet
  "035720": internet
  "028260": materials
  "005490": materials
  "010950": energy
  "017670": telecom
  "006360": construction
  "003490": airline
```

- [ ] **Step 3: 검증** — `python -c "import yaml; c=yaml.safe_load(open('config/config.yaml')); assert c['risk']['max_sector_exposure']==0.6; assert c['sectors']['000660']=='semi'; print('OK')"`

- [ ] **Step 4: 커밋** — `git add config/config.yaml && git commit -m "config: sector map + max_sector_exposure"`

---

### Task 3: planner 가 baseline 노출/후보 노출

**Files:** Modify `src/engine/planner.py`

- [ ] **Step 1: plan dict에 baseline 필드 추가** — `plan = {...}` 부분을:
```python
    plan = {"ranked": ov["ranked"], "weights": ov["weights"], "regime_level": level,
            "exposure": ov["exposure"], "reason": reason, "mode": "stock_momentum",
            "baseline_exposure": b["exposure"], "baseline_ranked": b["ranked"]}
```

- [ ] **Step 2: 확인** — `python -c "import src.engine.planner; print('OK')"` → OK

- [ ] **Step 3: 커밋** — `git add src/engine/planner.py && git commit -m "feat: planner exposes baseline exposure/ranked for logging"`

---

### Task 4: Journal.archive (아카이브 메서드)

**Files:** Modify `src/utils/logger.py` · Test `tests/test_journal_archive.py`

- [ ] **Step 1: 실패 테스트**

`tests/test_journal_archive.py`:
```python
import json
from src.utils.logger import Journal


def test_archive_appends_jsonl(tmp_path):
    j = Journal(journal_dir=str(tmp_path))
    j.archive("decisions.jsonl", {"target_exposure": 0.6})
    j.archive("decisions.jsonl", {"target_exposure": 1.0})
    lines = (tmp_path / "decisions.jsonl").read_text().strip().splitlines()
    assert len(lines) == 2
    rec = json.loads(lines[0])
    assert rec["target_exposure"] == 0.6 and "ts" in rec
```

- [ ] **Step 2: 실패 확인** — `python -m pytest tests/test_journal_archive.py -q` → FAIL

- [ ] **Step 3: 구현** — `src/utils/logger.py` 의 `Journal` 클래스에 메서드 추가:
```python
    def archive(self, filename: str, record: dict):
        rec = {"ts": dt.datetime.now(KST).isoformat(), **record}
        with open(self.dir / filename, "a", encoding="utf-8") as f:
            f.write(json.dumps(rec, ensure_ascii=False, default=str) + "\n")
```

- [ ] **Step 4: 통과 확인** — PASS

- [ ] **Step 5: 커밋** — `git add src/utils/logger.py tests/test_journal_archive.py && git commit -m "feat: Journal.archive for jsonl archives"`

---

### Task 5: trader — 섹터캡 + baseline/final 로깅 + avg_price + 결정 아카이브

**Files:** Modify `src/engine/trader.py`

- [ ] **Step 1: 섹터캡 적용** — `run_once` 의 `target_shares = baseline_target_shares(...)` 다음 줄에:
```python
        from src.portfolio.sizing import apply_sector_cap
        target_shares = apply_sector_cap(target_shares, prices, equity,
                                         cfg.get("sectors", {}),
                                         float(cfg.get("risk", {}).get("max_sector_exposure", 1.0)))
```

- [ ] **Step 2: baseline 목표 계산(로깅용)** — 같은 블록 아래(orders 계산 전)에:
```python
    baseline_shares = baseline_target_shares(plan.get("baseline_ranked", plan["ranked"]),
                                             prices, plan.get("baseline_exposure", plan["exposure"]),
                                             equity, cfg)
```

- [ ] **Step 3: 스냅샷에 baseline·avg_price 추가** — `_snapshot` 호출 부분을 직접 스냅샷 구성으로 바꾸기 어렵다면, `_snapshot` 함수의 holdings dict에 avg_price/pnl 추가 + run_once에서 baseline/final 기록. `_snapshot` 내 holdings 컴프리헨션을 교체:
```python
        "holdings": {c: {"name": name_map.get(c, h.name), "qty": h.qty,
                         "avg_price": h.avg_price, "cur": h.cur_price,
                         "pnl_rate": round(h.cur_price / h.avg_price - 1, 4) if h.avg_price else 0,
                         "value": h.value} for c, h in holdings_after.items()},
```
그리고 `run_once` 에서 `snap = _snapshot(...)` 다음에:
```python
    snap["baseline_targets"] = baseline_shares
    snap["final_targets"] = target_shares
    journal.archive("snapshots.jsonl", {"regime": plan["regime_level"],
                                        "exposure": plan["exposure"],
                                        "baseline_exposure": plan.get("baseline_exposure")})
    dec = state.load_json("decision.json", None)
    if dec:
        journal.archive("decisions.jsonl", dec)
```
(`journal.daily(snap)` 는 그대로 — 이제 baseline/final 포함해 daily.jsonl에 남음.)

- [ ] **Step 4: import·구조 확인** — `python -c "import src.engine.trader; print('OK')"` → OK

- [ ] **Step 5: 커밋** — `git add src/engine/trader.py && git commit -m "feat: trader applies sector cap, logs baseline vs final + avg_price + decision archive"`

---

### Task 6: data/flows.py — 수급 파서 + 조회

**Files:** Create `src/data/flows.py` · Modify `src/kis/endpoints.py`·`src/kis/client.py` · Test `tests/test_flows.py`

- [ ] **Step 1: 실패 테스트(파서, 순수)**

`tests/test_flows.py`:
```python
from src.data.flows import summarize_flows


def test_summarize_flows_sums_recent():
    # KIS 응답 모사: 최근일자 우선, 외국인/기관 순매수 수량
    rows = [
        {"stck_bsop_date": "20260604", "frgn_ntby_qty": "1000", "orgn_ntby_qty": "-200"},
        {"stck_bsop_date": "20260603", "frgn_ntby_qty": "500", "orgn_ntby_qty": "300"},
        {"stck_bsop_date": "20260602", "frgn_ntby_qty": "-100", "orgn_ntby_qty": "100"},
    ]
    s = summarize_flows(rows, days=2)
    assert s["foreign_net"] == 1500          # 최근 2일 외국인 합 (1000+500)
    assert s["inst_net"] == 100              # 최근 2일 기관 합 (-200+300)
    assert s["foreign_trend"] == "buy"       # 외국인 순매수>0
```

- [ ] **Step 2: 실패 확인** — `python -m pytest tests/test_flows.py -q` → FAIL

- [ ] **Step 3: 구현 파서** — `src/data/flows.py`:
```python
"""외국인·기관 수급 — AI 오버레이 입력(best-effort).
KIS 투자자 매매동향 조회 → 최근 N일 순매수 정규화. 실패 시 {} 반환.
"""
from __future__ import annotations

import logging

logger = logging.getLogger(__name__)


def _to_int(v):
    try:
        return int(str(v).replace(",", ""))
    except (TypeError, ValueError):
        return 0


def summarize_flows(rows: list[dict], days: int = 5) -> dict:
    """rows: KIS 일자별 투자자(최근일 우선). 최근 days일 외국인·기관 순매수 합·추세."""
    recent = rows[:days]
    f = sum(_to_int(r.get("frgn_ntby_qty")) for r in recent)
    o = sum(_to_int(r.get("orgn_ntby_qty")) for r in recent)
    return {"foreign_net": f, "inst_net": o,
            "foreign_trend": "buy" if f > 0 else ("sell" if f < 0 else "flat")}


def get_flows(client, code: str, days: int = 5) -> dict:
    """KIS에서 종목 투자자 매매동향 조회 → summarize. 실패 시 {}."""
    try:
        rows = client.get_investor_trend(code)
        return summarize_flows(rows, days)
    except Exception as e:  # noqa: BLE001
        logger.debug("[flows] %s 수급 조회 실패(생략): %s", code, e)
        return {}
```

- [ ] **Step 4: 통과 확인** — `python -m pytest tests/test_flows.py -q` → PASS

- [ ] **Step 5: client에 get_investor_trend 추가** — `src/kis/endpoints.py` 에 투자자 매매동향 path/TR 상수 추가(구현 시 KIS 포털 대조; 예: `PATH_INVESTOR="/uapi/domestic-stock/v1/quotations/inquire-investor"`, `TR_INVESTOR="FHKST01010900"`). `src/kis/client.py` 에 읽기전용 메서드:
```python
    def get_investor_trend(self, code: str) -> list[dict]:
        """종목 일자별 투자자(외국인·기관) 매매동향. 최근일 우선 rows."""
        data = self._get(ep.PATH_INVESTOR, ep.TR_INVESTOR,
                         {"fid_cond_mrkt_div_code": ep.MRKT_STOCK, "fid_input_iscd": code})
        return data.get("output") or []
```

- [ ] **Step 6: 커밋** — `git add src/data/flows.py src/kis/endpoints.py src/kis/client.py tests/test_flows.py && git commit -m "feat: foreign/institution flows fetch + parser (best-effort)"`

---

### Task 7: collect — 수급 enrich + 스냅샷 아카이브

**Files:** Modify `src/engine/collect.py`

- [ ] **Step 1: 종목 enrich에 flows 추가** — `stocks[code] = {...}` 의 dict에 flows 병합:
```python
            from src.data.flows import get_flows
            stocks[code] = {
                "name": u["name"],
                "close": float(s.iloc[-1]),
                "mom_pct": round(float(mom_ind(s, mom_n).iloc[-1]) * 100, 1),
                "above_ma20": bool(s.iloc[-1] > sma(s, 20).iloc[-1]),
                "above_ma60": bool(s.iloc[-1] > sma(s, 60).iloc[-1]),
                "flows": get_flows(client, code),
            }
```

- [ ] **Step 2: 스냅샷 아카이브** — `collect_market` 의 `state.save_json("market_snapshot.json", snap)` 다음에:
```python
    from src.utils.logger import Journal
    Journal().archive("snapshots.jsonl", {"regime": snap["regime_level"],
                                          "etf_close": snap["etf_proxy"]["close"]})
```

- [ ] **Step 3: 확인** — `python -c "import src.engine.collect; print('OK')"` → OK

- [ ] **Step 4: 커밋** — `git add src/engine/collect.py && git commit -m "feat: collect enriches snapshot with flows + archives snapshot"`

---

### Task 8: review 업그레이드 — AI 효과 집계

**Files:** Modify `src/engine/review.py` · Test `tests/test_review.py` (보강)

- [ ] **Step 1: 실패 테스트 보강** — `tests/test_review.py` 에 추가:
```python
from src.engine.review import ai_effect


def test_ai_effect_counts_divergence():
    daily = [
        {"exposure": 0.6, "baseline_targets": {"A": 2}, "final_targets": {"A": 1}},
        {"exposure": 1.0, "baseline_targets": {"A": 1}, "final_targets": {"A": 1}},
    ]
    e = ai_effect(daily)
    assert e["days"] == 2
    assert e["diverged_days"] == 1            # 첫날만 baseline≠final
    assert abs(e["avg_exposure"] - 0.8) < 1e-9
```

- [ ] **Step 2: 실패 확인** — `python -m pytest tests/test_review.py::test_ai_effect_counts_divergence -q` → FAIL

- [ ] **Step 3: 구현** — `src/engine/review.py` 에 추가 + `build_report` 에 반영:
```python
def ai_effect(daily: list[dict]) -> dict:
    """일별 baseline_targets vs final_targets 비교 → AI 개입 요약."""
    n = len(daily)
    diverged = sum(1 for r in daily
                   if r.get("baseline_targets") != r.get("final_targets")
                   and r.get("final_targets") is not None)
    exps = [r["exposure"] for r in daily if isinstance(r.get("exposure"), (int, float))]
    return {"days": n, "diverged_days": diverged,
            "avg_exposure": sum(exps) / len(exps) if exps else 0.0}
```
그리고 `build_report` 의 daily 블록 끝에:
```python
        e = ai_effect(daily)
        lines.append(f"- AI 개입: {e['diverged_days']}/{e['days']}일 baseline과 다른 목표 · "
                     f"평균 목표노출 {e['avg_exposure']*100:.0f}%")
```

- [ ] **Step 4: 통과 확인** — `python -m pytest tests/test_review.py -q` → PASS

- [ ] **Step 5: 커밋** — `git add src/engine/review.py tests/test_review.py && git commit -m "feat: review reports AI intervention effect"`

---

### Task 9: Cowork 프롬프트 v3

**Files:** Modify `scripts/cowork_morning.md`

- [ ] **Step 1: 수급·섹터 가이드 추가** — "2. 종합 판단" 섹션에 수급 활용 + 섹터 쏠림 경고 지침 추가:
  - 종목별 `stocks[code].flows`(외국인/기관 순매수)를 보고 강한 순매수+호재 → tilt↑, 매도세+악재 → tilt↓/veto.
  - 한 섹터(반도체 등)에 과도하게 tilt 몰지 말 것(엔진이 섹터 60% 상한으로 막지만, AI도 분산 의식). 집중/회피는 근거(수급·뉴스) 있을 때만.

- [ ] **Step 2: 커밋** — `git add scripts/cowork_morning.md && git commit -m "docs: Cowork prompt v3 (flows + sector concentration guidance)"`

---

### Task 10: 전체 그린 + 스모크 + 백테스트 불변

- [ ] **Step 1: 전체 테스트** — `python -m pytest -q` → all PASS
- [ ] **Step 2: collect 스모크** — `python main.py collect` → 종목에 flows 포함, `journal/snapshots.jsonl` 생성
- [ ] **Step 3: dryrun 스모크** — `python main.py dryrun` → 정상, `state/positions.json` 에 baseline_targets/final_targets·holdings.avg_price 존재
- [ ] **Step 4: review 스모크** — `python main.py review` → "AI 개입 …" 줄 출력
- [ ] **Step 5: 백테스트 불변** — `python main.py backtest 20200101` → CAGR 32.9%/MDD −24.8% 동일
- [ ] **Step 6: 커밋(있으면)** — 변경 없으면 생략

---

## Self-Review 메모
- 스펙 커버: 섹터캡(T1·T2·T5)·baseline/final 로깅(T3·T5)·avg_price 슬리피지데이터(T5)·아카이브(T4·T5·T7)·수급(T6·T7)·review AI효과(T8)·Cowork(T9). 슬리피지 자동집계는 데이터만 적재(수동 분석, 스펙 §2-4 범위).
- 백테스트 불변(baseline 미변경) → T10-S5로 검증.
- 타입 일관성: `apply_sector_cap(target_shares,prices,equity,sectors,max_pct)`, `summarize_flows(rows,days)`/`get_flows(client,code,days)`, `Journal.archive(filename,record)`, `ai_effect(daily)`, planner `baseline_exposure`/`baseline_ranked`.
