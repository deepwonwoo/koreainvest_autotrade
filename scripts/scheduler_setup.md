# OS 스케줄러 설정 — 하이브리드 실행 (층1: 결정론적)

> 룰 엔진 + 손절은 **Claude Cowork와 무관하게 OS 스케줄러로 반드시 실행**한다(Desktop이 꺼져 있어도 작동).
> Cowork(층2)은 장전 `decision.json`만 갱신 → 있으면 반영, 없거나 12h 지나면 룰 폴백.

## 실행 시점(평일)

| 시각 | 명령 | 하는 일 |
|------|------|---------|
| **08:30** | (Cowork) `collect` → `decide` | AI가 decision.json 작성 — **주문 없음**(장전이라 OK) |
| **09:05** | `python main.py live --i-understand-real-orders` | 아침 풀패스(신규매수·리밸런스·손절). **하루 1회만.** decision.json 반영 |
| **09:30~15:00 (30분마다)** | `python main.py guard --i-understand-real-orders` | 장중 손절·트레일링·서킷(매도 전용, 신규매수 없음) |

> 🔴 **`live` 는 반드시 장 시작(09:00) 후에 실행.** 09:00 이전엔 가드(`is_tradeable_time`)가 실주문을 차단해 **아침 매매가 통째로 안 나간다.** 또 `live` 는 **하루 1회**(09:05)만 — 반복하면 과도한 리밸런스. 반복은 `guard` 만.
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
- **live 작업**: 트리거 평일 **09:05**, 1회(반복 없음).
- **guard 작업**: 트리거 평일 **09:30** 시작 + "작업 반복 간격 30분, 기간 6시간".
- 평일만: 트리거를 "매주 → 월~금".

## B. WSL cron (대안)

WSL 안에서 `crontab -e` (cron 데몬이 떠 있어야 함: `sudo service cron start`):
```cron
# 분 시 일 월 요일  (시스템 TZ=KST 기준, 평일)  ※ live는 09:05(장중), 하루 1회
# ⚠️ python3 금지(pandas 없음) — 반드시 절대경로 conda python 사용
5 9    * * 1-5 cd ~/koreainvest_autotrade && /home/deepwonwoo/miniconda3/bin/python main.py live  --i-understand-real-orders >> logs/cron.log 2>&1
*/30 9-15 * * 1-5 cd ~/koreainvest_autotrade && /home/deepwonwoo/miniconda3/bin/python main.py guard --i-understand-real-orders >> logs/cron.log 2>&1
```
- **타임존 필수 확인**: `date` 가 `KST` 로 나와야 한다(UTC면 시각이 9시간 어긋나 장외 실행). 아니면 `sudo ln -sf /usr/share/zoneinfo/Asia/Seoul /etc/localtime`.
- **cron 데몬**: `sudo service cron start` (WSL2는 재부팅 시 자동시작 보장 안 됨 → PC 켜둘 때마다 확인, 또는 A안 권장).
- **python 경로**: 가상환경을 쓰면 `python3` 대신 절대경로(예 `~/koreainvest_autotrade/.venv/bin/python`)로. cron은 최소 환경이라 `requests/pandas/yfinance/pyyaml` 가 그 파이썬에 설치돼 있어야 함.
> WSL2 cron은 PC 재부팅 시 자동 시작이 보장되지 않을 수 있다 → 안정성은 **A(Windows 작업 스케줄러)** 가 낫다.

## 킬스위치 (즉시 정지)

```bash
touch state/HALT     # 모든 주문 즉시 차단(스케줄러가 돌아도 주문 0)
rm state/HALT        # 재개
```
`state/HALT` 가 있으면 `_guarded_execute` 가 모든 주문을 막는다. 이상 징후 시 가장 먼저 쓴다.

## ⚠️ 첫 LIVE 실행은 지켜보기

실제 주문 코드(KIS 주문 API)는 **첫 실거래가 곧 첫 실행**이다(PAPER는 가짜체결, 검증은 차단만 확인). 따라서 **첫날 09:05 live는 cron에 맡기지 말고 직접 손으로** 한 번 실행해 주문이 실제로 체결되는지 본 뒤, 이후를 cron에 맡기는 것을 강력히 권한다:
```bash
# 장중(09:00~15:20)에 직접 1회
cd ~/koreainvest_autotrade && python3 main.py live --i-understand-real-orders
# 그 다음 KIS 앱/HTS에서 체결·잔고가 맞는지 확인
```

## 단계적 실거래 전환

1. **dryrun/guard(PAPER) 2~4주**: 플래그 없이 매일 돌려 로그·알림·이상매매 점검.
2. **100만원 실거래**: 위 스케줄에 `--i-understand-real-orders` 부여. 며칠 무사고 확인.
3. 문제 없으면 계좌 잔액을 **200 → 500 → 1000만원** 으로 늘린다(코드 수정 불필요).
