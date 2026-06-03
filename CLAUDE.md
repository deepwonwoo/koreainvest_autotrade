# CLAUDE.md

한국투자증권(KIS) Open API 기반 **국내주식 자동매매 시스템**. 이 파일은 Claude Code 세션이 프로젝트 맥락을 빠르게 잡기 위한 가이드다.

## 프로젝트 현황 (v3 구현됨)
- **v1(레거시)**: 변동성 돌파 데이트레이딩. 마찰비용·레짐부재로 폐기. 코드는 v3에서 제거됨(git 히스토리에만 존재).
- **v2**: 레짐 기반 저회전 **ETF(KODEX200) 추세타이밍**. 너무 보수적·저거래 → v3로 대체.
- **v3(현행)**: **대형주 20종 추세추종 + 레짐 + AI 오버레이.** baseline(기계적·백테스트검증) 위에 AI(Claude Cowork)가 노출·틸트·veto를 덧씌움. 하이브리드 무인 실행 + 하드 가드레일.
- **작업 브랜치**: `feat/trading-v3-redesign` (아직 main 미병합). 설계 스펙: [docs/superpowers/specs/2026-06-03-trading-system-v3-redesign-design.md](docs/superpowers/specs/2026-06-03-trading-system-v3-redesign-design.md), 구현 플랜: `docs/superpowers/plans/`.
- **반드시 먼저 읽을 문서**: 위 스펙 + [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) + [docs/USER_GUIDE.md](docs/USER_GUIDE.md) + [docs/backtest_report.md](docs/backtest_report.md).

## v3 아키텍처 (src/)
- `kis/client.py` KIS REST(토큰 파일캐시·백오프·**enable_orders 주문 안전장치**, 지정가/시장가) | `kis/endpoints.py` TR_ID
- `data/history.py` 일봉 수집·캐시 | `data/indicators.py` 지표(MA·모멘텀·ATR)
- `regime/regime.py` 룰 레짐(0~3, 히스테리시스) + **floor/ceiling 노출**(floor=baseline, ceiling=AI 하드천장)
- `strategy/trend_swing.py` 적격·스코어·`rank_candidates`(점수순)
- `portfolio/sizing.py` **소수정예 정수주 사이징**(자본별 N 자동, 매수가능 필터, AI 가중치) + `baseline_target_shares`
- `engine/baseline.py` `build_baseline`(레짐·노출·랭킹·스코어) + `plan_orders`(보유→목표 주문diff) — **순수, 백테스트=실매매 공용**
- `engine/overlay.py` `apply_overlay`(decision → 틸트/veto/양방향노출, 하드천장 클램프)
- `engine/planner.py` baseline + overlay 병합 → 오늘 계획 | `engine/trader.py` `run_once`(아침 풀패스)·`run_guard`(장중 매도전용)·`_guarded_execute`(가드레일+체결)
- `engine/guards.py` **하드 가드레일**: 킬스위치(`state/HALT`)·장시간·시세sanity·주문상한 | `engine/collect.py` AI용 스냅샷
- `engine/review.py` 저널 FIFO 실현손익·AI효과 리뷰
- `agent/schema.py` `decision.json v2`(target_exposure·tilts·vetoes) 검증/클램프
- `risk/manager.py` 일일/MDD 서킷 + `check_exits`(손절·트레일링) | `broker/{base,paper,live}.py` 동일 인터페이스(order_type 지원)
- `backtest/{engine,metrics}.py` 동일 baseline 재사용 | `notify/discord.py` | `utils/{state,logger}.py`
- `dashboard/app.py` 상태파일 기반 LAN 대시보드(라이브 API 호출 0)

## 핵심 설계 원칙 (위반 금지)
1. **AI는 직접 주문하지 않는다.** `decision.json`에 노출/틸트/veto만 기록, 실주문은 룰 엔진이 하드 룰 안에서 실행.
2. **백테스트와 실매매는 동일한 baseline 함수**(`build_baseline`·`baseline_target_shares`·`check_exits`·`plan_orders`)를 쓴다. AI 오버레이는 백테스트 미적용(비결정적 → 라이브 저널로 측정).
3. **하드 룰 우선** — 레짐 노출 천장·종목당 상한·손절/트레일링·일일/MDD 서킷·가드레일은 전략·AI가 못 넘는다.
4. **저회전 우선** — 신규매수는 아침 1회, 손절·트레일링은 장중 상시(`guard`). 마찰비용 최소화.
5. **검증 없이 실전 금지** — 백테스트 → dryrun/guard(PAPER) → 100→200→500→1000만원 단계.

## 전략 요약
- 적격 = 종가>MA20·MA60 & 120일모멘텀>0. 스코어=모멘텀. 상위 N종(자본에 맞춰 2~5) 정수주 균등(또는 AI 틸트 가중).
- 레짐(KODEX200 200·60일선 추세)으로 노출 floor: L0=0/L1=0.7/L2=1.0/L3=1.0, AI 천장 L1=0.9. 청산: 추세이탈(MA20·모멘텀)·레짐RISK-OFF·손절−20%·트레일링−18%(넓게=휩쏘 방지).
- **백테스트(2020+)**: 종목+레짐 CAGR 32.9% / MDD −24.8% / Sharpe 1.54 → 벤치마크(KODEX200 보유 30.4%/−34.6%/1.21) 우위. 튜닝 도구: `scripts/bt_experiments.py`.

## 운영/보안 규칙
- **API 키·계좌번호는 절대 커밋 금지**(`config/secrets.yaml` = gitignore). `config/config.yaml`(파라미터, 키 없음)은 추적.
- **토큰 파일 캐시** 후 재사용(24h). KIS **초당 호출 제한** → sleep+지수 백오프.
- 실전 URL `https://openapi.koreainvestment.com:9443`. 정확한 TR_ID·유량제한은 [KIS 포털](https://apiportal.koreainvestment.com)·[공식 GitHub](https://github.com/koreainvestment/open-trading-api) 대조.
- ⚠️ 이 개발 환경의 시세는 실제의 3~5배로 보이나 **KIS·yfinance가 일치**(합성 아님, 내 지식 기준 미래). 시세 글리치 경보 재발 금지.

## 실행 (v3)
```bash
pip install -r requirements.txt          # config/secrets.yaml 필요(키)
python main.py status      # 계좌·레짐·오늘 후보 (주문 0)
python main.py dryrun      # 종이거래 아침 풀패스 (실주문 0)
python main.py guard       # 장중 손절 점검 PAPER (실주문 0)
python main.py backtest 20200101   # 백테스트+리포트
python main.py collect     # AI용 시장 스냅샷
python main.py decide --exposure 0.6 --tilts '{"005930":1.3}' --vetoes 035720
python main.py review      # 누적 성과·AI효과 리뷰
python main.py live  --i-understand-real-orders    # 실주문 아침 풀패스
python main.py guard --i-understand-real-orders     # 실주문 장중 손절
```
- **하루 한 번 `live`(아침) + 30분마다 `guard`(장중)** = 하이브리드. 실주문은 `--i-understand-real-orders` 필수, 그 외 전부 안전.
- 무인 실행: OS 스케줄러([scripts/scheduler_setup.md](scripts/scheduler_setup.md)) + Cowork([scripts/cowork_morning.md](scripts/cowork_morning.md)). 킬스위치 `touch state/HALT`.
- 상태=`state/`, 캐시=`data/`, 기록=`journal/`(모두 gitignore).

## 사용자 컨텍스트
- 한국 대형주 위주, 안정 지향. 주식 용어에 깊지 않음 → 쉬운 설명.
- 최우선 가치: **손실 최소화 · 운영 단순 · 안정적 수익**. MDD −25~30% 감내. "벤치마크(KODEX200 보유)보다는 나아야".
- 인프라: WSL 개발서버 + Claude Cowork(Desktop) scheduled task로 AI 레짐 판단 활용.
