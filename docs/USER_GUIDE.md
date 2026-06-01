# 사용 설명서 (USER_GUIDE)

한국투자증권 자동매매 시스템 v2 — **레짐 기반 저회전 ETF 추세타이밍**.
이 문서만 보면 설치·실행·운영을 할 수 있게 정리했다.

---

## 0. 한눈에 (제일 중요)
- 이 시스템은 **하루에 한 번 실행**하면 알아서 "오늘 살지/팔지/쉴지"를 판단해 1회 점검·체결하고 끝납니다. (v1처럼 하루종일 켜둘 필요 없음)
- 기본 전략: **KODEX200(코스피 대표 ETF)이 추세 우호(200일선 위)면 보유, 이탈하면 현금.** 하락장을 피해 **크게 잃지 않는 것**이 1순위.
- 안전장치: 실주문은 명시 플래그가 있어야만 나갑니다. 그 전엔 **종이거래(dryrun)** 로 무한 연습.

---

## 1. 설치 (최초 1회)
```bash
cd ~/koreainvest_autotrade
python3 -m venv .venv && source .venv/bin/activate   # (선택) 가상환경
pip install -r requirements.txt
```
키 설정: `config/secrets.yaml` 에 KIS 앱키/계좌가 들어있어야 합니다.
없으면 템플릿 복사 후 채우기:
```bash
cp config/secrets.example.yaml config/secrets.yaml   # 그리고 값 입력
```
> `config/secrets.yaml` 은 git에 올라가지 않습니다(.gitignore). **절대 공유 금지.**

---

## 2. 매일 쓰는 명령 (4개만 기억)
| 명령 | 하는 일 | 실주문? |
|------|---------|---------|
| `python main.py status`  | 계좌·오늘 레짐·목표를 보여줌 | ❌ |
| `python main.py dryrun`  | **종이거래**로 1회 점검·체결(연습) | ❌ |
| `python main.py backtest`| 과거 데이터로 전략 검증 + 리포트 | ❌ |
| `python main.py live --i-understand-real-orders` | **실제 주문** 1회 점검·체결 | ✅ |

추가:
- `python main.py plan`    → 오늘 목표 배분만 JSON으로
- `python main.py collect` → 레짐 입력 데이터 수집(AI/Cowork용)

### 권장 일과 (장중, 예: 오전 9시 30분 이후)
1. `python main.py status` 로 오늘 레짐 확인
2. (연습 단계) `python main.py dryrun`
3. (실거래 단계) `python main.py live --i-understand-real-orders`

> ETF 추세타이밍은 매매가 드뭅니다(연 ~6회). 대부분의 날은 "주문 없음(목표 유지)" 가 정상입니다.

---

## 3. 단계별 실전 전환 (안전 절차)
1. **dryrun 으로 2~4주**: 매일 돌려 로그/알림이 정상인지, 이상 매매가 없는지 확인.
2. **실거래 100만원**: `live` 플래그로 시작. 며칠 무사고 확인.
3. 문제 없으면 **200 → 500 → 1000만원** 으로 계좌 잔액을 늘려가며 단계 상향.
   - 투자금은 **계좌에 넣는 금액으로 조절**합니다(코드는 그대로). 시스템은 "주문가능현금"을 기준으로 비중을 잡습니다.

---

## 4. 결과 확인
- **state/positions.json** : 마지막 점검 결과(레짐·보유·평가액·당일손익·낙폭).
- **journal/trades.csv** : 모든 매매 기록(학습용 누적).
- **journal/daily.jsonl** : 매일 스냅샷(전략 개선 분석용).
- **logs/날짜.log** : 실행 로그.
- **Discord** : 점검 요약 자동 알림(웹훅 설정 시).

---

## 5. 안전장치 (하드 룰 — 자동 작동)
`config/config.yaml` 의 `risk:` 에서 조정. 기본값:
- 일일 최대손실 **−3%** 도달 → 그날 신규매수 중단
- 누적 낙폭(MDD) **−12%** 도달 → 보수화·청산
- 레짐 0(하락장) → 신규매수 0, 현금 보유

---

## 6. AI(Cowork) 연동 — 선택, 나중에 붙여도 됨
매일 장전 Claude가 시장을 보고 "오늘은 보수적으로" 같은 판단을 더해줄 수 있습니다.
- 작동: Cowork 스케줄 작업이 `python main.py collect` 실행 → 결과를 보고 `state/decision.json` 작성.
- 시스템은 decision.json 의 **노출 하향(보수화)만** 반영(절대 공격적으로 못 키움 = 안전).
- decision.json 이 없거나 오래되면 자동으로 룰 기반으로 동작. **AI 없이도 완전히 돌아갑니다.**
- 설정 방법: [scripts/cowork_morning.md](../scripts/cowork_morning.md) 참고.

---

## 7. 자주 묻는 것
- **Q. 실수로 실주문 나가지 않나요?** → `live` + `--i-understand-real-orders` 둘 다 있어야만 주문. 그 외 모드는 주문 코드가 차단됩니다.
- **Q. 매매를 안 하는데 고장인가요?** → ETF 추세타이밍은 원래 드뭅니다. 추세가 유지되면 계속 보유, 추세가 깨질 때만 매도. 정상입니다.
- **Q. 전략을 바꾸려면?** → `config/config.yaml` 의 `strategy.mode` 를 `stock_momentum` 으로. 단 백테스트로 먼저 확인하세요.
- **Q. 투자금을 늘리려면?** → 계좌에 돈을 더 넣으면 됩니다. 코드 수정 불필요.
