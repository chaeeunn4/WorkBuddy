# 계산 경로 (app/calc)

메시지 → LLM 값 추출 → 슬롯(추출됨 / 확인됨) → 계산기(`app.rules`) → 템플릿 설명.
설계와 합격 기준은 Claude Docs「계산 경로 평가서 (입력값 추출)」.

- 추출 모델: `gpt-6-luna` (`.env`의 `EXTRACT_MODEL`로 바꿀 수 있음), 추출 프롬프트 v1 (`app/calc/extract.py`)
- 문장에 없는 값은 null. 하루 시간 × 주 일수는 코드가 곱한다
- 추출한 값은 '추출됨'. 확인 화면에서 사용자가 낸 값만 '확인됨'이 되고, 확인됨 값만 계산기에 들어간다
- 슬롯은 서버에 저장하지 않는다. 브라우저가 sessionStorage에 들고 요청마다 보낸다 (서버는 받은 슬롯을 다시 검사)
- 결과 글은 `conditions.json` 템플릿과 `data/reference/calc_phrases.json`(검수 전, `reviewed_by` 비어 있음)으로만 만든다

## 명령

```powershell
python -m app.calc ping                          # 예시 문장 하나로 추출 형식 확인
python -m app.calc extract "I work 40 hours a week at a factory"
python -m app.calc eval --set dev                # X 세트 개발 8문항
python -m app.calc eval --set test               # X 세트 평가 12문항 (프롬프트 확정 뒤 한 번)
python -m app.calc demo "8 hours a day, 5 days a week, factory, 10,320 won, never absent"
python -m app.answer ask "How much weekly holiday pay do I get? I work 40 hours a week."
```

결과는 `data/eval/results/calc-extract-<set>-<시각>.json/.md`.

## 파이프라인 (웹앱이 부를 함수)

```python
reply = pipeline.ask(message, slots)        # CALC이면 kind="confirm", reply.slots / reply.form
reply = pipeline.calculate(slots, form)     # 확인 제출 → kind="calc", reply.text / reply.calc
```
