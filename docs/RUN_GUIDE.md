# 운용 가이드 — 이번 주 100만원 실거래 + 시스템 설명

> 대상: 다음 한 주 동안 KIS 실계좌(약 100만원)로 무인 운용하며 검증.
> 코드는 `main` 최신 기준. 이 문서 하나로 "무엇을 하고, 시스템이 어떻게 도는지" 파악.

---

## ⚠️ 먼저 현실 (꼭 알기)
- **100만원에선 이 전략이 제 성능을 못 냅니다.** 백테스트상 100만 = Sharpe 0.90(지수보다 나쁨), 300만+ = Sharpe 1.46(제 성능). 비싼 모멘텀 리더(삼성전자·하이닉스)를 못 사고 싼 종목만 사기 때문.
- 그래서 **이번 주는 "수익 검증"이 아니라 "무인 운용이 안전하게 잘 도는지 + 데이터 축적" 검증**입니다. 손익에 일희일비하지 마세요(2일에 −4% 났지만 그때 지수는 −7.45%였음 = 시장보다 덜 잃음).
- 본격 수익은 **운용 전 자본을 300~500만+로 올린 뒤**가 의미 있습니다.

---

# Part A. 이번 주 준비 (체크리스트)

## A-1. 코드 최신화 (이미 됨)
저장소는 `main` 최신 상태입니다. 확인만:
```bash
cd ~/koreainvest_autotrade && git branch --show-current   # main 이어야 함
git log --oneline -1                                       # 최신 Merge 커밋
python -m pytest -q                                        # 40 passed
```

## A-2. Cowork 프롬프트 업데이트 (★ 이번에 바뀜)
Claude Desktop → **Cowork → Scheduled Tasks → (기존 장전 작업) → 프롬프트 교체.**
- 새 프롬프트 전문: **[scripts/cowork_morning.md](../scripts/cowork_morning.md)** 의 `---` 사이 내용 전체를 복사해 붙여넣기.
- **무엇이 바뀌었나(v4)**:
  1. `python main.py brief` 추가 → AI가 **자기 지난 결정+성과를 복기**(반복 실수 교정).
  2. **자본 인지** → 스냅샷의 `affordable=false`(못 사는 비싼 종목)엔 틸트 낭비 안 함.
  3. **단호한 방어** → VIX 급등·지정학·악재 등 이벤트 리스크엔 **주저없이 노출 0.5/0.3/0**.
- 주기: **평일 08:30** 유지. 작업 폴더: 이 프로젝트 경로(WSL이면 `\\wsl$\Ubuntu\home\deepwonwoo\koreainvest_autotrade`).

## A-3. crontab 확인 (이미 정상 — 바꿀 것 없음)
현재 등록된 내용(`crontab -l`):
```cron
5 9    * * 1-5 cd ~/koreainvest_autotrade && /home/deepwonwoo/miniconda3/bin/python main.py live  --i-understand-real-orders >> logs/cron.log 2>&1
*/30 9-15 * * 1-5 cd ~/koreainvest_autotrade && /home/deepwonwoo/miniconda3/bin/python main.py guard --i-understand-real-orders >> logs/cron.log 2>&1
```
- **live 09:05 1회**(아침 매수·리밸런스), **guard 30분마다**(손절 점검). conda python 절대경로 정확. ✓
- 확인할 것: ⒜ `crontab -l` 로 위 2줄이 있는지 ⒝ `date` 가 **KST**인지 ⒞ `service cron status` 가 running 인지 ⒟ 장중(09~15시) **PC·WSL 켜두기**(꺼지면 cron 안 돎).

## A-4. 이번 주는 상태 초기화 불필요 (연속 운용)
실계좌가 이미 2일 테스트로 SK텔레콤·LG디스플레이·NAVER를 보유 중 → **그대로 이어서** 운용합니다. (state/ 파일을 지우지 마세요. 트레일링 고점·MDD 기준이 리셋되면 오히려 오작동 가능.)

## A-5. 매일 점검 (1분)
```bash
cd ~/koreainvest_autotrade
python main.py brief      # AI 최근 판단 + 보유 손익
python main.py review     # 누적 성과·AI 효과
tail -20 logs/cron.log    # 오늘 cron이 잘 돌았나(에러·주문)
```
또는 대시보드: `python dashboard/app.py` → 폰/PC에서 `http://<PC IP>:5000`.

## A-6. 비상 정지 (이상하면 즉시)
```bash
touch ~/koreainvest_autotrade/state/HALT   # 모든 주문 즉시 차단(cron 돌아도 주문 0)
rm    ~/koreainvest_autotrade/state/HALT   # 재개
```

---

# Part B. 시스템이 어떻게 도는가 (코드 설명)

## B-1. 큰 그림 — 하이브리드 2층
```
[층1 OS 스케줄러(cron)]  Desktop 꺼져도 작동 · 안전·필수
  평일 09:05  live   : 평가 → 레짐·종목 선정 → 매수/리밸런스/손절 (실주문)
  평일 09~15시 30분  guard : 손절·트레일링·서킷만 점검(매도 전용)
[층2 Claude Cowork]      best-effort · 지능
  평일 08:30  collect → brief(자가복기) → 뉴스조사 → decide(decision.json)
  → decision.json 없거나 12h↑면 룰로 자동 폴백(AI 없어도 안전)
```
**핵심: 층1(룰+손절)은 무조건 돌고, 층2(AI)는 그 위에 판단을 더한다.** AI는 직접 주문하지 않고, 노출/틸트/veto만 기록 → 룰 엔진이 하드룰 안에서 집행.

## B-2. 하루 흐름
1. **08:30 Cowork**: `collect`(시세·수급·미국·VIX·계좌·매수가능 스냅샷) → `brief`(내 지난 판단 복기) → 웹 뉴스 → `decide`(오늘 노출·틸트·veto를 `state/decision.json`에).
2. **09:05 cron `live`**: 룰이 "레짐 + 모멘텀 상위 종목"으로 baseline을 만들고, AI decision을 덧씌워(노출 양방향·틸트·veto, 하드천장 클램프) **목표 정수주** 산출 → 보유와 차이만큼 매수/매도.
3. **09:30~15:00 cron `guard`**: 보유 종목만 손절/트레일링/서킷 점검 → 위반 시 **시장가 매도**(신규매수 없음).

## B-3. 명령(모드) 한눈에
| 명령 | 하는 일 | 실주문 |
|------|---------|--------|
| `status` | 계좌·레짐·오늘 후보 | ❌ |
| `collect` | AI용 시장 스냅샷 생성 | ❌ |
| `brief` | AI 자가복기 리포트(최근 결정+성과) | ❌ |
| `decide ...` | AI 의견 기록(노출·틸트·veto) | ❌ |
| `dryrun` | 종이거래로 아침 풀패스 연습 | ❌ |
| `review` | 누적 성과·AI 효과 | ❌ |
| `backtest` | 과거(2020+) 검증 + 리포트 | ❌ |
| `live --i-understand-real-orders` | **실주문** 아침 풀패스 | ✅ |
| `guard --i-understand-real-orders` | **실주문** 장중 손절 | ✅ |

## B-4. 알고리즘 — "어떻게 사고, 어떻게 파나"
- **산다(매수)**: 대형주 20종 중 ⒜종가>20일선·60일선 ⒝120일 모멘텀>0 인 **추세 좋은 종목**을 점수(모멘텀)순으로, 자본에 맞춰 **2~5종 정수주 균등**(소수정예). 시장 국면(레짐)이 나쁘면(하락장) 매수 0·현금.
- **판다(매도)** — 4가지:
  1. **추세 이탈**: 20일선 깨지거나 모멘텀 음전 → 다음 리밸런스(월 1회)에 교체.
  2. **트레일링 손절 −10%**: 고점 대비 10% 빠지면 정리(이번에 −18%→−10%로 강화: 더 일찍 지킴).
  3. **고정 손절 −20%**: 급락 backstop.
  4. **레짐 RISK-OFF / 일일손실 −3% / 누적낙폭 −12%**: 시장이 무너지면 매수중단·청산.
- **AI 오버레이**: 위 룰 위에 "오늘 위험하니 노출↓ / 이 종목 키워(틸트) / 저 종목 빼(veto)"를 더함. **단 레짐 노출 천장·종목당 상한은 못 넘음.**

## B-5. 안전장치 (모두 자동·하드)
- 실주문은 `--i-understand-real-orders` 있어야만. 그 외 모드 전부 주문 0.
- **킬스위치** `state/HALT` · **시세 sanity**(전일대비 ±31%↑ 글리치면 주문 보류) · **장시간/평일만** · **일일 주문 ≤20건·단건 ≤평가액 50%**.
- **safe_run**: live/guard가 에러나면 크래시 대신 **안전 중단 + 알림**(반쪽 체결 방지). KIS 일시 오류(HTTP 5xx) 재시도 6회.

## B-6. 파일·폴더
- `state/` : `positions.json`(마지막 점검)·`decision.json`(AI)·`risk.json`(서킷)·`peaks.json`(트레일링 고점)·`HALT`(킬스위치) — 모두 자동.
- `journal/` : `trades.csv`·`daily.jsonl`·`decisions.jsonl`·`snapshots.jsonl` — 학습·복기용 기록.
- `config/config.yaml` : 모든 전략·리스크 수치(키 없음). `config/secrets.yaml` : API키(커밋 금지).
- `logs/cron.log` : cron 실행 로그(매일 확인).
- 코드 구조 자세히: [docs/ARCHITECTURE.md](ARCHITECTURE.md).

---

# Part C. 이번 주 끝나면
1. `python main.py review` + `journal/` 데이터로 **AI가 실제로 도움됐는지** 확인.
2. 무인 운용이 안정적이었으면 → **자본을 300~500만+로 증액**(가장 큰 수익 레버).
3. 이상·개선점 있으면 데이터 들고 다음 개선 진행.

> 한 줄 요약: **이번 주는 "안전하게 잘 도는지" 보는 주.** 매일 `brief`·`cron.log`만 확인하고, 이상하면 `touch state/HALT`. 수익은 자본을 키운 뒤.
