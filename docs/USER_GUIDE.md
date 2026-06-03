# 사용 설명서 (USER_GUIDE) — v3

한국투자증권 자동매매 시스템 v3 — **대형주 추세추종 + 레짐 + AI 오버레이**.
이 문서만 보면 설치·실행·운영을 할 수 있게 정리했다.

---

## 0. 한눈에 (제일 중요)
- 이 시스템은 매일 **아침에 한 번(`live`)** "오늘 살지/팔지/쉴지"를 판단해 매수·리밸런스하고, **장중에는 30분마다(`guard`)** 손절·트레일링만 점검합니다.
- 전략: **대형주 20종 중 추세 좋은 소수(2~5종)를 보유**, 시장이 나쁘면(레짐 하락) 현금으로 빠집니다. **크게 잃지 않는 것**이 1순위.
- AI(Claude Cowork)는 "오늘 위험하니 노출 낮춰 / 이 종목 비중 키워 / 저 종목은 빼"처럼 **의견만** 더하고, **실제 주문은 룰 엔진**이 하드 룰 안에서만 합니다.
- 안전장치: 실주문은 `--i-understand-real-orders` 가 있어야만 나갑니다. 그 전엔 `dryrun`/`guard`(종이거래)로 무한 연습. **`touch state/HALT` 한 줄로 모든 주문 즉시 정지.**

---

## 1. 설치 (최초 1회)
```bash
cd ~/koreainvest_autotrade
python3 -m venv .venv && source .venv/bin/activate   # (선택)
pip install -r requirements.txt
cp config/secrets.example.yaml config/secrets.yaml   # 그리고 KIS 실계좌 키 입력
```
- `config/secrets.yaml`(키·계좌)은 git에 안 올라갑니다(.gitignore). **절대 공유 금지.**
- `config/config.yaml`(전략·리스크 파라미터, 키 없음)은 추적되며 여기서 모든 임계값을 조정합니다.

---

## 2. 매일 쓰는 명령
| 명령 | 하는 일 | 실주문? |
|------|---------|---------|
| `python main.py status`  | 계좌·오늘 레짐·후보 | ❌ |
| `python main.py dryrun`  | **종이거래**로 아침 풀패스(연습) | ❌ |
| `python main.py guard`   | **종이거래**로 장중 손절 점검 | ❌ |
| `python main.py backtest`| 과거(2020+) 검증 + 리포트 | ❌ |
| `python main.py review`  | 누적 성과·AI 효과 리뷰 | ❌ |
| `python main.py live --i-understand-real-orders`  | **실주문** 아침 풀패스 | ✅ |
| `python main.py guard --i-understand-real-orders` | **실주문** 장중 손절 | ✅ |

> 추세추종은 매매가 드뭅니다(연 수회~수십회). 대부분의 날은 "주문 없음(목표 유지)" 가 정상입니다.

---

## 3. 무인 운영 (하이브리드 — 권장)
"매일 사람이 직접 명령"이 번거로우면, **OS 스케줄러가 자동 실행**하게 합니다.

```
[층1 OS 스케줄러] 평일 08:30 live, 09:00~15:30 30분마다 guard   ← 룰+손절 무조건 실행(Desktop 꺼져도 작동)
[층2 Claude Cowork] 평일 08:30 collect → decision.json 갱신       ← AI 지능(있으면 반영, 없으면 룰 폴백)
```
- OS 스케줄러 등록법: [scripts/scheduler_setup.md](../scripts/scheduler_setup.md) (Windows 작업 스케줄러 / WSL cron).
- Cowork 설정: [scripts/cowork_morning.md](../scripts/cowork_morning.md) 의 프롬프트를 Claude Desktop → Cowork → Scheduled Tasks(평일 08:30)에 붙여넣기.
- **킬스위치**: 이상하면 `touch state/HALT` → 모든 주문 즉시 정지. 해제는 `rm state/HALT`.

---

## 4. 단계적 실거래 전환 (안전 절차)
1. **dryrun/guard(PAPER) 2~4주**: 매일 돌려 로그·이상매매 점검.
2. **실거래 100만원**: 스케줄에 `--i-understand-real-orders` 부여. 며칠 무사고 확인.
3. 문제 없으면 계좌 잔액을 **200 → 500 → 1000만원** 으로 증액(코드 수정 불필요).
   - 자본이 커지면 보유 종목수(N)가 자동으로 늘어 분산이 강화됩니다(소수정예 사이징).

---

## 5. 결과 확인
- **state/positions.json** : 마지막 점검(레짐·보유·평가액·손익·낙폭).
- **journal/trades.csv / daily.jsonl** : 매매·일별 누적(학습용).
- **python main.py review** : 실현손익·승률·레짐분포·AI개입 요약.
- **대시보드**: `python dashboard/app.py` → `http://<PC IP>:5000` (집 네트워크 전용, 상태파일만 읽음).

---

## 6. 안전장치 (하드 룰 — 자동 작동)
`config/config.yaml` 에서 조정. 기본값:
- 레짐 0(하락장) → 신규매수 0, 현금 보유.
- 종목 손절 −20%·트레일링 −18%(추세 청산이 1차, 이건 급락 backstop) → **손절 매도는 시장가로 확실히 체결.**
- 일일 최대손실 −3% → 그날 신규매수 중단 / 누적 낙폭(MDD) −12% → 청산.
- 가드레일: 장시간(09:00~15:20)·평일에만 실주문, 시세 글리치(전일대비 ±31%↑) 보류, 일일 주문 ≤20건·단건 ≤평가액 50%, `state/HALT` 킬스위치.

---

## 7. AI(Cowork) 연동 — 선택, 매일 장전
매일 장전 Claude가 시장·종목을 보고 "오늘 위험하니 노출 낮춰 / 이 종목 키워 / 저 종목 빼" 같은 판단을 더합니다.
- **AI는 직접 주문 안 함.** `decision.json`에 노출(0~1)·틸트(0.5~1.5)·veto만 기록 → 엔진이 **레짐 하드 천장 안에서만** 반영.
- decision.json이 없거나 12시간 지나면 자동 **룰 기반** 복귀. AI 없이도 완전히 작동.
- ⚠️ 실행 환경(WSL vs Windows): Cowork 명령은 WSL 안에서 돌게 `wsl bash -lc "cd ~/koreainvest_autotrade && python3 main.py collect"` 형태로.

---

## 8. 자주 묻는 것
- **Q. 실수로 실주문 나가나요?** → `live`/`guard` + `--i-understand-real-orders` 둘 다 있어야만. 그 외 모드는 주문 차단.
- **Q. 매매를 안 하는데 고장인가요?** → 추세추종은 원래 드뭅니다. 추세 유지 시 계속 보유, 깨질 때만 매도. 정상.
- **Q. 벤치마크보다 나은가요?** → 백테스트(2020+)상 종목+레짐이 KODEX200 보유 대비 수익↑·낙폭 10%p 방어. 단 강세장에선 지수를 "크게" 이기진 않습니다(안정 우선).
- **Q. 즉시 멈추려면?** → `touch state/HALT`.
- **Q. 투자금을 늘리려면?** → 계좌에 돈을 더 넣으면 됩니다(코드 수정 불필요).
