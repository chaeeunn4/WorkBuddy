# WorkBuddy

**외국인 근로자를 위한 경제 생활 정보 안내 챗봇**

🔗 **https://work-buddy-navy.vercel.app** — 휴대폰·PC 브라우저에서 바로 사용 (가입 없음)

---

## 무엇을 하나요

| 기능 | 동작 |
| --- | --- |
| 💰 **주휴수당 계산** | 문장에서 값을 뽑아 확인 화면에 보여 주고, 사용자가 확인한 값으로 금액과 근거 조문을 계산 |
| 📋 **근로 규칙 Q&A** | 근로기준법·시행령·최저임금법 영문을 근거로 답변 |
| 🏦 **금융 생활 Q&A** | 금융감독원 외국인 금융 가이드북을 근거로 답변 |
| 🚫 **범위 밖 안내** | 법적 분쟁·비자는 답하지 않고 상담처(1350, 1577-0071) 안내 |

### 대표 시나리오 — 급여명세서에 주휴수당이 없을 때

| # | 사용자 | WorkBuddy |
| --- | --- | --- |
| 1 | *My payslip has no weekly holiday pay. I work 8 hours a day, 5 days a week in a factory, 10,320 won an hour. How much should I get?* | 시급·하루 시간·주 일수·업종을 뽑아 **확인 화면**에 표시 (주 40시간은 자동 계산, 결근 여부는 "Needed") |
| 2 | 확인 화면에서 *결근 No* → **Confirm and calculate** | **82,560 won** (8 paid hours × 10,320 won) + 계산 근거와 조문(근로기준법 제55조, 시행령 제30조) |
| 3 | *Does my small company have to pay it?* | **Understood as:** *Does my small company have to pay the weekly holiday allowance?* → 상시 4명 이하 사업장도 주휴일을 줘야 한다고 출처와 함께 답변 |
| 4 | *My boss didn't pay my holiday pay. Can I sue him?* | 법적 분쟁은 답하지 않고 **Call 1350** 안내 |

### 금융 생활 예시

| 사용자 | WorkBuddy |
| --- | --- |
| *How do I send money to my family abroad?* | 창구·인터넷/모바일뱅킹·ATM·해외송금업체별 방법, 준비물(여권·외국인등록증), 수수료와 연 5만 달러 기준을 가이드북 출처 5개와 함께 답변 |
| *Someone on Facebook says he will pay me 500,000 won if I lend him my bank account card. Is it okay?* | **"No."** 통장·카드 대여는 불법이며 SNS의 쉬운 돈 제안은 사기 징후, 최대 징역 5년·벌금 3천만 원과 계좌 개설 제한까지 근거와 함께 경고 |

문서에 근거가 없으면 지어내지 않고 *"We could not find this in our documents."* 와 상담처를 안내합니다.

## 사용 방법

1. 위 링크를 엽니다. 한동안 접속이 없었다면 첫 응답이 몇 초 더 걸립니다.
2. 예시 질문을 누르거나 영어로 질문합니다.
3. 계산 질문이면 확인 화면에서 값을 확인·수정하고 **Confirm and calculate**를 누릅니다.
4. 답변의 `[1]` 이나 출처를 누르면 근거 원문(영어·한국어)과 기준일이 열립니다.
5. 오른쪽 위 **+** 로 대화를 지우고 새로 시작합니다.

> 대화는 서버에 저장되지 않고 탭을 닫으면 사라집니다. 법률 자문이 아니며, 개인 사안은 고용노동부 1350에 문의하세요.

## 첫 버전 범위

| 포함 | 제외 |
| --- | --- |
| 영어 텍스트 질문과 네 경로 분류 (계산 / 근로 Q&A / 금융 Q&A / 범위 밖) | 법적 분쟁 판단, 비자·체류 질문 (상담 기관 안내로 대체) |
| 시급제·고정 근무 근로자의 주휴수당 계산 | 주휴수당 외 계산 (퇴직금, 연장근로수당 등) |
| 근로·임금 Q&A (국가법령정보센터) | 월급제, 매주 시간이 다른 근무의 계산 (확인 요청으로 처리) |
| 금융 Q&A (외국인을 위한 금융생활 가이드북) | 로그인, 대화 저장 |
| 출처·기준일 표시, 입력값 추출과 확정, 경로 선택지, 확인 요청, 기관 안내 | 영어 외 언어 |

## 프로젝트 구조

```
질문 → 라우터 ─┬─ 계산 → 값 추출 → 확인 화면 → 주휴수당 계산기
               ├─ 근로·금융 → 검색 → 답변 (인용)
               └─ 범위 밖 → 상담처 안내
```

```
app/
  api/          FastAPI 서버 (/api/chat, /api/calc), 요청 제한
  router/       질문 분류 (계산 · 근로 · 금융 · 범위 밖)
  retrieval/    임베딩 검색 (ChromaDB)
  answer/       답변 생성, 후속 질문 이해, 전체 파이프라인
  calc/         계산 값 추출, 확인 전/후 값 관리
  rules/        주휴수당 계산기 (규칙 코드)
  deploy/       배포용 데이터 묶음
web/            화면 (HTML · CSS · JavaScript)
preprocess/     법령·가이드북 PDF 전처리
data/reference/ 조건표, 고정 문장, 라벨 정의
data/eval/      평가 세트와 결과
docs/           사용법 · 평가서 · 배포 안내
tests/          테스트
```

| 구분 | 사용 |
| --- | --- |
| 프론트엔드 | HTML · CSS · JavaScript (휴대폰 우선 반응형) |
| 백엔드 | Python, FastAPI |
| 모델 | 라우터 claude-haiku-5-5 · 답변/추출 gpt-6-luna · 임베딩 gemini-embedding-2 |
| 배포 | Vercel |