# 한국투자증권 주식 자동매매 시스템 (v3)

레짐 필터 기반 **저회전 대형주 추세추종** + **AI(Claude Cowork) 방어 코파일럿** 자동매매 시스템.
한국투자증권(KIS) Open API로 국내 대형주 20종을 무인 운용한다. 최우선 가치는 **손실 최소화 · 운영 단순 · 안정적(위험대비) 수익**.

> ⚠️ 투자에는 원금 손실 위험이 있습니다. 이 코드는 도구일 뿐 수익을 보장하지 않습니다. 반드시 dryrun·소액 단계로 검증한 뒤 본인 책임으로 운용하세요.

---

## 1. 한눈에 — 매일 하는 일 (동작 방식)

**2층 하이브리드**입니다. 똑똑한 층(AI)과 튼튼한 층(자동 규칙)이 분업합니다.

```
[층2·지능] Claude Cowork (AI 에이전트)          [층1·집행] WSL crontab (결정론적 규칙)
  08:30 장전 분석 → decision.json 작성     →    09:05 live  : 규칙대로 매수/재배분
  매시간 장중 방어 체크 → decision 갱신     →    매30분+15:18 guard : 손절·서킷·AI방어매도
  15:40 마감 서술형 리포트                       15:40 daily-report : 디스코드 자동 전송
```

- **AI는 절대 직접 주문하지 않습니다.** "노출 60%로 줄여" 같은 **의견**만 `decision.json`에 적고, 실제 매매는 층1(규칙)이 **하드룰 안에서만** 합니다.
- **AI가 꺼져 있어도 안전합니다.** decision이 12시간 지나면 규칙이 알아서 폴백하고, 손절·서킷은 cron이 항상 집행합니다. → Cowork는 "있으면 더 똑똑, 없어도 안전".
- **"다이나믹"은 매매 빈도가 아니라 매일 AI 판단·방어·리포트로 구현됩니다.** 잦은 매매는 소액에서 마찰비용·휩쏘로 손해라는 게 데이터로 반복 확인됐습니다(아래 §4). 그래서 **판단은 자주, 매매는 드물게**가 핵심입니다.

---

## 2. 핵심 개념

- **기계적 baseline**: 대형주 20종에서 추세 적격 종목(종가>MA20·MA60 & 모멘텀>0)을 점수순으로 골라, 레짐(시장국면 0~3)에 맞춘 노출로 **소수정예 정수주** 배분. 신규매수는 **20거래일(약 한 달)에 1회**(저회전·백테스트 검증).
- **AI 방어 코파일럿(Cowork)**: baseline 위에 `decision.json`으로 **노출 조정·종목 틸트·veto**를 얹는다. 실돈 장중 권한은 **방어(노출↓·veto)뿐** — 신규매수·노출 확대는 아침 게이트의 몫. 매 판단은 `journal/decisions.jsonl`·`ai_notes/`에 기록됩니다.
- **하드룰 우선**: 레짐 노출천장·종목당 35%·손절·서킷·가드레일은 전략·AI가 **절대 못 넘습니다.**
- **검증=운영 동일 코드**: 백테스트와 실매매가 같은 baseline 함수를 씁니다("검증한 것 = 도는 것").

---

## 3. 설치

```bash
pip install -r requirements.txt
cp config/secrets.example.yaml config/secrets.yaml   # KIS 실계좌 키·계좌번호 + DISCORD_WEBHOOK_URL 입력
```

- `config/secrets.yaml`(키·계좌·웹훅) = **git 미포함**. `config/config.yaml`(파라미터, 키 없음) = 추적됨.
- 실전 URL `https://openapi.koreainvestment.com:9443`. WSL + miniconda python 사용(절대경로).

---

## 4. 성과·현실적 기대치 (정직하게)

**자본이 1순위 레버입니다.** 같은 전략도 자본에 따라 결과가 크게 다릅니다(2020+ 백테스트, 비용·손절 반영):

| | CAGR | **MDD(최대낙폭)** | Sharpe(위험대비) |
|---|---|---|---|
| KODEX200 매수후보유(벤치) | **+30.5%** | −34.6% | 1.18 |
| 본 시스템 **100만** | +11.3% | −24.1% | 0.97 |
| 본 시스템 **200만** | +18.2% | **−18.5%** | **1.35** |
| 본 시스템 **500만** | +24.4% | −21.4% | **1.49** |

**읽는 법(중요·정직):**
- 본 시스템의 강점은 **"덜 잃기"** 입니다 — 낙폭(MDD)을 벤치 −34.6% → −18~24%로 크게 줄이고, **위험대비수익(Sharpe)은 200만부터 벤치를 앞섭니다(1.35 > 1.18).**
- 반면 **강한 상승장에선 단순 ETF 보유보다 raw 수익(CAGR)이 낮을 수 있습니다.** 항상 100% 주식을 들고 있지 않고(레짐·방어로 현금 비중을 두므로), 그 대가로 폭락장에서 훨씬 덜 잃습니다. **"마음 편한 안정형"** 이지 "지수보다 무조건 더 버는" 시스템이 아닙니다.
- 자본이 클수록 raw 수익도 벤치에 가까워집니다(10M+에선 CAGR도 벤치 추월). **200→500만 증액이 어떤 코드 수정보다 효과적**입니다.
- **빠른 매매·짧은 리밸런싱(5·10일)·더 저렴한 유니버스는 100~500만에서 모두 더 나빴습니다**(검증됨). 그래서 현행 20일·big20 유지가 정답입니다.

도구: `python main.py backtest 20200101`, `python scripts/bt_rebal.py`(리밸런스 주기 비교), `python scripts/bt_redesign.py`(유니버스·자본 비교).

---

## 5. 명령어

| 명령 | 하는 일 | 실주문 |
|---|---|---|
| `python main.py status` | 계좌·레짐·오늘 후보 | ❌ |
| `python main.py brief` | AI 자가복기(최근 결정+성과+보유) | ❌ |
| `python main.py ai-score` | AI 방어/공격 빈도·평균노출·방어 선제성 | ❌ |
| `python main.py review` | 누적 실현손익·승률·AI효과 | ❌ |
| `python main.py daily-report` | **일일 리포트(계좌·보유·AI효과) → 디스코드 전송** | ❌ |
| `python main.py collect [--intraday]` | AI용 시장 스냅샷(장중 경량 옵션) | ❌ |
| `python main.py decide --exposure ... [--intent defensive] [--checkpoint intraday-11h] [--tilts ...] [--vetoes ...]` | AI 의견 기록(+판단 로그) | ❌ |
| `python main.py dryrun` | 종이거래 1회(500만 그림자) | ❌ |
| `python main.py guard` | 장중 손절·방어 점검(무플래그=PAPER) | ❌ |
| `python main.py paper-run --all` / `compare` | 액티브 paper 실험 / 성과 비교표 | ❌ |
| `python main.py backtest [YYYYMMDD]` | 백테스트 + 리포트 | ❌ |
| `python main.py live  --i-understand-real-orders` | **실주문** 아침 풀패스 | ✅ |
| `python main.py guard --i-understand-real-orders` | **실주문** 장중 방어매도 | ✅ |

실주문은 `--i-understand-real-orders` 가 있을 때만 발생. 그 외는 전부 안전(주문 차단).

---

## 6. 무인 운영 셋업

### ① crontab (WSL 터미널 `crontab -e`)
```cron
40 8   * * 1-5 cd ~/koreainvest_autotrade && /home/deepwonwoo/miniconda3/bin/python main.py collect >> logs/cron.log 2>&1
5 9    * * 1-5 cd ~/koreainvest_autotrade && /home/deepwonwoo/miniconda3/bin/python main.py live  --i-understand-real-orders >> logs/cron.log 2>&1
*/30 9-15 * * 1-5 cd ~/koreainvest_autotrade && /home/deepwonwoo/miniconda3/bin/python main.py guard --i-understand-real-orders >> logs/cron.log 2>&1
18 15 * * 1-5 cd ~/koreainvest_autotrade && /home/deepwonwoo/miniconda3/bin/python main.py guard --i-understand-real-orders >> logs/cron.log 2>&1
40 15 * * 1-5 cd ~/koreainvest_autotrade && /home/deepwonwoo/miniconda3/bin/python main.py daily-report >> logs/cron.log 2>&1
```
- `python3` 금지(pandas 없음) — 반드시 절대경로 conda python. 확인: `crontab -l`, `service cron status`.
- 1번째(08:40 `collect`) = Cowork가 읽을 시장 스냅샷을 **WSL이 미리 생성**(Cowork는 Windows라 python 실행 불가).
- 4번째(15:18 `guard`) = 마감 직전 방어(`*/30`의 15:00~15:20 빈틈 메움).

### ② Claude Cowork 예약작업 (파일 기반 v7 · bash 불필요)
⚠️ **Cowork는 Windows라 WSL 작업폴더에서 bash/python 실행이 실패**한다(UNC 경로). 그래서 프롬프트는 **파일 읽기/쓰기 + 웹검색만** 쓰도록 v7로 작성됨 — `state/market_snapshot.json`(cron이 생성)을 읽고 `state/decision.json`을 **직접 써서** 의견을 남긴다(엔진이 읽을 때 안전 클램프).

| | 이름 | 빈도 | 프롬프트 |
|---|---|---|---|
| 장전 | 장전 판단 | **평일 08:45** | [scripts/cowork_morning.md](scripts/cowork_morning.md) **v7** |
| 장중 | 방어 체크 | **평일 고정시각 2~3개**(10:30/12:30/14:00) | [scripts/cowork_intraday.md](scripts/cowork_intraday.md) **v7** |
| 마감 | 복기 리포트 | **평일 15:40** | [scripts/cowork_report.md](scripts/cowork_report.md) **v7** |

- 장중은 **"설명서"(수동)로 두면 자동 실행 안 됨** → 평일 고정시각 2~3개 작업으로 등록. (30분 cron guard가 실제 방어 바닥이라 2~3회로 충분.)
- 폴더(공통): `\\wsl.localhost\ubuntu-22.04\home\deepwonwoo\koreainvest_autotrade` · 모드: 실행 · 모델: Sonnet 4.6 · 절전모드 방지 ON.

### ③ 그 외
- **장중 PC·WSL 켜두기 + 절전 끄기**(09:00~15:30). Cowork가 멈춰도 cron이 방어 바닥.
- **킬스위치**: `touch state/HALT` 로 모든 주문 즉시 정지, `rm state/HALT` 재개.
- **대시보드(선택)**: `python dashboard/app.py` → `http://<PC IP>:5000` (LAN 전용, 상태파일만 읽음).

---

## 7. 하락장 방어 (4중)

1. **레짐(200일선)**: 코스피가 200일 추세선 아래로 이탈 → 노출 0 → **전량 현금화**(약세장 회피의 핵심).
2. **AI 오버레이**: Cowork가 이벤트 리스크(미국 급락·VIX 급등)에 노출↓, guard가 즉시 집행.
3. **손절**: 트레일링 −10%(고점대비)·고정 −20%.
4. **서킷**: 일일 −3% 매수중단 / 누적 MDD −12% 청산.

---

## 8. 매일 받아보는 것 + 직접 점검

- **자동(디스코드)**: 아침 계획(`live`) · 장중 체결/방어(`guard`) · **마감 다이제스트(`daily-report`: 계좌·보유 손익·AI효과)**. → **1분 점검을 직접 돌릴 필요 없음.**
- **직접 보고 싶을 때**: `brief`(AI 복기) · `ai-score`(AI가 도움됐나) · `review`(누적 성과) · `compare`(실돈 vs 실험 vs 벤치).
- **학습 데이터(자동 축적)**: `journal/`의 trades.csv · daily.jsonl · decisions.jsonl · ai_notes/*.md · reports/*.md.

---

## 9. 최소 운용 & 평가 기준

- **최소 20~30 거래일(약 1~1.5개월)**, 가능하면 **전체 리밸런스 1사이클(20거래일) 포함**. 하루·이틀은 노이즈라 판단 금물.
- **평가 3축**: ① 같은 기간 **KODEX200 대비 덜 잃었나/위험대비 나았나** ② **MDD가 −25~30% 안**인가 ③ `ai-score`로 **AI 방어가 선제적이었나**.
- **한 번의 하락장을 겪어봐야** 방어층의 진짜 값어치가 보입니다. "덜 잃었다"가 확인되면 500만 증액을 고려.

---

## 10. 꼭 알아야 할 점

- **"오늘도 주문 없음"이 정상입니다.** 신규매수는 20거래일에 1회. 매일 매매가 없는 게 설계된 동작.
- **이 시스템은 "안정형"입니다.** 강세장에서 지수보다 raw 수익이 낮을 수 있지만, 폭락장에서 훨씬 덜 잃습니다(§4).
- **수익을 더 원하면 빠른 매매가 아니라 자본 증액**(200→500만)이 답입니다(데이터 검증).
- 투자금은 **계좌 잔액으로 조절**(코드 수정 불필요). 자본 바꾸면 `dryrun` 그림자는 `rm state/paper/paper_account.json`로 리셋.

---

## 11. 안전 원칙 (위반 금지)

1. AI는 직접 주문하지 않는다(노출/틸트/veto만 기록, 실행은 룰 엔진).
2. 백테스트와 실매매는 동일한 baseline 함수를 쓴다.
3. 하드룰(노출 천장·종목당 상한·손절·일일/MDD 서킷·가드레일)은 전략·AI가 못 넘는다.
4. 실돈 장중 AI 권한은 **방어(노출↓·veto)뿐** — 신규매수·노출 확대 불가.
5. 시크릿(키·계좌번호·웹훅)은 절대 커밋 금지.
6. 검증 없이 실전 금지(백테스트 → dryrun → 소액 단계).

---

## 12. 문서

- [docs/RUN_GUIDE.md](docs/RUN_GUIDE.md) — 무인 운용 상세 가이드(셋업·점검·명령)
- [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) — 모듈 책임·데이터 흐름
- [docs/USER_GUIDE.md](docs/USER_GUIDE.md) — 사용설명서
- [CLAUDE.md](CLAUDE.md) — 개발/세션 가이드
- [docs/superpowers/specs/](docs/superpowers/specs/) · [docs/superpowers/plans/](docs/superpowers/plans/) — 설계 스펙·구현 플랜
