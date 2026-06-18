# Cowork 마감 일일 리포트 (장 마감 후, 예: 15:40)

장 마감 후 하루를 복기하는 **서술형 일일 리포트**를 작성한다.

## 할 일
1. 결정론적 리포트를 먼저 생성:
   `python main.py daily-report`
   (사실 컴파일 → journal/reports/<오늘>.md + Discord)
2. 다음 파일들을 읽는다:
   - `journal/reports/<오늘>.md` (오늘의 사실)
   - `journal/decisions.jsonl` (오늘 내가 한 AI 판단들)
   - `journal/daily.jsonl`, `journal/paper/*/daily.jsonl` (실돈·슬리브 성과)
3. **서술형 분석을 `journal/ai_notes/<오늘>.md` 에 append** 한다:
   - 오늘 시장 해석(무슨 일이 있었나)
   - 시스템이 한 일(매수/방어/무동작)과 그 적절성
   - **내 판단 자가복기**: 장중 방어 결정이 맞았나/과했나/늦었나
   - 액티브 슬리브 vs 실돈 vs KODEX200 (`python main.py compare`)
   - 내일 관전포인트 · 오늘 배운 점
4. 핵심 3~5줄 요약을 Discord 로 전송(선택).

## 원칙
- 숫자(daily-report)는 결정론이 만든다. 너는 **의미·교훈·내일 대비**를 더한다.
- 이 노트는 향후 알고리즘 개선의 학습 코퍼스다 — 솔직한 자가복기가 가치.
