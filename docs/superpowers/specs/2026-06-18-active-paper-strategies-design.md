# 설계 스펙 — 액티브 전략 병행실험(paper sleeves) + 전략 플러그인 기반

> 작성: 2026-06-18 · 상태: 합의됨(사용자 최종 검토 대기) · 대상: KIS 국내주식 자동매매
> 선행: [v3 재설계 스펙](2026-06-03-trading-system-v3-redesign-design.md) · [RUN_GUIDE](../../RUN_GUIDE.md)

## 0. 한 줄 요약

**검증된 느린 추세추종은 실돈 그대로 두고, "역동적 AI 액티브 매매" 전략들을 모의계좌(paper) 슬리브로 병행 운용해 — 실돈·벤치마크(KODEX200)를 실제로 이기는지 데이터로 증명하는 실험 플랫폼.** 동시에 Cowork를 **아침 1회 조언자 → 장중 상시 "방어 코파일럿"** 으로 승격해 실돈의 하락장 대응을 기민하게 한다. 실돈 위험 0, 단계적(Phase 1→2→3) 확장.

**관통 원칙: "수비는 적극적으로, 공격은 인내심 있게"(active in defense, patient in offense).** AI 판단 빈도↑는 방어에 쓰고(비대칭·저마찰), 추격 매수 빈도↑는 피한다(소액 고마찰).

## 1. 배경 & 동기

1주일 실돈(≈100만) 운용 회고:
- 시스템은 **삼성전자 한 번 매수 후 보유** — 이는 고장이 아니라 **20거래일 리밸런스 게이팅의 정상 동작**(다음 리밸런스 ~7월 초). 직전 폭락장에서 벤치마크를 이김(−4% vs KODEX200 −7.5%).
- **진짜 문제 = 기대(역동적 AI 단타)와 설계(저회전 추세추종)의 불일치.** 사용자는 dynamic한 실시간 AI 판단 매매를 기대.

데이터 현실(4라운드·~35변형 백테스트):
- **단타(1일/5일 리밸런스)는 소액에서 확실히 손해** — MDD −47%, 샤프 급락. 마찰비용(왕복 ~0.4~0.5%)이 시간대와 무관하게 수익을 잠식. v1이 정확히 단타였고 폐기됨.
- 자본이 #1 레버: 100만 샤프 0.90 < 벤치 1.17, 300만+ 1.46.

넥스트레이드(NXT) 조사:
- 2025.3 출범, **08:00~20:00**(프리/메인/애프터마켓), 대형주 ~800종, 거래대금 점유 ~31%. KIS 거래소지정(KRX/NXT)·SOR 지원.
- **연장시간 자체는 단타 수익을 만들지 않음.** 진짜 쓸모는 ①프리장 아침 선집행 ②애프터장 방어매도(현재 불가) = 리스크관리·체결타이밍. ⚠️ '15% 점유율 룰' 등 규제 불확실성 존재.

결론: 단타를 실돈으로 강행하면 데이터상 손해. **그러나 사용자의 "직접 보고 싶다"를 존중하고 데이터로 settle하기 위해, 액티브 전략을 paper로 안전하게 병행·비교한다.** (사용자 선택: "둘 다 — 안전하게 병행 실험", "세 개 모두 단계적으로")

## 2. 전체 프로그램 구조 (단계적)

```
[Active Cowork 코파일럿]  개장전 풀분석 + 장중 매시간(~6회) 방어 체크 → decision.json 갱신
        │  실돈=방어전용(노출↓·veto만) / paper=full dynamic
        ▼  집행은 결정론적 30분 cron guard가 담당(Cowork 잠들어도 동작 = 안전바닥)
[실돈 · 무인]  검증된 느린 추세추종  ───────────────►  (전략 불변, 방어만 더 기민하게)
                                                       │ 같은 시세·레짐·AI 입력 공유
[모의 · 병행]  ┌─ 슬리브: active-daily-1m  (100만)  ┐
              ├─ 슬리브: active-daily-5m  (500만)  ┘ ◄── Phase 1A (+ 공통 기반)
              ├─ 슬리브: conviction        (Phase 2: AI 확신 데이트레이드)
              └─ 슬리브: intraday          (Phase 3: NXT 8~20시 인트라데이봇)
                          │
              [compare 리포트/대시보드]  실돈 vs 각 슬리브 vs KODEX200
```

- **Phase 1A(본 스펙)**: 공통 기반(전략 플러그인 + 이름있는 슬리브 + paper-run + compare) + 데일리 액티브 스윙 전략 + 전용 액티브 유니버스 + 100만·500만 두 슬리브.
- **Phase 1B(본 스펙)**: Active Cowork **방어 코파일럿** — 장중 매시간 체크포인트 + 인트라데이 collect + `decision.json` 스키마 확장 + guard 비대칭 권한(§3-5). 실돈에 **즉시 가치**(하락장 대응↑·저회전 유지)이자 paper 슬리브의 dynamic 구동도 겸함.
- **Phase 2(향후 별도 스펙)**: AI가 매일 1~3개 확신종목을 근거·목표가·손절과 함께 제시 → 당일/단기 관리.
- **Phase 3(향후 별도 스펙)**: 몇 분마다 도는 기계적 인트라데이 엔진 + NXT 연장시간 라우팅. AI는 아침에 관심종목·바이어스만.

각 Phase는 자체 spec → plan → 구현 사이클을 가진다. Phase 1A·1B는 본 스펙에서 함께 다루되 구현 플랜에서 순차화한다.

## 3. 아키텍처 (전략 플러그인 + 이름있는 슬리브)

### 3-1. Strategy 인터페이스
기존 `run_once`에 박힌 매매로직을 전략 모듈로 분리. 느린 추세추종 = 한 구현, 액티브 = 형제 구현.

```python
# src/strategy/base.py
@dataclass
class StrategyContext:
    panel: dict            # 종목별 일봉 패널
    index_close: pd.Series # 레짐 프록시
    prices: dict           # 현재가
    holdings_qty: dict
    equity: float
    cfg: dict
    decision: dict | None  # AI decision.json (신선분)
    today: str

class Strategy(Protocol):
    name: str
    def universe(self, cfg) -> list[str]: ...
    def propose_targets(self, ctx: StrategyContext) -> dict[str, int]:
        """목표 보유 주수 dict 반환. 슬리브 스코프 내 자기 상태(rebalance.json 등) 사용 가능."""
```

- `TrendSwingStrategy` — 현 `run_once`의 baseline+게이팅+derisk+sizing+sector_cap 로직을 그대로 이전. **동작 불변(회귀 테스트로 보장).**
- `ActiveSwingStrategy` — Phase 1 신규(§4).

### 3-2. 공통 파이프라인 (모든 전략 공유 — 하드룰 보존)
`propose_targets` 이후는 **전 전략 동일**:
```
target_shares = strategy.propose_targets(ctx)
force_sell    = check_exits(holdings, prices, cfg, peaks)   # 손절·트레일링(전략별 파라미터)
+ risk.evaluate(equity) → 서킷/force_liquidate/block_buys
orders = plan_orders(holdings, target_shares, prices, equity, band, force_sell)
trades = _guarded_execute(...)   # HALT·장시간·시세sanity·주문상한
snapshot + journal
```
→ 손절·서킷·가드레일·시세sanity는 **paper 슬리브에도 그대로 적용**.

### 3-3. 이름있는 슬리브
- `state.set_scope("paper/active-daily-1m")` — `state.py`의 `_path`가 이미 `STATE_DIR/_SCOPE` nested + `mkdir(parents=True)` 지원. **변경 최소.** 공유입력(`decision.json`·`market_snapshot.json`·`HALT`)은 루트 유지.
- 저널: `Journal(journal_dir="journal/paper/active-daily-1m")`.
- 슬리브 정의는 `config.yaml`:
```yaml
paper_sleeves:
  - name: active-daily-1m
    strategy: active_swing
    capital: 1_000_000
    universe: active        # active 유니버스 키 참조
  - name: active-daily-5m
    strategy: active_swing
    capital: 5_000_000
    universe: active
```

### 3-4. 새 명령
- `main.py paper-run [--sleeve NAME | --all]` — 설정된 paper 슬리브를 순회: scope 설정 → `PaperBroker(capital)` → `strategy.propose_targets` → 공통 파이프라인. **실주문 절대 없음(플래그 불필요).** cron 등록(데일리).
- `main.py compare` — 실돈(루트)·각 paper 슬리브·KODEX200을 한 표로: 누적수익·CAGR·MDD·샤프·회전율·승률·최근체결. 대시보드에 동일 데이터 탭 추가.
- `main.py daily-report` — 결정론적으로 **그날 사실을 컴파일**(시장·실돈/슬리브 손익·체결·AI 판단 타임라인·스킵사유) → `journal/reports/YYYY-MM-DD.md` 저장 + Discord. Cowork 없어도 항상 생성(리포트 안전바닥). Cowork 마감 작업이 이를 읽어 서술형으로 확장(§6).

### 3-5. Active Cowork 오케스트레이션 (상시 방어 코파일럿)
Cowork를 "아침 1회 조언자" → "장중 상시 리스크 코파일럿"으로 승격. 핵심: **판단 빈도↑는 방어용**(매매 빈도↑ 아님).

- **체크포인트**: 개장 전 풀분석(기존 `scripts/cowork_morning.md`) + **장중 매시간 ~6회** 경량 방어 체크(신규 `scripts/cowork_intraday.md`). 각 실행이 `decision.json`을 갱신. (Claude Desktop 스케줄 작업으로 등록 — 코드가 아니라 운영 설정. 프롬프트는 본 작업에서 제공.)
- **데이터**: `collect`를 인트라데이용으로 확장(`main.py collect --intraday` 또는 guard가 자동수집) — KOSPI 등락·보유 손익·미국 선물/전일·VI·뉴스훅 등 신선 스냅샷(`market_snapshot.json`). 매 체크포인트가 최신 상태를 봄.
- **집행 = 결정론적 30분 cron guard(안전바닥)**: Cowork가 잠들어도 손절·서킷·**AI 노출↓ 디리스크**를 신뢰성 있게 집행(이미 구현됨). → **AI는 판단, cron은 집행** — 기존 원칙(AI 직접주문 안 함·결정론 안전망) 그대로.
- **비대칭 권한(스코프별)**:
  - **실돈(루트)**: 장중 decision 갱신은 **리스크 축소 방향만**(노출↓·veto·손절 타이트닝). 노출↑·신규매수는 **무시**(아침/리밸런스 게이트). → 평온한 날엔 무동작(저회전 유지), 위험 신호 시에만 선제 방어 = 하락장 대응↑·마찰 최소.
  - **paper 액티브 슬리브**: full dynamic(공격 포함) — 공격적 AI 가설을 안전하게 검증.
- **스키마 확장**: `decision.json`에 `intent`("defensive"|"full")·`checkpoint`(아침/장중 id)·`ts` 추가. 엔진은 실돈 scope에서 intent와 무관하게 **하향만** 클램프(이중 안전).
- **판단 로깅(매 체크포인트)**: 아침+장중 매시간 실행마다 `decisions.jsonl`에 1줄 append + `ai_notes/`에 시간대별 추가. AI가 **무엇을 봤고(시장상태)·무엇을 결정했고·왜**, 그리고 **엔진이 무엇을 집행/클램프/무시**했는지를 쌍으로 기록 → 향후 개선·히스토리 추적의 학습 코퍼스(§6).

**신뢰성(정직)**: Cowork는 로컬 실행 → **PC 절전/앱 종료 시 중단**. 따라서 ①PC 절전 끄기 + Claude Desktop 상시 실행 권장 ②**결정론적 cron guard가 진짜 안전바닥**(Cowork 없어도 손절·서킷 동작) ③(선택) Cloud Routine으로 분석·알림 백업(로컬 집행 불가, 경보 전용).

## 4. Phase 1 — 데일리 액티브 스윙 (상세)

느린 전략과 **의도적으로 다르게** 설계해 "역동성"을 만든다. 차이 자체가 실험 대상.

| 항목 | 느린(실돈) | 액티브(paper, 신규) |
|---|---|---|
| 결정주기 | 20거래일 | **매일(게이트 OFF)** |
| 적격 | 종가>MA20·MA60 & 120일모멘텀>0 | **종가>MA5 & MA20** |
| 스코어 | 120일 모멘텀 | **20일 단기 모멘텀** (순위 빨리 교체) |
| 트레일링 | −10% | **−5%(타이트)** |
| 추세이탈 매도 | 없음 | **종가 MA5 이탈 시 매도** (느린전략엔 기각됐던 규칙—여기선 핵심) |
| 보유수 | 2~5 | 자본 맞춰 상위 N 정수주, **매일 재배분** |
| 유니버스 | 대형주 20 | **전용 액티브 유니버스(§4-1)** |
| AI | decision.json | **동일 decision.json 재사용**(게이트 없어 매일 더 강하게 반영) |

고정손절(−20%)·일일/MDD 서킷·시세sanity·주문상한은 **공통(불변)**.

**사이징·노출 규칙(모호성 제거)**: 보유수 N과 정수주 비중은 기존 `baseline_target_shares`의 매수가능 필터·자본별 N 자동조정 메커니즘을 **재사용**(액티브 랭킹·노출만 주입). 노출은 **레짐 하드천장 적용**(RISK-OFF 시 축소) — 단, 느린 전략의 floor·20일 게이팅은 **미적용**. AI `decision.json`의 노출 하향·veto는 동일하게 클램프.

### 4-1. 전용 액티브 유니버스
- **선정기준**: ①유동성(일평균 거래대금 상위) ②변동성(적당한 일중 변동폭) ③가격 다양성(100만으로도 여러 종목 매수가능하도록 저~중가 포함) ④KOSPI200·KOSDAQ150 중심 + 우량 테마주 일부. 목표 ~30~50종.
- **구현 시 확정**: `scripts/screen_active_universe.py`로 KIS 시세 기반 스크리닝 → `config.yaml`의 `universes.active`에 코드 고정. (이 스펙에선 코드 하드코딩 금지 — 실데이터로 검증해 핀.)
- 벤치마크는 동일 `069500`(KODEX200).

### 4-2. 두 자본 슬리브
- `active-daily-1m`(100만): 실돈 계좌와 공정 비교 — "지금 내 100만에서 액티브가 느린 걸/벤치를 이기나?"
- `active-daily-5m`(500만): 자본 족쇄 제거 시 전략 본연 성능 + 자본효과 관찰.
- 동일 전략·유니버스·AI입력, 자본만 다름.

### 4-3. NXT (Phase 1 범위)
- Phase 1은 **기존 아침 체결 시점 유지**(paper는 현재가로 가짜체결). NXT 프리/애프터 라우팅은 효용이 큰 Phase 3에서 구현. (스코프 군더더기 방지)

## 5. 검증 & 성공기준 ("검증 없이 실전 금지")

1. **사전 백테스트**: §4 액티브 규칙(MA5·20일모멘텀·트레일링−5%·데일리)을 2020+ 일봉으로 백테스트 → 느린 전략·벤치마크와 비교. 기대치 설정(샤프 낮게 나올 가능성 큼). `scripts/bt_experiments.py` 확장.
2. **paper 무인 운용 ≥ 20~30거래일(~1~1.5개월)**. "2일=노이즈" 함정 회피.
3. **compare 판정**: 누적수익·MDD·샤프·회전율·승률을 실돈·KODEX200 대비. **승격(실돈 전환)은 데이터가 우위를 보일 때만, 그리고 별도 사용자 승인 게이트**를 거친다(자동 승격 없음).
4. **Active Cowork 방어층(1B) 측정**: 장중 체크포인트가 실돈에서 (a) **평온한 날 과매매를 유발하지 않는지**(회전율 불변 확인 — 안 그러면 빈도/임계 재조정) (b) **하락 신호 시 더 빨리 방어했는지**(디리스크 타이밍 vs 순수 기계적 스톱)를 `journal`로 측정. 방어층은 "덜 잃기"가 목적이라 수익보다 **MDD·하락일 손실폭** 개선으로 평가.

## 6. 데이터 / 관측성 (사용자가 "직접 보게" + 학습/개선 코퍼스)

### 6-1. 체결·성과 로그
- 슬리브별 `journal/paper/<name>/`: trades.csv·daily.jsonl(평가액·보유·계획주문·체결·스킵사유).
- `compare` 리포트 + 대시보드 탭: 실돈 vs 슬리브들 vs KODEX200 누적곡선/지표. **"오늘 액티브 AI가 무엇을 왜 했는지"가 매일 보임** = 역동성 욕구 충족(실돈 위험 없이).

### 6-2. AI Agent 판단 로그 (히스토리·학습용)
- `journal/decisions.jsonl` (확장): **매 체크포인트**(아침+장중 매시간)마다 1줄 — `{ts, checkpoint, scope, intent, regime_level, target_exposure, tilts, vetoes, reason, market_state(KOSPI%·보유손익·VI·미선물 등), engine_action(반영/클램프/무시 결과)}`. → AI 판단과 엔진 집행을 **쌍으로** 영구 추적.
- `journal/ai_notes/YYYY-MM-DD.md` (확장): Cowork의 **전체 서술 분석**을 시간대별 append(아침 풀분석 → 장중 방어판단 → 마감 복기). 300자 reason이 못 담는 논리·대안·불확실성을 보존.
- 목적: 향후 알고리즘 개선 시 "AI가 언제·왜 그렇게 판단했고 결과는 어땠나"를 재현·평가 가능하게.

### 6-3. 일일 리포트 (AI Agent 생성)
- **결정론적 바닥** `main.py daily-report`: 그날 사실 컴파일(시장·실돈/슬리브 손익·체결·AI 판단 타임라인·스킵사유) → `journal/reports/YYYY-MM-DD.md` + Discord. **Cowork 없어도 항상 생성.**
- **Cowork 마감 작업** `scripts/cowork_report.md`(예: 15:40): 위 산출물 + 저널을 읽어 **서술형 일일 리포트**(오늘 시장 해석 · 시스템이 한 일 · AI 판단이 맞았나/틀렸나 자가복기 · 내일 관전포인트 · 배운 점)를 작성해 `reports/`에 보강 저장 + Discord 요약. → **"AI Agent가 만든 하루 리포트."**
- 대시보드에 최신 일일 리포트 노출. Cowork가 잠들면 결정론적 리포트만 남음(품질↓이나 누락 없음).

## 7. 불변식 (위반 금지)
1. AI는 직접 주문 안 함 — 전략 모듈이 하드룰 안에서 집행.
2. 느린 실돈 전략의 baseline·게이팅·백테스트 동작 **불변**(회귀 테스트로 보장).
3. 손절·고정손절·일일/MDD 서킷·가드레일·시세sanity는 **모든 슬리브에 적용**.
4. 실주문은 검증된 느린 전략 + `--i-understand-real-orders`에서만. `paper-run`은 구조적으로 실주문 불가.
5. 시크릿/계좌번호 커밋 금지(불변).
6. **실돈 scope의 장중 decision 갱신은 리스크 축소 방향만**(노출↑·신규매수 무시) — 엔진이 강제 클램프. 공격적 동작은 paper 슬리브 전용.

## 8. 비범위(YAGNI) / 향후
- Phase 2(AI 확신 데이트레이드)·Phase 3(인트라데이+NXT 라우팅)은 **본 스펙 범위 밖** — 각자 spec.
- 채권 ETF 리스크오프 파킹: 기각 유지(YAGNI).
- 인트라데이/분봉 데이터 파이프라인: Phase 3에서.
- Cloud Routine 백업(분석·알림)은 **선택** — 로컬 집행 불가라 경보용. 본 스펙은 로컬 Cowork + cron 안전바닥 전제.

## 9. 리스크 & 오픈 이슈
- 액티브 유니버스가 느린 전략과 달라 순수 A/B는 아님 → "전략+종목 패키지" 단위 비교로 해석(사용자 합의됨).
- 100만 액티브도 affordability 족쇄 존재 → 500만 슬리브가 보완.
- paper 체결가정(현재가 즉시체결)은 인트라데이 슬리피지/미체결을 낙관 → Phase 3 인트라데이에서 체결모델 정교화 필요.
- NXT 규제 불확실성 → Phase 3 착수 전 재확인.
- ⚠️ **Cowork 로컬 실행 → PC 절전/앱 종료 시 장중 체크포인트 누락 가능.** 완화: 절전 끄기 + Claude Desktop 상시 실행 + **cron guard가 안전바닥**(방어는 Cowork 없이도 보장). 장중 체크포인트는 "있으면 더 빠른 방어", 없어도 손절·서킷은 동작.
