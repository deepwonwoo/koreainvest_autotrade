# 설계 스펙 — 관측·로깅 + AI 입력 강화(수급) + 섹터 쏠림 가드

> 작성: 2026-06-04 · 상태: 합의됨 · 대상: v3 자동매매 시스템(1주 100만원 운용 대비)
> 선행: [2026-06-03-trading-system-v3-redesign-design.md](2026-06-03-trading-system-v3-redesign-design.md), [../../ARCHITECTURE.md](../../ARCHITECTURE.md)

## 0. 목표
1주 100만원 운용(며칠 PAPER → LIVE)을 앞두고, **(A)개선용 데이터를 잘 쌓고 AI 효과를 측정**하며, **(B)AI에게 수급이라는 강력한 입력을 주고**, **(C)섹터 쏠림을 하드룰로 막는다.** AI 권한·하드룰 구조는 불변. "더 잘 보고, 안전하게, 모두 기록."

## 1. 설계 원칙 (불변)
- AI는 직접 주문하지 않는다. baseline=백테스트 검증, AI 오버레이=라이브 측정.
- 이번 변경은 **baseline 로직을 바꾸지 않는다** → 백테스트 수치 불변(검증으로 확인).
- 새 외부호출(수급)은 **best-effort**(실패 시 생략, 매매 계속).

## 2. (A) 관측·로깅

### 2-1. baseline vs AI-적용 동시 기록
- `planner.plan_today` 가 **AI 미적용 baseline**(ranked, exposure=floor)과 **AI 적용 final**(ranked, weights, exposure)을 **둘 다** 반환.
- `trader` 가 두 목표주(`baseline_target_shares` 각각)를 일별 스냅샷에 기록 → AI가 바꾼 종목·비중·노출을 사후 비교.

### 2-2. 체결가/슬리피지 (별도 API 없이)
- 거래 기록에 **의도가(주문가)** 보존(기존 trades.csv `price`).
- 일별 스냅샷 `holdings[code]` 에 **`avg_price`(계좌 실평단)·`pnl_rate`** 추가 → 슬리피지 = 실평단 − 의도가(사후 계산).

### 2-3. 아카이브 신설 (JSONL)
- `journal/decisions.jsonl` : 적용된 `decision.json` 원본을 매 점검마다 1줄 append(ts 포함).
- `journal/snapshots.jsonl` : `market_snapshot`(레짐·수급·미국·VIX 등 AI 입력) 매일 1줄 append.

### 2-4. `review` 업그레이드
- 기존(FIFO 실현손익·승률·레짐분포·AI개입일)에 추가: **AI가 바꾼 내용 요약**(평균 노출 baseline vs final, veto/tilt 빈도), **슬리피지 통계**(LIVE), 자산곡선 요약.

### 2-5. 저장 방식
- JSONL 유지(의존성 0). 파일: `daily.jsonl`(보강)·`trades.csv`(유지)·`decisions.jsonl`(신규)·`snapshots.jsonl`(신규).

## 3. (B) AI 입력 강화 — 외국인·기관 수급

### 3-1. `data/flows.py` (신규)
- `get_flows(client, code, days=5) -> dict`: 종목별 외국인·기관 최근 N일 순매수(추세/합). KIS 투자자 매매동향 엔드포인트(`inquire_investor` 계열; **정확한 TR_ID·필드는 구현 시 KIS 포털/GitHub 대조**). 실패 시 `{}` 반환(생략).
- `kis/endpoints.py`·`kis/client.py` 에 해당 조회 메서드 추가(읽기 전용).

### 3-2. `collect` 스냅샷 enrich
- `engine/collect.py` 의 `stocks[code]` 에 `flows`(예: `{foreign_5d_net, inst_5d_net, foreign_trend}`) 추가. 호출량 고려해 **유니버스 전체에 throttle**, 실패 종목은 생략.

### 3-3. Cowork 프롬프트 v3 (`scripts/cowork_morning.md`)
- 수급 활용 지침(외인/기관 순매수 강한 종목 tilt↑, 매도세 종목 tilt↓/veto) + 섹터 쏠림 경고 + 집중/회피 가이드 보강.

## 4. (C) 섹터 쏠림 가드 (하드룰)

### 4-1. config 섹터맵 + 상한
```yaml
sectors:
  "005930": semi   # 삼성전자
  "000660": semi   # SK하이닉스
  "009150": semi   # 삼성전기
  "011070": semi   # LG이노텍
  "034220": semi   # LG디스플레이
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
risk:
  max_sector_exposure: 0.6   # 한 섹터 노출 상한(평가액 대비)
```

### 4-2. `apply_sector_cap` (순수함수, `portfolio/sizing.py`)
- `apply_sector_cap(target_shares, prices, equity, sectors, max_pct) -> dict`
- 섹터별 노출(Σ price·qty / equity) 합산 → 상한 초과 섹터는 **그 섹터에서 평가금액이 가장 작은(한계) 종목부터 통째로 제거**, 섹터 ≤ 상한 될 때까지 반복. 제거분은 현금 보유.
- 종목당상한(per_name_cap 0.35) < 섹터상한(0.6)이라 **단일 종목은 절대 섹터상한을 못 넘음** → 한계 종목 제거만으로 항상 해소(부분 수량조정 불필요).
- `trader` 에서 baseline_target_shares(AI 적용) 직후·`plan_orders` 전에 적용.

## 5. 테스트
- TDD 순수함수: `apply_sector_cap`(쏠림 트림), `flows` 파서(샘플 응답→정규화), `review` 집계(AI개입·슬리피지).
- 런타임 스모크: `collect`(수급 포함)·`dryrun`(baseline+final 로깅·avg_price 기록)·`review`(새 리포트).
- **백테스트 불변 확인**: `python main.py backtest 20200101` 수치 동일(이 변경은 baseline 미적용).

## 6. 운용 절차 (㉠)
1. 새 코드로 **며칠 PAPER**: 매일 `dryrun`(+`guard`) → `journal/` 파일·`review`로 로깅·이상매매 점검.
2. **Cowork v3 프롬프트** 등록 → decision.json 수급 기반화.
3. 무사고 확인 후 **LIVE 100만원**(스케줄러에 `--i-understand-real-orders`).
4. 1주 뒤 데이터로 다음 개선(예: 수급 baseline 편입) 결정. 이상 시 `touch state/HALT`.

## 7. 비목표 (YAGNI)
- 수급의 baseline 스코어 편입(과거 수급 수집 검증 후 별도) · SQLite · KIS 체결내역 API · shadow-equity 정밀 시뮬 · 권한 확장(틸트 범위↑) — 모두 이번 범위 밖.

## 8. 미해결/검증 필요
- KIS 투자자 매매동향 **정확한 TR_ID·필드·유량** (구현 시 대조, 실패해도 매매는 진행).
- `max_sector_exposure`·`flows lookback`·섹터 분류는 운용 데이터로 추후 조정.
