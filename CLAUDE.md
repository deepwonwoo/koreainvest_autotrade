# CLAUDE.md

한국투자증권(KIS) Open API 기반 **국내주식 자동매매 시스템**. 이 파일은 Claude Code 세션이 프로젝트 맥락을 빠르게 잡기 위한 가이드다.

## 프로젝트 현황 (v2 구현됨)
- **v1(레거시)**: 변동성 돌파 데이트레이딩 = `legacy_main_v1.py` + 루트 `api/ strategy/ risk/ ...`. 마찰비용·레짐부재로 수익성 낮음. 참고용 보존.
- **v2(현행)**: 레짐 기반 **저회전 ETF 추세타이밍**. `src/` 패키지 + `main.py` 멀티모드. 실제 API로 검증 완료(읽기전용+종이거래). 백테스트로 전략 선택 끝(아래).
- **선택된 주력 전략**: `etf_trend` (KODEX200 200일선 위 보유/아래 현금). 백테스트(2018~) MDD −27%로 가장 방어적, 연 ~6회 매매. 사용자 합의: 손실회피·단순 우선, MDD −25~30% 감내.
- **반드시 먼저 읽을 문서**: [docs/plan.md](docs/plan.md)(스펙), [docs/research.md](docs/research.md)(근거), [docs/backtest_report.md](docs/backtest_report.md)(검증결과), [docs/USER_GUIDE.md](docs/USER_GUIDE.md)(사용법).

## v2 아키텍처 (src/)
- `kis/client.py` KIS REST(토큰 파일캐시·백오프·**주문 안전장치 enable_orders**) | `kis/endpoints.py` TR_ID 상수
- `data/history.py` 일봉 수집·캐시(페이지네이션) | `data/indicators.py` 지표
- `regime/regime.py` 룰 레짐(0~3, 히스테리시스) | `strategy/trend_swing.py` 종목전략 신호
- `engine/planner.py` 오늘 목표 산출(etf_trend/stock_momentum + AI decision 클램프) | `engine/trader.py` 1회 점검·체결 | `engine/collect.py` 레짐 입력 수집
- `agent/schema.py` decision.json 검증·클램프·읽기/쓰기(`main.py decide` CLI가 작성, AID은 **노출 하향만** 반영)
- `broker/{base,paper,live}.py` 가짜체결↔실주문 동일 인터페이스 | `risk/manager.py` 하드룰 | `notify/discord.py` | `utils/{state,logger}.py`
- `backtest/{engine,metrics}.py` 동일 전략 함수 재사용 백테스트 | `dashboard/app.py` 상태파일 기반 웹 대시보드(LAN, 라이브 API 호출 0)

## 핵심 설계 원칙 (위반 금지)
1. **AI는 직접 주문하지 않는다.** AI는 `state/decision.json`에 레짐/파라미터만 기록, 실주문은 룰 엔진이 하드 룰 안에서 실행.
2. **백테스트와 실매매는 동일한 전략 인터페이스**를 쓴다.
3. **저회전 우선** — 마찰비용(거래세 ~0.15%+수수료+슬리피지)이 수익을 잠식하므로 매매 빈도를 최소화한다.
4. **하드 룰 우선** — 종목당/총노출 상한, 일일·누적 손실 서킷브레이커는 전략·AI가 못 넘는다.
5. **검증 없이 실전 금지** — 모의투자(openapivts) → 100만원 → 1000만원 순. 백테스트 지표 충족이 게이트.

## 운영/보안 규칙
- **API 키·계좌번호는 절대 커밋하지 않는다** (현 `config.yaml`은 비어있음; 재설계 시 secrets 분리).
- **토큰은 파일 캐시 후 재사용** (24h 유효, 과발급 시 제한). 만료 시에만 재발급.
- KIS는 **초당 호출 제한**이 있으므로 호출 사이 sleep + 지수 백오프.
- 모의투자 URL `https://openapivts.koreainvestment.com:29443` / 실전 `https://openapi.koreainvestment.com:9443`.
- 정확한 TR_ID·필드·유량제한은 [KIS 포털](https://apiportal.koreainvestment.com)·[공식 GitHub](https://github.com/koreainvestment/open-trading-api)에서 대조.

## 실행 (v2)
```bash
pip install -r requirements.txt          # config/secrets.yaml 필요(키)
python main.py status     # 계좌·레짐·오늘목표 (주문 0)
python main.py dryrun     # 종이거래 1회 (실주문 0)
python main.py backtest 20180101   # 백테스트+리포트
python main.py collect    # 레짐 입력 수집 → state/market_snapshot.json
python main.py live --i-understand-real-orders   # 실주문(명시 플래그 필수)
```
- **하루 한 번 실행 = 1회 점검·체결 후 종료**(멱등·재시작가능). v1식 종일 루프 없음.
- 실주문은 `live`+`--i-understand-real-orders` 둘 다 있어야 발생. 그 외 전부 안전(주문 차단).
- 비밀키는 `config/secrets.yaml`(gitignore). 상태=`state/`, 캐시=`data/`, 기록=`journal/`(모두 gitignore).

## 사용자 컨텍스트
- 한국 주식 위주, 대형주 선호(안정 지향). 주식 용어에 깊지 않음 → 설명 시 쉬운 표현.
- 최우선 가치: **손실 최소화 · 운영 단순 · 안정적 수익**.
- 인프라: WSL 개발서버 + Claude desktop scheduled task로 AI 레짐 판단 활용 의향.
