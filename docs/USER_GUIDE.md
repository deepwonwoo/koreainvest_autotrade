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

## 6. 웹 대시보드 (보유·레짐·손익 한눈에)
```bash
python dashboard/app.py        # → http://<이 PC의 IP>:5000
```
- 같은 **집 네트워크의 폰/노트북**에서도 `http://<PC IP>:5000` 으로 접속 가능(0.0.0.0 바인딩).
- 표시: 시장 레짐, 목표 노출, 평가액, 당일손익, 현재 낙폭, 보유종목, 최근 거래, AI 판단.
- **라이브 API를 호출하지 않고 상태파일만 읽습니다** → 빠르고, 키 노출 없음. (`status`/`dryrun`/`live` 를 한 번 돌려 `state/positions.json` 이 생긴 뒤 의미 있는 값이 표시됨)
- ⚠️ 보안: 집 네트워크 전용입니다. **공유기에서 외부 인터넷으로 5000포트를 열지(포트포워딩) 마세요.**

---

## 7. AI(Cowork) 연동 — 선택, 매일 장전 자동 판단

매일 장전 Claude가 시장을 보고 "오늘은 위험하니 노출 낮춰" 같은 판단을 더해줍니다.
**AI는 위험을 낮추는 것만 가능**하고(절대 공격적으로 못 키움), 실제 주문은 룰 엔진이 합니다.

### 작동 원리
```
[매일 08:30 Cowork] python main.py collect   → state/market_snapshot.json
                    Claude가 스냅샷 읽고 판단 → python main.py decide --exposure ...
                                              → state/decision.json (노출상한 기록)
[장중] python main.py dryrun (또는 live)      → 엔진이 decision.json 의 노출을
                                                '룰보다 낮을 때만' 반영해 체결
```
- decision.json 이 없거나 12시간 지나면 자동으로 **룰 기반**으로 복귀. **AI 없이도 완전히 작동합니다.**

### 내가 해야 할 설정 (한 번만)
1. Windows에서 **Claude Desktop** 실행 (Cowork은 **유료 플랜** Pro/Max 등 필요).
2. **Cowork → Scheduled Tasks → 새 작업**: 주기 "평일 매일 08:30".
3. 작업 폴더를 이 프로젝트로 지정.
4. [scripts/cowork_morning.md](../scripts/cowork_morning.md) 의 `---` 사이 프롬프트를 붙여넣기.
5. **첫 1회는 수동 실행**해서 `state/decision.json` 이 만들어지는지 확인.

### ⚠️ 중요 — 실행 환경(WSL vs Windows)
이 프로젝트는 WSL(우분투)에 있고, Cowork은 보통 **Windows 쪽**에서 명령을 실행합니다.
그래서 Cowork 작업의 명령은 **WSL 안에서 돌도록** 해야 합니다. 둘 중 하나:
- (권장) 명령 앞에 `wsl` 을 붙이기:
  `wsl bash -lc "cd ~/koreainvest_autotrade && python3 main.py collect"`
- 또는 작업을 아예 WSL 터미널 기준으로 실행하도록 설정.
> 첫 수동 실행 때 이 부분이 제대로 되는지 꼭 확인하세요(가장 흔한 막힘 포인트).

---

## 8. 자주 묻는 것
- **Q. 실수로 실주문 나가지 않나요?** → `live` + `--i-understand-real-orders` 둘 다 있어야만 주문. 그 외 모드는 주문 코드가 차단됩니다.
- **Q. 매매를 안 하는데 고장인가요?** → ETF 추세타이밍은 원래 드뭅니다. 추세가 유지되면 계속 보유, 추세가 깨질 때만 매도. 정상입니다.
- **Q. 전략을 바꾸려면?** → `config/config.yaml` 의 `strategy.mode` 를 `stock_momentum` 으로. 단 백테스트로 먼저 확인하세요.
- **Q. 투자금을 늘리려면?** → 계좌에 돈을 더 넣으면 됩니다. 코드 수정 불필요.
