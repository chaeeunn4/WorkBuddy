# 웹 화면 (web/)

피그마 "WorkBuddy Web" 디자인을 그대로 옮긴 HTML/CSS/JS. 빌드 도구 없음. FastAPI가 같은 주소(`/`)에서 연다.

```powershell
python -m app.api --demo --reload   # LLM 없이 화면 확인 (크레딧 0). http://127.0.0.1:8000
python -m app.api --reload          # 실제 라우터·검색·답변·추출
```

데모 모드 메시지 예: `Can I get weekly holiday pay?`(답변), `8 hours a day, 5 days a week, factory, 10320 won. How much?`(계산),
`My boss gave me less money`(선택지), `Is there a fee to close my account?`(근거 부족), `Can I sue my boss?`(범위 밖), `error`(오류).

| 파일 | 내용 |
| --- | --- |
| `index.html` | 틀: PC 사이드바, 대화, PC 출처 패널, 휴대폰 출처 시트, 새 대화 확인 창 |
| `styles.css` | 피그마 변수와 같은 색. 휴대폰 우선, 1024px 이상에서 3단 |
| `app.js` | 대화·계산 흐름, 출처 표시, sessionStorage 저장 |
| `strings.js` | 화면 고정 문구 (검수 대상, `REVIEWED`) |

- 대화와 계산 입력값은 이 탭의 sessionStorage에만 있습니다. 탭을 닫거나 New chat을 누르면 지워지고, 서버에는 남지 않습니다
- 사용자 글은 모두 textContent로 넣어 HTML로 해석하지 않습니다
- 답변·계산 설명 문장은 서버(answer_phrases, calc_phrases, conditions.json)가 보내고, 화면 틀 문구만 strings.js에 있습니다
