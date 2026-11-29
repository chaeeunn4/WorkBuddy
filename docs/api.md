# API (app/api)

FastAPI. 서버는 대화도 계산 입력값도 저장하지 않습니다. 사용자 메시지와 값은 로그에 남기지 않습니다(오류 로그도 경로와 오류 종류만).

## 실행

```powershell
pip install -e ".[dev]"            # fastapi, uvicorn 추가됨
python -m app.api --reload         # http://127.0.0.1:8000/api/docs 에서 직접 호출해 볼 수 있음
```

첫 요청 때 검색 색인을 읽어서 첫 응답만 조금 느립니다. 웹을 다른 포트에서 따로 띄우면 `.env`에 `CORS_ORIGINS=http://localhost:5500` 처럼 적습니다. `web/` 폴더가 생기면 같은 주소(`/`)에서 화면을 엽니다.

## 엔드포인트

`POST /api/chat` `{"message": "...", "slots": {...}?, "route": "CALC" | "LABOR_QA" | "FINANCE_QA"?}`

| kind | 언제 | 주요 필드 |
| --- | --- | --- |
| `answer` | 근로·금융 답변 | `text`(본문, [n] 인용), `sources`(n, label, title, text, korean, as_of), `cited`, `low_evidence`, `sources_note` |
| `choices` | 라우터가 확신하지 못함 | `text`, `options`([{route, label}]), `note`(상담처). 사용자가 고르면 같은 메시지에 `route`를 붙여 다시 보냄 |
| `confirm` | 계산 질문 | `text`(확인 안내), `slots`, `form`(fields 11개 + 업종 선택지). 계산은 아직 안 함 |
| `out` | 범위 밖 | `text`(상담처 안내) |

`POST /api/calc` `{"slots": {...}, "form": {"hourly_wage": 10320, ...}}` → `kind: "calc"`, `text`(조건표 설명), `slots`(form 값이 '확인됨'), `result`(decision: calculated | not_eligible | check_needed | ask, amount, missing_fields, condition_ids ...)

오류는 `503 {"error": "<고정 문장>"}`, 입력 형식 오류(빈 메시지, 1000자 초과, 모르는 route)는 `422`.

## 세션 상태 (브라우저가 할 일)

1. `slots`는 응답에 올 때마다 sessionStorage에 덮어쓴다 (탭을 닫으면 사라짐)
2. 다음 `/api/chat`, `/api/calc` 요청에 그대로 붙여 보낸다
3. 서버는 받은 슬롯을 다시 검사한다 (모르는 항목·상태는 버림). 확인됨 값만 계산기에 들어간다

## 후속 질문 (history)

`/api/chat`에 `history: [{"role": "user"|"bot", "text": "..."}]`(최근 최대 12개, 브라우저가 sessionStorage에서 만듦)를 보내면,
서버가 `app/answer/condense.py`로 질문을 혼자 읽혀도 뜻이 통하게 바꿔 쓴 뒤(gpt-6-luna, 기록이 있을 때만 1회) 라우터·검색·답변에 씁니다.

- 바뀌었으면 응답에 `understood_as`가 오고, 화면은 사용자 말풍선 아래 "Understood as: …"로 보여 줍니다
- 계산 값 추출은 바꿔 쓴 질문이 아니라 사용자가 이번에 쓴 문장에서만 합니다 (앞 대화의 값은 이미 slots에 있음)
- 실패하면 원래 문장으로 계속 진행합니다. 서버는 기록을 저장하지 않습니다
