# 한국투자증권 주식 자동매매 시스템 (v3)

레짐 필터 기반 **저회전 대형주 추세추종** + **AI(Claude) 오버레이** 자동매매 시스템.
한국투자증권(KIS) Open API로 국내 대형주 20종을 운용한다. **손실 최소화·운영 단순·안정적 수익**이 1순위.

> ⚠️ 투자에는 원금 손실 위험이 있습니다. 이 코드는 도구일 뿐 수익을 보장하지 않습니다. 반드시 dryrun·소액 단계 검증 후 본인 책임으로 운용하세요.

## 핵심 개념

- **기계적 baseline**: 대형주 20종에서 추세(MA20·MA60·모멘텀) 적격 종목을 점수순으로 골라, 레짐(시장국면 0~3)에 맞춘 노출로 **소수정예 정수주** 배분. 백테스트로 검증됨.
- **AI 오버레이(Claude Cowork)**: baseline 위에 `decision.json`으로 **노출 조정·종목 틸트·veto**를 얹는다. AI는 **직접 주문하지 않고**, 하드 룰(레짐 노출 천장·종목당 상한·손절)을 **절대 못 넘는다.**
- **하이브리드 실행**: OS 스케줄러(층1)가 룰+손절을 무조건 실행, Cowork(층2)이 지능을 더한다. AI가 꺼져 있어도 안전.
- **저회전**: 신규매수는 아침 1회, 손절·트레일링은 장중 상시(`guard`). 마찰비용 최소화.

## 백테스트 (2020+, 비용·손절 반영)

| 전략 | CAGR | **MDD** | Sharpe | 회전율 |
|------|------|---------|--------|--------|
| **종목+레짐(본 시스템)** | +32.9% | **−24.8%** | 1.54 | 25x |
| KODEX200 매수후보유(벤치) | +30.4% | −34.6% | 1.21 | 보유 |

벤치마크 대비 **수익↑·낙폭 10%p 방어·Sharpe 우위**. 2018+(코로나·2022 약세장)에서도 유지. (`python main.py backtest`)

## 설치

```bash
pip install -r requirements.txt
cp config/secrets.example.yaml config/secrets.yaml   # 그리고 KIS 실계좌 키 입력
```
- `config/secrets.yaml`(키·계좌) = **git 미포함**. `config/config.yaml`(파라미터, 키 없음) = 추적됨.
- 서버 URL: 실전 `https://openapi.koreainvestment.com:9443`.

## 사용 (명령)

| 명령 | 하는 일 | 실주문 |
|------|---------|--------|
| `python main.py status` | 계좌·레짐·오늘 후보 | ❌ |
| `python main.py plan` | 오늘 목표(JSON) | ❌ |
| `python main.py dryrun` | 종이거래 1회 점검(연습) | ❌ |
| `python main.py guard` | 장중 손절·트레일링 점검(매도전용) | ❌(PAPER) |
| `python main.py backtest [YYYYMMDD]` | 백테스트 + 리포트 | ❌ |
| `python main.py collect` | AI용 시장 스냅샷 | ❌ |
| `python main.py decide --exposure ... [--tilts ...] [--vetoes ...]` | AI 의견 기록 | ❌ |
| `python main.py review` | 누적 성과·AI효과 리뷰 | ❌ |
| `python main.py live --i-understand-real-orders` | **실주문** 아침 풀패스 | ✅ |
| `python main.py guard --i-understand-real-orders` | **실주문** 장중 손절 | ✅ |

실주문은 `--i-understand-real-orders` 가 있어야만 발생. 그 외는 전부 안전(주문 차단).

## 무인 운영 (하이브리드)

- OS 스케줄러로 평일 08:30 `live`, 09:00~15:30 30분마다 `guard` 실행 → [scripts/scheduler_setup.md](scripts/scheduler_setup.md).
- 장전 Claude Cowork가 `decision.json` 갱신 → [scripts/cowork_morning.md](scripts/cowork_morning.md).
- **킬스위치**: `touch state/HALT` 로 모든 주문 즉시 정지, `rm state/HALT` 로 재개.
- 대시보드: `python dashboard/app.py` → `http://<PC IP>:5000` (LAN 전용, 상태파일만 읽음).

## 단계적 실거래 전환

dryrun/guard(PAPER) 2~4주 → 실거래 **100 → 200 → 500 → 1000만원**(각 단계 무사고 확인 후 증액). 투자금은 계좌 잔액으로 조절(코드 수정 불필요).

## 문서

- [docs/USER_GUIDE.md](docs/USER_GUIDE.md) — 설치·운영 사용설명서
- [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) — 모듈 책임·데이터 흐름
- [docs/backtest_report.md](docs/backtest_report.md) — 백테스트 결과
- [CLAUDE.md](CLAUDE.md) — 개발/세션 가이드
- [docs/superpowers/specs/](docs/superpowers/specs/) — v3 설계 스펙

## 안전 원칙 (위반 금지)

1. AI는 직접 주문하지 않는다(노출/틸트/veto만 기록, 실행은 룰 엔진).
2. 백테스트와 실매매는 동일한 baseline 함수를 쓴다.
3. 하드 룰(노출 천장·종목당 상한·손절·일일/MDD 서킷·가드레일)은 전략·AI가 못 넘는다.
4. 검증 없이 실전 금지(백테스트 → dryrun → 소액 단계).
