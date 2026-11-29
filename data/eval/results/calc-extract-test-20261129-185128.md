# 계산 경로 값 추출 평가 (test)

- 문항 12개, 문항 파일 sha 93a2730465ba, 추출 프롬프트 v1
- 실행 2026-11-29 18:51:15

| 모델 | 항목 정확도 | 오채움 | 누락 | 완전 정답 | 형식 오류 | 응답 중앙 / p90 | 토큰 입력 / 출력 | 합격 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| gpt-6-luna | 100.0% | 0 | 0 | 12/12 | 0 | 2020 / 2245 ms | 7955 / 1338 | O |

## gpt-6-luna

- 오채움: 없음
- 누락: 없음
- 주 시간 불일치(말한 주 시간 ≠ 하루 × 일수): 없음

| # | 유형 | 상태 | 추출 값 | 틀린 항목 |
| --- | --- | --- | --- | --- |
| X01 | all | ok | hourly_wage=10320, weekly_hours=40, industry=manufacturing, absent_this_week=False |  |
| X02 | all | ok | hourly_wage=10320, weekly_hours=35, industry=service, absent_this_week=False |  |
| X03 | all | ok | hourly_wage=10320, weekly_hours=20, industry=construction, absent_this_week=True |  |
| X05 | all | ok | hourly_wage=10500, weekly_hours=40, industry=livestock, absent_this_week=False |  |
| X08 | all | ok | hourly_wage=10320, weekly_hours=45, industry=manufacturing, absent_this_week=False, small_workplace=True |  |
| X09 | calc | ok | hourly_wage=10320, hours_per_day=8, days_per_week=4, industry=manufacturing, absent_this_week=False, weekly_hours=32 |  |
| X10 | calc | ok | hourly_wage=10500, hours_per_day=8, days_per_week=5, industry=construction, absent_this_week=True, weekly_hours=40 |  |
| X13 | missing | ok | weekly_hours=40 |  |
| X14 | missing | ok | hourly_wage=10320, industry=manufacturing |  |
| X15 | missing | ok | weekly_hours=20, absent_this_week=True |  |
| X17 | trap | ok | weekly_hours=40, industry=manufacturing, monthly_salary=True |  |
| X18 | trap | ok | hourly_wage=10320, weekly_hours=40, industry=manufacturing |  |
