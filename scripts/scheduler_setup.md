# OS 스케줄러 설정 — 하이브리드 실행 (층1: 결정론적)

> 룰 엔진 + 손절은 **Claude Cowork와 무관하게 OS 스케줄러로 반드시 실행**한다(Desktop이 꺼져 있어도 작동).
> Cowork(층2)은 장전 `decision.json`만 갱신 → 있으면 반영, 없거나 12h 지나면 룰 폴백.

## 실행 시점(평일)

| 시각 | 명령 | 하는 일 |
|------|------|---------|
| **08:30** | `python main.py live --i-understand-real-orders` | 아침 풀패스(신규매수·리밸런스·손절). decision.json 있으면 AI 반영 |
| **09:00~15:30 (30분마다)** | `python main.py guard --i-understand-real-orders` | 장중 손절·트레일링·서킷만(매도 전용, 신규매수 없음) |
| **15:00** | `python main.py guard --i-understand-real-orders` | 마감 전 최종 손절 점검 |

> ⚠️ `--i-understand-real-orders` 는 **충분히 dryrun/guard(PAPER)로 검증한 뒤** 붙인다. 검증 단계에선 `dryrun`/`guard`(플래그 없이).

## A. Windows 작업 스케줄러 (권장)

프로젝트가 WSL에 있으므로 명령을 `wsl` 로 감싼다. "기본 작업 만들기" → 트리거(매일/평일) → 동작 "프로그램 시작":
- 프로그램: `wsl`
- 인수(아침 풀패스):
  ```
  bash -lc "cd ~/koreainvest_autotrade && python3 main.py live --i-understand-real-orders >> logs/cron.log 2>&1"
  ```
- 인수(장중 가드):
  ```
  bash -lc "cd ~/koreainvest_autotrade && python3 main.py guard --i-understand-real-orders >> logs/cron.log 2>&1"
  ```
- 장중 30분 반복: 트리거 "고급 설정 → 작업 반복 간격 30분, 기간 6시간 30분", 시작 09:00.
- 평일만: 트리거를 "매주 → 월~금".

## B. WSL cron (대안)

WSL 안에서 `crontab -e` (cron 데몬이 떠 있어야 함: `sudo service cron start`):
```cron
# 분 시 일 월 요일  (KST 기준, 평일)
30 8  * * 1-5 cd ~/koreainvest_autotrade && python3 main.py live --i-understand-real-orders >> logs/cron.log 2>&1
*/30 9-15 * * 1-5 cd ~/koreainvest_autotrade && python3 main.py guard --i-understand-real-orders >> logs/cron.log 2>&1
```
> WSL2 cron은 PC 재부팅 시 자동 시작이 보장되지 않을 수 있다 → 안정성은 **A(Windows 작업 스케줄러)** 가 낫다.

## 킬스위치 (즉시 정지)

```bash
touch state/HALT     # 모든 주문 즉시 차단(스케줄러가 돌아도 주문 0)
rm state/HALT        # 재개
```
`state/HALT` 가 있으면 `_guarded_execute` 가 모든 주문을 막는다. 이상 징후 시 가장 먼저 쓴다.

## 단계적 실거래 전환

1. **dryrun/guard(PAPER) 2~4주**: 플래그 없이 매일 돌려 로그·알림·이상매매 점검.
2. **100만원 실거래**: 위 스케줄에 `--i-understand-real-orders` 부여. 며칠 무사고 확인.
3. 문제 없으면 계좌 잔액을 **200 → 500 → 1000만원** 으로 늘린다(코드 수정 불필요).
