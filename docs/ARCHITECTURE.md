# ARCHITECTURE — v3

모듈 책임과 데이터 흐름. 상세 설계 근거는 [superpowers/specs/2026-06-03-trading-system-v3-redesign-design.md](superpowers/specs/2026-06-03-trading-system-v3-redesign-design.md).

## 데이터 흐름 (의사결정 파이프라인)

```
KIS 일봉(캐시) ─▶ build_baseline ─┐
   (가격·모멘텀·레짐)              │  baseline: {level, exposure(floor), ranked, scores}
                                   ▼
decision.json ──▶ apply_overlay ──▶ {ranked', weights, exposure}      ← AI 틸트/veto/양방향노출
   (Cowork)        (하드천장 클램프)  │
                                   ▼
                  baseline_target_shares ──▶ 목표 정수주(소수정예)
                                   │
   check_exits(손절/트레일링) ─────┤
   risk.evaluate(일일/MDD 서킷) ───┤
                                   ▼
                  plan_orders ──▶ (side,code,qty) 주문 diff
                                   │
                  _guarded_execute ──▶ 가드레일(HALT·장시간·시세sanity·상한) ─▶ broker(paper|live)
                                   ▼
                  state/positions.json · journal · 알림
```

**핵심**: `build_baseline`·`baseline_target_shares`·`check_exits`·`plan_orders` 는 **순수 함수**로, 백테스트(`backtest/engine.py`)와 실매매(`engine/trader.py`)가 **그대로 공유** → "검증한 것 = 도는 것". AI 오버레이(`apply_overlay`)는 라이브에서만(백테스트 미적용).

## 실행 2층 (하이브리드)

```
층1 결정론적 (OS 스케줄러, Desktop 불필요) — 안전·필수
   08:30 live   : 아침 풀패스(run_once) 매수·리밸런스·손절
   09:00~15:30 guard ×N(30분) : run_guard 손절·트레일링·서킷(매도전용)
층2 지능 (Claude Cowork, best-effort) — 수익·향상
   08:30 collect → AI 분석 → decision.json (없거나 12h↑면 룰 폴백)
```

## 모듈 책임

| 레이어 | 모듈 | 책임 | 외부 의존 |
|--------|------|------|-----------|
| API | `kis/client.py` | KIS REST(토큰캐시·백오프·주문안전장치·지정가/시장가) | KIS |
| 데이터 | `data/history.py`·`indicators.py` | 일봉 수집·캐시 / 지표(MA·모멘텀·ATR) | KIS |
| 신호 | `regime/regime.py` | 레짐 0~3(히스테리시스) + floor/ceiling 노출 | — |
| 신호 | `strategy/trend_swing.py` | 적격·스코어·`rank_candidates` | — |
| 배분 | `portfolio/sizing.py` | 소수정예 정수주(N 자동·매수가능·AI가중) | — |
| 결정 | `engine/baseline.py` | `build_baseline`·`plan_orders` (순수) | — |
| 결정 | `engine/overlay.py` | `apply_overlay` (AI 병합, 하드천장) | — |
| 결정 | `engine/planner.py` | baseline+overlay → 오늘 계획 | KIS(데이터) |
| 실행 | `engine/trader.py` | `run_once`·`run_guard`·`_guarded_execute` | KIS |
| 안전 | `engine/guards.py` | 킬스위치·장시간·시세sanity·주문상한 (순수) | — |
| 안전 | `risk/manager.py` | 일일/MDD 서킷 + `check_exits` 손절/트레일링 | — |
| 주문 | `broker/{base,paper,live}.py` | 가짜체결↔실주문 동일 인터페이스(order_type) | KIS(live) |
| AI | `agent/schema.py`·`engine/collect.py` | decision.json v2 검증 / AI용 스냅샷 | KIS |
| 검증 | `backtest/{engine,metrics}.py` | 동일 baseline 재사용 백테스트 | — |
| 리뷰 | `engine/review.py` | 저널 FIFO 실현손익·AI효과 | — |
| 표시 | `dashboard/app.py` | 상태파일 기반 LAN 대시보드(라이브 API 0) | — |
| 공용 | `utils/{state,logger}.py`·`notify/discord.py` | 상태 I/O·로그/저널·알림 | — |

## 상태/데이터 파일 (모두 gitignore)
- `state/positions.json`(마지막 점검) · `decision.json`(AI) · `risk.json`(서킷) · `peaks.json`(트레일링 고점) · `order_guard.json`(일일 주문수) · `paper_account.json` · `market_snapshot.json` · `HALT`(킬스위치)
- `data/history/*.csv`(일봉 캐시) · `data/cache/`(토큰) · `journal/{trades.csv,daily.jsonl}` · `logs/`

## 안전 계층 (모두 룰이 강제, AI/전략 불가침)
1. 레짐 노출 천장(ceiling) — AI 못 넘음
2. 종목당 비중 상한(per_name_cap)
3. 손절 −20% / 트레일링 −18% (보호성 매도는 시장가)
4. 일일손실 −3% 매수중단 / MDD −12% 청산
5. 가드레일: HALT 킬스위치 · 장시간/평일 · 시세 sanity(±31%) · 일일주문 ≤20·단건 ≤50%
