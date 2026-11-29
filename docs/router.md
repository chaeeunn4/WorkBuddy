# 라우터

입력이 들어올 때마다 **지금 질문 하나만** 보고 경로 4개 중 하나와 확신도를 냅니다. 평가 기준은 「라우터 평가서」(Claude Docs)입니다.

| 경로 | 다음 단계 |
| --- | --- |
| `CALC` | 주휴수당 계산 (값 추출·확인은 웹앱 단계) |
| `LABOR_QA` | 근로 Q&A (검색 + 답변). 자격만 묻는 질문도 여기로 와서, 답변 끝에 계산 입력을 안내 |
| `FINANCE_QA` | 금융 Q&A (검색 + 답변) |
| `OUT_OF_SCOPE` | 범위 밖 안내 (1350, 1577-0071) |

범위 밖 판단은 라우터만 합니다. 검색 단계에는 거절이 없습니다.

**선정 모델: `claude-haiku-5-5`, τ 0.7** (2026-11-29). 결과와 한계는 `docs/evaluation/router.md`를 봅니다.

## 구성

| 파일 | 역할 |
| --- | --- |
| `data/reference/router_labels.json` | 라벨 정의. 결정 모델의 criteria와 채팅 LLM 프롬프트에 같은 문장을 넣음 |
| `app/router/client.py` | 게이트웨이 호출. 결정 모델 `/decisions/`, 채팅 LLM `/chat/completions/` → 같은 `RouteResult` |
| `app/router/policy.py` | 결과 → 동작 (`route` / `out` / `choices`) |
| `app/router/evaluate.py` | 지표, τ 선택, 결과 저장 |
| `data/eval/router_test.jsonl` | 평가 세트 100개 (검수 완료, 커밋으로 고정) |
| `data/eval/router_dev.jsonl` | 개발 세트 20개 (라벨 설명·τ 조정용, 평가 세트와 겹치지 않음) |

**정책**: 1순위가 범위 밖이면 확신도와 상관없이 범위 밖. 범위 안이면 확신도 ≥ τ일 때 바로 진행하고, 아니면(실패·refusal 포함) 계산·근로·금융을 확률 순으로 보여 줍니다.

## 실행

```powershell
pip install -e ".[router]"

python -m app.router ping --model jev-1.14.0                 # 요청·응답 형식 확인 (응답 원문 일부 출력)
python -m app.router ping --model gpt-6-luna-decisions       # jev 형식(state)을 거절해 자동으로 openai 형식 사용
python -m app.router ping --model gpt-5.4-mini
python -m app.router classify "Do I get weekly holiday pay?" --model jev-1.14.0

# 1) 개발 세트: 후보마다 τ를 정해 data/eval/results/router-tau.json에 저장
python -m app.router eval --set dev --models jev-1.14.0,jev-1.13.0,gpt-6-luna-decisions,gpt-5.4-mini,claude-haiku-5-5
# 2) 평가 세트: 저장된 τ로 한 번만
python -m app.router eval --set test --models jev-1.14.0,jev-1.13.0,gpt-6-luna-decisions,gpt-5.4-mini,claude-haiku-5-5
# 저장된 dev 결과로 τ만 다시 계산 (호출 없음)
python -m app.router tune data/eval/results/router-dev-<시각>.json
```

결과는 `data/eval/results/router-<세트>-<시각>.json`(질문별 3번의 결과 전체)과 `.md`(비교표, 혼동표, 틀린 질문)로 남습니다.

선택 `.env` 항목 (생략하면 기본값):

```
DECISIONS_PATH=/decisions/
DECISIONS_FORMAT=auto       # auto | jev | openai (auto: jev로 보내고 'state'를 거절하는 모델은 openai 형식으로)
CHAT_PATH=/chat/completions/
ROUTER_RPM=100              # 분당 요청 상한 (게이트웨이 한도 120/분, 모든 스레드 합계)
```

게이트웨이는 키당 분당 120회로 제한합니다. 클라이언트가 분당 100회로 간격을 두고, 429가 오면 `Retry-After`만큼(없으면 2·4·8…초, 최대 30초) 기다려 6번까지 다시 보냅니다. 질의당 ms는 성공한 요청 한 번의 시간이며 대기는 포함하지 않습니다.

## 지표 계산 방법

- 같은 질문을 3번 부르고, 가장 많이 나온 라벨(동률이면 먼저 나온 것)을 대표 라벨로 씁니다.
- 1순위 지표는 대표 라벨로 계산합니다. 호출 실패·refusal은 맞힌 것으로 치지 않고 `실패` 열에 따로 셉니다(보수적).
- τ는 개발 세트의 모든 실행 결과에서, 범위 안으로 바로 진행했는데 틀린 결과가 하나도 없게 하는 가장 낮은 값입니다. 바로 틀린 결과를 막을 수 없으면 1.01(항상 선택지)이 됩니다.
- τ 하한은 0.7입니다. 개발 세트에서 틀린 결과가 없어 계산값이 0이 나와도 0.7을 씁니다. 챗봇 플랫폼의 폴백 기본값(0.3~0.4)은 수십 개 의도 중 "맞는 의도가 없음"을 가르는 값이라 경로가 4개뿐인 이 라우터에는 낮고, 확신도 0.7 미만이면 사용자에게 고르게 하는 쪽이 오분류 비용(계산 ↔ Q&A 흐름이 틀어짐)보다 싸다고 봤습니다.
- 평가 세트를 본 뒤에는 라벨 정의를 고치지 않습니다. 고치면 `version`을 올리고 개발 세트부터 다시 돌립니다.

질문 원문은 평가 질문만 결과 파일에 남습니다. 실제 사용자 입력은 기록하지 않습니다.
