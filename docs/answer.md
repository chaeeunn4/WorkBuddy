# 답변 생성

근로·금융 Q&A의 답변을 만듭니다. 평가 기준은 「답변 생성 평가서」(Claude Docs)입니다.

```
질문 → 라우터(claude-haiku-5-5, τ 0.7)
  └ LABOR_QA / FINANCE_QA → 검색(상위 5 + see_also) → 번호 붙인 출처 → 답변 LLM(JSON) → 고정 문장 붙이기
```

| 파일 | 역할 |
| --- | --- |
| `app/answer/sources.py` | 검색 결과 → 출처 목록 `[n]` (표시 이름, 영어 본문, 한국어 원문, 기준일). 웹 옆 패널에 그대로 씀 |
| `app/answer/prompt.py` | 시스템 프롬프트 v1과 용어집. 개발 세트로만 다듬음 |
| `app/answer/generate.py` | 모델 JSON 해석, 인용 번호 검증, 근거 부족 판정, 고정 문장 붙이기 |
| `app/answer/judge.py` | LLM 판정 (루브릭 5항목, 다른 회사 모델 2개) |
| `app/answer/evaluate.py` | 근거 고정, θ 계산, 자동 검사, 판정 집계, 사람 블라인드 채점표 |
| `app/answer/pipeline.py` | 라우터 → 검색 → 답변 전체 (웹앱이 부를 함수) |
| `data/reference/answer_phrases.json` | 고정 문장 (근거 부족, 상담처, 자격 안내, 범위 밖). 사람 검수 대상 |
| `data/eval/answer_test.jsonl`, `answer_dev.jsonl` | 평가 30 / 개발 10 (검수 완료, 커밋으로 고정) |

**모델 출력 (JSON)**: `answer`(본문, 문장마다 `[n]`), `citations`, `evidence`(sufficient/insufficient), `general_info`(근거 부족일 때만, 숫자·날짜·위법 판단 없이), `eligibility_question`.

**근거 부족**: 검색 상위 1개 유사도 < θ 또는 모델이 insufficient. 근거 부족이면 "We could not find this in our documents…" 고정 문장 + 일반 정보 + 상담처(근로 1350, 금융 1332)를 붙입니다. 자격 질문이면 금액 입력 안내를 붙입니다.

## 실행

```powershell
python -m app.answer contexts                       # 40개 질문의 근거를 고정 (임베딩 호출 40회)
python -m app.answer theta                          # θ 계산 → data/eval/answer_theta.json
python -m app.answer ping --model claude-haiku-5-5  # 답변 형식 확인

# 1단계: 개발 세트, 6개 모델 + 판정
python -m app.answer run --set dev --models claude-haiku-5-5,claude-sonnet-5-5,gpt-6-luna,gpt-6.2-sol,gemini-4-hydrogen,gemini-4-argon --judges claude-sonnet-5-5,gpt-6.2-sol,gemini-4-argon
python -m app.answer sheet data/eval/results/answer-dev-<시각>.json --models A,B   # 판정 검증용 사람 채점표

# 2단계: 평가 세트, 남은 후보만
python -m app.answer run --set test --models A,B,C --judges claude-sonnet-5-5,gpt-6.2-sol,gemini-4-argon
python -m app.answer sheet data/eval/results/answer-test-<시각>.json
python -m app.answer human <key.json> <채점자1.csv> <채점자2.csv>

python -m app.answer ask "Do I get weekly holiday pay at a 4-person company?" --model <답변 모델>
```

- 채점표 CSV에는 모델 이름이 없습니다. `.key.json`(답변 ID → 모델)은 채점이 끝날 때까지 열지 않습니다.
- 판정 모델은 답변 모델과 회사가 다른 것만 2개 골라 씁니다.
- 결과는 `data/eval/results/answer-<세트>-<시각>.json/.md`에 남습니다. 사용자 입력은 기록하지 않습니다.
