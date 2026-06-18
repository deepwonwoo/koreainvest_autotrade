# 운용 가이드 — 사용법 + 시스템 설명 (2026-06-11 갱신)

> KIS 실계좌 무인 운용 가이드. 코드는 `main` 최신 기준(리밸런스 게이팅 + PAPER/LIVE 분리 반영).

---

## 0. 한눈에 — 시스템이 매일 하는 일

```
[08:30~08:45 Claude Cowork(층2·지능)]  collect → brief(자가복기) → 웹 뉴스조사
   → decide(노출·틸트·veto를 decision.json에) + ai_notes에 전체분석 저장
[09:05 cron live(층1·실주문)]   리밸런스일(20거래일마다)에만 매수·재배분.
   그 외 날은 보유유지 + 손절 + AI노출↓ 방어매도만
[09:30~15:00 cron guard(30분)]  손절·트레일링·서킷 + AI 노출↓ 즉시 방어매도
```
- **AI는 직접 주문 안 함**(의견만), 룰 엔진이 하드룰 안에서 집행.
- decision.json이 없거나 12h 지나면 **룰 폴백**(AI 없어도 안전).
- **신규매수는 20거래일마다 1회**(백테스트로 검증된 주기) — 매일 매매가 없는 게 정상입니다.

## 1. 처음/재가동 시 해야 할 일 (체크리스트)

1. **crontab 등록** (WSL 터미널):
   ```bash
   crontab -e   # 아래 5줄 등록 (python3 금지 — pandas 없음)
   ```
   ```cron
   40 8   * * 1-5 cd ~/koreainvest_autotrade && /home/deepwonwoo/miniconda3/bin/python main.py collect >> logs/cron.log 2>&1
   5 9    * * 1-5 cd ~/koreainvest_autotrade && /home/deepwonwoo/miniconda3/bin/python main.py live  --i-understand-real-orders >> logs/cron.log 2>&1
   */30 9-15 * * 1-5 cd ~/koreainvest_autotrade && /home/deepwonwoo/miniconda3/bin/python main.py guard --i-understand-real-orders >> logs/cron.log 2>&1
   18 15 * * 1-5 cd ~/koreainvest_autotrade && /home/deepwonwoo/miniconda3/bin/python main.py guard --i-understand-real-orders >> logs/cron.log 2>&1
   40 15 * * 1-5 cd ~/koreainvest_autotrade && /home/deepwonwoo/miniconda3/bin/python main.py daily-report >> logs/cron.log 2>&1
   ```
   - 1번째(08:40 `collect`) = Cowork가 08:45에 읽을 시장 스냅샷을 **WSL이 미리 생성**(Cowork는 Windows라 python 실행 불가 → cron이 대신).
   - 4번째(15:18 `guard`) = 마감 직전 방어(*/30의 15:00~15:20 빈틈 메움).
   - 확인: `crontab -l`, `service cron status`(active), `date`(KST).
2. **Cowork 스케줄 작업(파일 기반 v7)** — Claude Desktop → Cowork → 예정됨 → 새 작업. ⚠️ **Cowork는 bash/python 실행이 안 됨**(Windows+WSL UNC) → 프롬프트가 **파일 읽기/쓰기+웹검색만** 쓰도록 v7로 교체됨. 작업폴더=`\\wsl.localhost\ubuntu-22.04\home\deepwonwoo\koreainvest_autotrade`, 모드=실행, 모델=Sonnet 4.6, 절전모드 방지 ON.
   - **장전**: 빈도 **평일 08:45**, 프롬프트=[scripts/cowork_morning.md](../scripts/cowork_morning.md) **v7**.
   - **장중 방어**: **"설명서"(수동)는 자동 실행 안 됨 → 쓰지 말 것.** **평일 고정시각 2~3개 작업**(예: 10:30 / 12:30 / 14:00)으로 각각 등록, 프롬프트=[scripts/cowork_intraday.md](../scripts/cowork_intraday.md) **v7**. (30분 cron guard가 실제 방어 바닥이라 2~3회로 충분.)
   - **마감 리포트**: 빈도 **평일 15:40**, 프롬프트=[scripts/cowork_report.md](../scripts/cowork_report.md) **v7**.
3. **장중 PC·WSL 켜두기**(09:00~15:30). 재부팅 후엔 `sudo service cron start` 확인.
4. 끝. 나머지는 자동.

## 2. 매일 1분 점검

```bash
cd ~/koreainvest_autotrade
/home/deepwonwoo/miniconda3/bin/python main.py brief   # AI 판단 복기 + 보유 손익
tail -20 logs/cron.log                                  # 오늘 실행·에러 확인
```
- 대시보드: `python dashboard/app.py` → `http://<PC IP>:5000`
- **비상 정지**: `touch state/HALT` (모든 주문 차단) / 해제 `rm state/HALT`

## 3. 명령어 레퍼런스

| 명령 | 하는 일 | 실주문 |
|------|---------|--------|
| `status` | 계좌·레짐·오늘 계획 | ❌ |
| `brief` | AI 자가복기 리포트(최근 결정+성과+보유) | ❌ |
| `review` | 누적 실현손익·승률·AI효과 | ❌ |
| `collect` / `decide` | AI용 스냅샷 생성 / AI 의견 기록 | ❌ |
| `dryrun` / `guard`(무플래그) | 종이거래 연습 — **state/paper·journal/paper에 격리**(실데이터 오염 0) | ❌ |
| `paper-run --all` | 모의 액티브 슬리브 실행(실험) — **state/paper·journal/paper에 격리** | ❌ |
| `compare` | 실돈 vs 액티브 슬리브 vs KODEX200 성과 비교표 | ❌ |
| `collect --intraday` | 장중 경량 방어 스냅샷 갱신 | ❌ |
| `decide --intent defensive --checkpoint intraday-11h` | 장중 방어 결정 기록(+판단 로그) | ❌ |
| `daily-report` | 결정론적 일일 리포트 생성(파일+Discord) | ❌ |
| `ai-score` | AI 방어/공격 빈도·평균노출·방어 선제성 관측 | ❌ |
| `backtest [YYYYMMDD]` | 과거 검증 리포트 | ❌ |
| `live --i-understand-real-orders` | 아침 풀패스(게이팅 적용) | ✅ |
| `guard --i-understand-real-orders` | 장중 손절+AI방어매도 | ✅ |

## 4. 매수·매도 로직 (현행, 전부 백테스트 검증)

- **매수(20거래일마다)**: 추세 적격(종가>MA20·MA60, 120일 모멘텀>0) 상위 종목을 자본에 맞춰 2~5종 정수주. 레짐·AI 노출 반영, 섹터 60% 상한.
- **매도(상시)**: ① 트레일링 −10%(고점대비, 시장가 체결) ② 고정손절 −20% ③ 레짐 RISK-OFF/AI 노출0 → 전량청산 ④ AI 노출↓ → 장중 비례 방어매도 ⑤ 일일 −3% 매수중단 / MDD −12% 서킷.
- 검증치(2020+, 폭락 포함): **CAGR 28.6% / MDD −20.5% / Sharpe 1.53** vs KODEX200 보유 28.1%/−34.6%/1.13. 리밸런스 10/15/30일·크래시방어 레이어·매일추세이탈매도는 모두 백테스트로 기각됨.

## 5. 학습 데이터 (이후 알고리즘 개선용 — 자동 축적)

| 파일 | 내용 |
|------|------|
| `journal/trades.csv` | 모든 체결(모드·사유 포함) |
| `journal/daily.jsonl` | 매 실행 스냅샷: 평가액·보유(평단/손익)·**계획주문·스킵사유**·baseline vs AI목표·리밸런스 여부 |
| `journal/decisions.jsonl` | AI 결정 이력(노출·틸트·veto·근거) |
| `journal/ai_notes/*.md` | **AI의 전체 분석**(판단 논리·대안·복기·불확실성) — Cowork v6가 매일 저장 |
| `journal/snapshots.jsonl` | 시장 입력(레짐 등) 이력 |
| `journal/paper/`, `state/paper/` | 종이거래 전용(실데이터와 격리) |

분석 진입점: `review`(성과·AI효과), `brief`(최근 복기). AI효과 측정 = daily.jsonl의 `baseline_targets` vs `final_targets`.

- **병행 실험(paper)**: `paper-run`이 액티브 전략을 모의로 돌려 `journal/paper/<슬리브>/`에 기록. 실돈과 완전 격리, 실주문 0. `compare`로 매일 실돈·슬리브·KODEX200을 비교.

## 6. 현실적 기대치 (중요)

- **자본이 1순위 레버(2020+ 백테스트, Sharpe)**: 100만 0.97(벤치 1.18 미달) → **200만 1.35(벤치 우위)** → 500만 1.49. **200만부터 벤치마크를 이깁니다.** 100만은 인프라 검증 단계.
- **빠른 매매·저렴한 유니버스는 100~500만에서 모두 더 나빴습니다**(빠를수록 마찰·휩쏘로 손해). → 검증된 저회전 big20 유지가 정답. "오늘도 주문 없음"이 정상.
- **"다이나믹"은 매매 빈도가 아니라 매일 AI 판단·방어·리포트로 구현**됩니다(이게 데이터가 허락하는 최선).
- 추가 수익을 원하면 **500만 증액**이 어떤 코드 수정보다 효과적(검증됨). `dryrun`이 500만 그림자를 미리 보여줍니다.
