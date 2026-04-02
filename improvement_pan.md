# 자동매매 전략 강화 — 수익률 개선 구현 계획

현재 변동성 돌파 전략만으로는 **허위 매수 신호가 많고, 수익을 극대화하지 못하는** 구조적 문제가 있습니다.
이 계획은 실전에서 수익을 낼 가능성을 높이는 5가지 핵심 개선을 구현합니다.

## 현재 코드의 핵심 문제 (코드 리뷰 결과)

| 문제 | 영향 | 심각도 |
|------|------|--------|
| **변동성 돌파만으로 매수 판단** → 허위 신호 다수 | 손절만 반복 | 🔴 |
| **거래량 확인 없음** → 거래량 없는 돌파는 가짜 | 승률 저하 | 🔴 |
| **고정 익절(+5%)** → 큰 상승장에서 수익을 조기 확정 | 수익 제한 | 🔴 |
| **K=0.5 고정** → 이전 코드(t.py)는 K=0.4였고, 최적화 없음 | 기회 놓침 | 🟡 |
| **API 오류 시 retry 없음** → 장중 프로그램 멈춤 가능 | 안정성 | 🟡 |
| **32종목 매 3초 스캔** → 과도한 API 호출 (초당 제한 위반 가능) | 안정성 | 🟡 |

## Proposed Changes

---

### 전략 모듈 강화

#### [MODIFY] [volatility_breakout.py](file:///home/deepwonwoo/koreainvest_autotrade/strategy/volatility_breakout.py)

기존 "현재가 > 목표가"에 **3가지 필터**를 추가합니다:

1. **거래량 필터**: 당일 거래량이 전일 거래량의 1.5배 이상일 때만 매수
   - 거래량 없는 돌파 = 가짜 신호. 이 필터만으로 허위 매수 50%+ 감소 예상
   
2. **5일 이동평균 추세 필터**: 현재가 > 5일 이동평균일 때만 매수
   - 하락 추세에서 역방향 매수 방지

3. **당일 시가 대비 상한 제한**: 시가 대비 +5% 이상 급등한 경우 매수 금지
   - 너무 늦게 탄 (고점 추격) 거래 방지

또한 `get_market_data()` 메서드를 추가하여 일봉 데이터에서 거래량/이동평균을 한 번에 계산합니다.

---

### 리스크 관리 강화

#### [MODIFY] [manager.py](file:///home/deepwonwoo/koreainvest_autotrade/risk/manager.py)

1. **트레일링 스톱 구현**: 고정 익절(+5%) 대신, 매수 후 고점을 추적하여 고점 대비 -2% 하락 시 매도
   - 예: 매수 → +3% → +7% → +5%(고점 7%에서 -2%) → 매도 → 실현 수익 +5%
   - 기존 고정 익절이면 +5%에서 매도했을 것 → 트레일링이 더 유리
   
2. **변동성 기반 손절가**: 기존 고정 -3%에 추가로, [t.py](file:///home/deepwonwoo/koreainvest_autotrade/t.py)에 있던 **변동성 기반 손절가** 로직 적용
   - 손절가 = 시가 - (전일 고가 - 전일 저가) × 0.2
   - 변동성이 큰 종목은 넓은 손절, 작은 종목은 좁은 손절

3. **매수 고점 추적 딕셔너리**: `_peak_prices`로 종목별 최고가를 매 체크마다 갱신

---

### API 안정성 강화

#### [MODIFY] [client.py](file:///home/deepwonwoo/koreainvest_autotrade/api/client.py)

1. **API 요청 retry**: 네트워크 오류 시 최대 3회 재시도 (1초, 2초, 4초 지수 백오프)
   - `_request_with_retry()` 공통 메서드 추가
   
2. **레이트 리미터**: API 호출 간 최소 간격 보장 (초당 최대 3~5회)

---

### 메인 루프 최적화

#### [MODIFY] [main.py](file:///home/deepwonwoo/koreainvest_autotrade/main.py)

1. **매수 후 buy_amount 재계산**: 매수 성공 시 잔여 현금 기반으로 다음 종목 매수 금액 재계산
2. **매수 신호 로깅 강화**: 필터 통과/거부 사유를 Discord로 전송 (디버깅용)
3. **트레일링 스톱 데이터 전달**: `risk_mgr`에 매수 종목 고점 추적 정보 연동

---

### 설정 업데이트

#### [MODIFY] [config.yaml](file:///home/deepwonwoo/koreainvest_autotrade/config.yaml)

```yaml
# K계수를 0.4로 변경 (이전 t.py 사용값, 0.5보다 민감하지만 기회 ↑)
VOLATILITY_K: 0.4

# 트레일링 스톱 (고점 대비 -2% 하락 시 매도)
TRAILING_STOP: -0.02

# 거래량 필터 배수 (전일 대비 1.5배 이상)
VOLUME_FILTER_RATIO: 1.5

# 시가 대비 최대 매수 허용가 비율 (+5% 이상 급등 시 매수 금지)
MAX_BUY_FROM_OPEN: 0.05
```

---

## 변경하지 않는 것

- [notification/discord.py](file:///home/deepwonwoo/koreainvest_autotrade/notification/discord.py) — 변경 불필요
- [utils/logger.py](file:///home/deepwonwoo/koreainvest_autotrade/utils/logger.py) — 변경 불필요
- `dashboard/` — 변경 불필요

## Verification Plan

> [!IMPORTANT]
> 현재 프로젝트에 테스트가 없습니다. 실전 투자 코드이므로 **모의투자 서버**에서 반드시 검증 필요.

### 자동 검증
- Python 구문 오류 체크: `python -m py_compile main.py`, `python -m py_compile strategy/volatility_breakout.py`, `python -m py_compile risk/manager.py`, `python -m py_compile api/client.py`
- import 체인 검증: `python -c "from strategy.volatility_breakout import VolatilityBreakoutStrategy; from risk.manager import RiskManager; from api.client import KoreaInvestClient; print('All imports OK')"`

### 수동 검증 (사용자)
1. [config.yaml](file:///home/deepwonwoo/koreainvest_autotrade/config.yaml)에서 `URL_BASE`를 모의투자 서버로 변경 후 `python main.py` 실행
2. Discord 알림으로 다음 사항 확인:
   - 종목별 목표가, 거래량 필터, 이평선 필터 로그가 출력되는지
   - 매수 시 필터 통과 사유가 함께 표시되는지
   - 트레일링 스톱이 고점 추적 로그를 남기는지
3. 장 중에 실제 매수/매도가 정상 동작하는지 모의투자로 1일 운영
