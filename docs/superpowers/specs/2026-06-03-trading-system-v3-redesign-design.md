# 설계 스펙 — 자동매매 시스템 v3 재설계

> 작성: 2026-06-03 · 상태: 합의됨(사용자 최종 검토 대기) · 대상: KIS 국내주식 자동매매
> 선행 문서: [plan.md](../../plan.md), [research.md](../../research.md), [backtest_report.md](../../backtest_report.md)

## 0. 목표와 한 줄 요약

**대형주 20종 추세추종(+레짐) 기계적 baseline 위에, Claude AI가 정성판단(수급·뉴스·의견)으로 틸트/veto/노출을 덧씌우고, 하드룰이 모든 것을 클램프해 안정적으로 수익을 추구하는 저회전 시스템.**

최우선 가치: **손실 회피 · 운영 단순 · 안정적 수익**. 현실적 기대치: "크게 잃지 않으면서 예금+α로 꾸준히". 초기 소액(≈100만원)은 **수익이 아니라 코드 작동성 검증**이 목적이며, 자본은 검증 후 200→500→1000만원으로 단계 증액.

## 1. 현행(v2) 대비 핵심 변경점

| # | 변경 | 이유 |
|---|---|---|
| 1 | 주력 전략을 `etf_trend`(KODEX200 이진) → **`stock_momentum`(대형주 20종 추세+레짐)** | 너무 보수적·저거래. 백테스트상 종목+레짐이 수익↑(MDD는 레짐이 방어) |
| 2 | KODEX200을 거래 유니버스에서 제외, **벤치마크로만** | ETF 불필요(사용자 결정) |
| 3 | AI 권한: "노출 하향만" → **레벨2 틸트(양방향)**: 종목 비중 틸트 + veto + 노출 floor~ceiling 양방향 | AI를 주기적·다이나믹하게 적극 활용 |
| 4 | 실행: 수동/단일 → **하이브리드 2층**(OS 스케줄러 필수 + Cowork 지능) | Cowork "잠자면 건너뜀" 한계 보완, 손절 신뢰성 확보 |
| 5 | 미구현 **손절·트레일링·유동성 필터를 실제 구현** + 장중 가드 | config엔 있으나 코드 미사용이던 안전장치 활성화 |
| 6 | 백테스트=실매매 **리밸런스 정렬**, 시작 **2020-01-01** | 현재 불일치(실매매가 더 자주 거래) 수정 |
| 7 | 레거시 v1·미사용 코드 제거, 문서 최신화 | 유지보수성 |

## 2. 아키텍처

### 2-1. 실행 2층 (하이브리드)
```
층1 결정론적 — OS 스케줄러(Windows 작업 스케줄러 → wsl bash). Desktop 불필요. 안전·필수.
  평일 08:30  full   : 평가→리스크→오늘목표(baseline+decision.json)→매수/리밸런스→기록
  평일 09:00~15:30  guard ×N(~30분) : 보유종목 손절/트레일링/서킷/레짐급락만 검사 → 매도만
  평일 15:00  close  : 마감 정리·디리스크·저널
층2 지능 — Claude Cowork 스케줄 작업. best-effort.
  평일 08:30  : collect(스냅샷) → AI 분석(수급·의견·추정·VI·뉴스·美/VIX/환율) → decision.json v2 갱신
  (선택) 15:00 / 12:30 : 리스크 재평가(노출↓·veto)
  → decision.json 12h 만료 시 자동 룰 폴백(구현됨)
```
**원칙**: 층1만으로도 룰+손절은 항상 동작(AI 없어도 안전). 층2는 수익을 더하는 향상.

### 2-2. 의사결정 파이프라인
```
KIS 가격·모멘텀(+수급) → [기계적 baseline]  ─ 종목·비중·노출(floor)   ← 백테스트 검증 대상
   + AI overlay(decision.json v2: tilts/vetoes/target_exposure)        ← 정성판단(백테스트 불가)
   → [하드룰 클램프]  노출 ceiling · 종목당상한 · 손절 · 유동성 · 매수가능 · 정수주
   → broker(paper|live) 집행
   → journal: baseline목표 / AI적용후목표 / 실현손익  (AI 효과 측정)
```

### 2-3. 모듈 맵 (src/)
| 구분 | 모듈 | 책임 |
|---|---|---|
| 🆕 | `data/flows.py` | 외국인·기관 수급 수집/캐시 (`foreign_institution_total`, `inquire_investor`) |
| 🆕 | `portfolio/sizing.py` | 소수정예: 매수가능 필터 + 정수주 비중 + N 자동조정 |
| 🆕 | `engine/guard.py` | 장중 가드(손절·트레일링·서킷·레짐급락 → 매도만) |
| ✏️ | `strategy/trend_swing.py` | 적격·스코어(모멘텀[+수급])·상위N 선택 |
| ✏️ | `regime/regime.py` | floor + hard ceiling 분리, 히스테리시스 |
| ✏️ | `risk/manager.py` | 손절·트레일링 실제 구현 + 서킷 + 가드 판정 |
| ✏️ | `agent/schema.py` | `decision.json v2` 검증·클램프 |
| ✏️ | `engine/planner.py` | baseline 산출 + AI overlay 병합(틸트/veto/노출 양방향) |
| ✏️ | `engine/trader.py` | `full` 패스(매수·리밸런스), 가드레일 |
| ✏️ | `engine/collect.py` | 스냅샷 enrich(종목별 모멘텀·수급·의견·추정·VI + 시장) |
| ✏️ | `backtest/engine.py` | 2020+, 손절 반영, 리밸런스 정렬, baseline 측정 |
| ✏️ | `utils/logger.py` (Journal) | baseline vs AI vs 실현 기록 |
| 🗑️ | 루트 `api/ strategy/ risk/ utils/ notification/`, `legacy_main_v1.py`, `etf_trend`, 미사용 config | 제거/아카이브 |

## 3. 전략 엔진 (기계적 baseline) — 상세

### 3-1. 유니버스
- 거래: config의 대형주 20종(`069500` 제외). KIS 현재가로 유효성 자동검증.
- 벤치마크: `069500`(백테스트 비교용).

### 3-2. 신호 (일봉, 장전 평가)
- 적격: `종가 > MA20` AND `종가 > MA60` AND `120일 모멘텀 > 0`.
- 스코어: 120일 모멘텀 (v1). **수급 가산**: 외국인+기관 N일 순매수 추세를 정규화해 가중합(`score = 0.7·mom_z + 0.3·flow_z`) — *단, flows 6년 일별 수집 검증 후 baseline 편입. 그 전엔 모멘텀-only baseline + flows는 AI 오버레이.*
- 상위 N종 선택(아래 사이징의 N).

### 3-3. 소수정예 사이징 (`portfolio/sizing.py`)
- 투자가능액 = `exposure × equity`(현금 기준).
- 목표 종목수 `N = clamp( floor(투자가능액 / min_position_value), 1, max_positions )`. (`min_position_value=₩250,000`, `max_positions=5`)
- 종목당 예산 = 투자가능액 / N. 각 종목 매수수량 = `floor(종목당예산 / 현재가)`, 종목당상한(`per_name_cap=0.35`)·정수주 제약.
- **매수가능 필터**: 종목당예산으로 1주도 못 사는 종목은 그날 후보에서 제외(다음 순위가 승계).
- 효과: 자본↑ → N↑ → 분산 강화. 동일 코드가 100만~1000만원 전 구간 작동.

### 3-4. 청산 (실제 구현)
- 고정손절: 진입평균가 대비 `-7%`.
- 트레일링: 보유 중 고점 대비 `-10%`.
- 추세이탈: `종가 < MA20` 또는 `120일 모멘텀 < 0`.
- 레짐: RISK-OFF(0) 전환 → 위험자산 전량 청산(현금).
- 모든 수치 `config.yaml`, **백테스트로 튜닝**(휩쏘 방지 위해 넓게 시작).

### 3-5. 리밸런스 (저회전, 백테스트=실매매 동일)
- 신규매수·증대는 **아침 `full` 1회만**. 매도/손절은 가드가 상시.
- `rebalance_days=10` 거래일 주기 + `no_trade_band=0.05`(작은 비중변화 무시). 단, 레짐 RISK-OFF·손절은 즉시.
- 실매매(`trader.py`)와 백테스트(`backtest/engine.py`)가 **같은 리밸런스 게이팅** 사용(현 불일치 수정).

## 4. 레짐 (floor + 하드천장)

| 레벨 | 의미 | floor(baseline) | ceiling(하드·불가침) |
|---|---|---|---|
| 0 | RISK-OFF | 0.00 | 0.00 |
| 1 | NEUTRAL | 0.35 | 0.55 |
| 2 | RISK-ON | 0.55 | 0.85 |
| 3 | STRONG | 0.85 | 1.00 |

- 레짐 판정: 지수/KODEX200 200·60일선 추세 + 히스테리시스(상승은 `confirm_days` 확인, 하락은 즉시 보수화). (다지표 가중 레짐은 향후 확장; 현재는 AI 오버레이가 VIX·환율·뉴스 등 정성 보강)
- baseline 노출 = 해당 레벨 floor. AI는 `[0, ceiling]`에서 조정. 엔진은 최종 노출을 ceiling으로 하드 클램프.

## 5. AI 오버레이 — `decision.json v2`

### 5-1. 스키마
```json
{
  "ts": "ISO8601(+09:00)",
  "regime_level": 0-3,
  "target_exposure": 0.0-1.0,        // 엔진이 [0, 레짐 ceiling]로 클램프
  "tilts": { "005930": 1.2, "000270": 0.6 },  // baseline 비중 곱(0.5~1.5), 후 재정규화
  "vetoes": ["035720"],              // 강제 비중 0
  "reason": "...", "news_summary": "...", "source": "cowork"
}
```
- 검증/클램프(`agent/schema.py`): `target_exposure∈[0,1]`, `tilts` 값 `[0.5,1.5]`, veto는 후보 내 코드만, 만료 12h.
- 병합(`planner.py`): baseline 비중 → veto 0 → tilts 곱 → 재정규화(합=target_exposure) → 하드룰(노출 ceiling·종목당상한·매수가능·정수주) 클램프. **후보 집합 밖 종목은 생성 불가**(백테스트 검증성 보존).

### 5-2. AI가 읽는 입력 (collect 스냅샷 enrich)
- 종목별: 모멘텀, 외국인·기관 순매수 추세(`inquire_investor`), 투자의견(`invest_opinion`), 추정실적(`estimate_perform`), VI발동(`inquire_vi_status`), 이격도(`disparity`).
- 시장: KOSPI 추세, 美 S&P500/나스닥/선물·VIX·원달러(yfinance), 업종별(`inquire_index_category_price`).
- 뉴스: **Cowork(Claude Desktop)이 웹에서 직접 헤드라인 조회**(별도 뉴스 API 키 불필요). 향후 네이버 뉴스 API 등 Phase로 추가 가능.

### 5-3. Cowork 운영
- `scripts/cowork_morning.md` 재작성: collect → 분석 → `decision.json v2` 작성 → 요약 보고. (실주문은 하지 않음 — 층1 OS 스케줄러가 집행)
- (선택) `scripts/cowork_riskcheck.md`: 장중 리스크 재평가(노출↓/veto only).
- cadence: 08:30 + 15:00로 시작, 익숙해지면 12:30 추가.

### 5-4. AI 효과 측정
- 저널에 `baseline_targets`, `final_targets`(AI 적용 후), 일별 실현손익 기록. `main.py review`로 "AI 틸트/노출조정이 baseline 대비 수익에 기여했는가" 리포트.

## 6. 실행·안전

### 6-1. main.py 모드
| 모드 | 실주문 | 설명 |
|---|---|---|
| `status` / `plan` | ❌ | 조회·계획만 |
| `collect` | ❌ | AI 입력 스냅샷 |
| `decide` | ❌ | AI가 decision.json 작성(레벨2 필드) |
| `full` | dryrun ❌ / `--i-understand-real-orders` ✅ | 아침 매수·리밸런스 1회 |
| `guard` | 위와 동일 게이트 | 장중 매도전용(손절·트레일링·서킷) |
| `close` | 위와 동일 게이트 | 마감 정리 |
| `backtest` | ❌ | 2020+ 검증·리포트 |
| `review` | ❌ | 저널 누적 → AI 효과·성과 리뷰 리포트 |

### 6-2. 무인 실주문 가드레일 (하드)
1. **킬스위치**: `state/HALT` 존재 시 모든 주문 차단(사용자가 즉시 정지 가능).
2. **시세 sanity**: 현재가가 전일 종가 대비 ±15% 밖이거나 데이터가 오래되면(체결시각/거래정지) 그 종목 주문 보류 + 경고.
3. **주문 상한**: 일일 최대 주문 횟수, 단건 최대 금액(예: 평가액의 50%) 초과 차단.
4. **휴장일/시간**: `chk_holiday` + 장시간(09:00~15:20) 외 주문 금지.
5. 기존 하드룰(노출 ceiling·종목당상한·일일손실 −3%·MDD −12% 서킷) 유지.

### 6-3. 알림
- 우선순위 낮음(사용자 결정) → 콘솔/로그/저널 유지. 기존 Discord 웹훅은 선택적으로 둠. 카톡/메일은 후속 Phase.

## 7. 백테스트 & 검증

- 기간 **2020-01-01 ~ 현재**, initial_capital는 소액(≈1~5M)과 10M 둘 다 실행해 **소수정예 사이징의 자본 의존성** 확인.
- 비교군: ① 종목 모멘텀+레짐(baseline) ② 무레짐 ③ KODEX200 벤치마크. 지표: CAGR·**MDD**·Sharpe·Sortino·회전율·승률. 손절 반영.
- **AI 오버레이는 백테스트 불가** → 종이거래(paper)에서 실시간 측정(baseline vs AI).
- 게이트: 백테스트(레짐이 무레짐 대비 MDD 개선, 비용반영 양의 기대값) → paper 2~4주 → 실거래 100→200→500→1000만원(각 단계 무사고 확인).

## 8. 정리(cleanup) & 문서

- 제거/아카이브: 루트 `api/ strategy/ risk/ utils/ notification/`, `legacy_main_v1.py`, `etf_trend` 경로, 미사용 config 키.
- 문서 최신화: `README.md`, `CLAUDE.md`, `docs/USER_GUIDE.md`, `docs/plan.md`(또는 본 스펙으로 대체 표기), 신규 `docs/ARCHITECTURE.md`(모듈 책임·데이터 흐름).

## 9. 구현 단계 (제안)

1. **정리·기반**: 레거시 제거, config 정비, 모드 골격(`full/guard/close`).
2. **전략 엔진**: `portfolio/sizing.py`(소수정예) + 손절/트레일링 구현 + 리밸런스 정렬.
3. **백테스트**: 2020+ 손절 반영, baseline 리포트.
4. **레짐 floor/ceiling** + `agent/schema.py` v2 + planner 병합.
5. **AI 입력**: `data/flows.py` + collect enrich + Cowork 프롬프트.
6. **실행·안전**: `engine/guard.py` + 가드레일 + OS 스케줄러 가이드.
7. **저널·리뷰**: AI 효과 측정 + `main.py review`.
8. **문서**: ARCHITECTURE + 가이드 최신화.

## 10. 비목표 (YAGNI)

다지표 가중 레짐(향후), KIS 웹소켓 실시간 손절, broker-side 스탑주문, 별도 뉴스 API, 변동성 역가중 사이징, 카톡/메일 알림 — 모두 v1 이후 옵션.

## 11. 미해결/검증 필요

- 외국인·기관 **일별 수급의 과거 history 수집 가능 범위**(백테스트 baseline 편입 여부 결정).
- KIS **조건부/스탑 주문** 지원 여부(향후 broker-side 손절).
- 소수정예 `min_position_value`·손절폭은 **백테스트로 최종 확정**.
