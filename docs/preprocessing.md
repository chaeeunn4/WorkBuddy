# PDF 전처리

원본 PDF → 문서(조문·섹션·정리 문장) → 청크(release) → (다음 단계) 벡터 DB. 원본은 고치지 않고, 뒤 단계는 원본에서 언제든 다시 만든다.

## 자료 구분 (`data/reference/corpus.json`)

| source | 자료 | 역할 |
| --- | --- | --- |
| `lsa_en` | 근로기준법 영문 | 검색 대상 (한국어 `lsa_ko`와 대조) |
| `lsa_decree_en` | 근로기준법 시행령 영문 | 검색 대상 (한국어 `lsa_decree_ko`와 대조) |
| `mwa_en` | 최저임금법 영문 | 검색 대상 (한국어 원문 없음 → `unverified`) |
| `fwa_en` | 외국인근로자의 고용 등에 관한 법률 영문 | 검색 대상 (보험·정산·차별 금지 등. 체류·사업장 변경은 `stay_permit`으로 막음) |
| `lsa_ko`, `lsa_decree_ko` | 한국어 원문 | 근거·검증용 |
| `wage_notice_2026`, `wage_notice_2027` | 최저임금 고시 | 근거·검증용 (`rates.json` 대조) |
| `annex_1`, `annex_2` | 시행령 별표 1·2 | 근거·검증용. 필요한 내용만 사람이 확인한 영어 문장(`curated_notes.json`)으로 검색 대상에 넣음 |
| `guidebook` | 금융 가이드북 | 검색 대상 (영어 본문 + 한국어 짝) |

범위 판단은 전처리에서 하지 않는다. 조문을 모두 넣고 `topic`(`statute_topics.json`)과 `status`만 붙인다.
topic 우선순위는 조(`articles`) > 조 범위(`ranges`) > 장(`chapters`) > `default`. 장 구분이 없는 시행령은 모법 장에 맞춰
조 범위로 묶는다(예: 제2~6조 평균·통상임금 → `wages`, 제28~34조 → `working_hours`).

검색은 topic으로 거르지도, 거절하지도 않는다. 범위 밖 판단은 라우터만 한다. 문서 주제는 질문의 의도가 아니라 단어가 비슷한지를
따라가서, 검색 결과로 거절하면 범위 안 질문을 막을 수 있기 때문이다(임베딩 평가의 R19: 임금 체불 질문에 산재·해고 조문이 상위).
topic은 평가 집계와, 나중에 필요하면 분야 가산점에 쓴다.

## 조문 status

| status | 뜻 | 답변 방식 (`scope_policy.json`) |
| --- | --- | --- |
| `ok` | 영문 = 한국어 현행 | 영문 조문 |
| `amended_pending` | 시행 예정 개정 있음 (전체 또는 일부 항·호) | 영문 조문 + "시행일부터 바뀜" |
| `stale` | 영문판 시행일 이후 한국어 개정 | 한국어 현행 원문 + 명시 |
| `unverified` | 대조할 한국어 원문 없음 | 영문 조문 + 기준일 |
| `unmatched` | 한국어에 같은 번호 없음 | 제외 (사람 확인) |
| `deleted` | 삭제 조문 | 제외 |

한국어 PDF는 시행 예정 조문을 현행 조문 뒤에 한 번 더 싣고 `[시행일: YYYY. M. D.] 제N조`를 붙인다.
같은 번호가 두 번 나오면 두 번째가 시행 예정 판이고, `제116조제1항제2호`처럼 일부만 가리키면 현행 판 안의 일부 시행 예정이다.

## 실행

```powershell
pip install -e ".[dev]"

python -m preprocess register lsa_en "C:\경로\LABOR_STANDARDS_ACT.pdf"
python -m preprocess register lsa_ko "C:\경로\근로기준법(법률)(제21533호)(20261008).pdf"
python -m preprocess register lsa_decree_en "C:\경로\ENFORCEMENT_DECREE_OF_THE_LABOR_STANDARDS_ACT.pdf"
python -m preprocess register lsa_decree_ko "C:\경로\근로기준법 시행령(...)(20251023).pdf"
python -m preprocess register mwa_en "C:\경로\MINIMUM_WAGE_ACT.pdf"
python -m preprocess register fwa_en "C:\경로\ACT_ON_THE_EMPLOYMENT_OF_FOREIGN_WORKERS.pdf"
python -m preprocess register wage_notice_2026 "C:\경로\2026년 적용 최저임금 고시(...).pdf"
python -m preprocess register wage_notice_2027 "C:\경로\2027년 적용 최저임금 고시(...).pdf"

python -m preprocess status
python -m preprocess statutes          # → data/processed/statutes/ (documents.jsonl, report.md)
python -m preprocess check-rates       # 고시 ↔ rates.json
python -m preprocess check-rates --apply   # 일치하면 rates.json에 고시 번호와 verified 기록

python -m preprocess register guidebook "C:\경로\Financial guide book for foreigners in Korea_English.pdf"
python -m preprocess guidebook         # → data/processed/guidebook/ (documents.jsonl, report.md)

python -m preprocess register annex_1 "C:\경로\[별표 1] 상시 4명 이하의 근로자를 사용하는 사업 또는 사업장에 적용하는 법 규정(제7조 관련).pdf"
python -m preprocess register annex_2 "C:\경로\[별표 2] 단시간근로자의 근로조건 결정기준 등에 관한 사항(제9조제1항 관련).pdf"
python -m preprocess curated           # → data/processed/curated/ (documents.jsonl, report.md), 대조 실패 시 종료 코드 1

python -m preprocess chunks            # → data/processed/releases/<id>/ (점검 실패 시 종료 코드 1)
python -m preprocess promote           # 가장 최근 release를 CURRENT로 (ID를 주면 그 release, 되돌리기도 같은 명령)
python -m preprocess releases          # 목록, *가 CURRENT
```

법령이 개정되면 새 PDF를 같은 source로 `register`한 뒤 `statutes`를 다시 실행한다. 같은 파일은 다시 등록되지 않는다.

## 별표1·2 정리 문장

별표는 공식 영어판이 없다. PDF를 통째로 번역하지 않고, 주휴수당 계산과 근로 Q&A에 필요한
내용만 9문장으로 정리했다(`data/reference/curated_notes.json`, 비공식 번역).

| 별표 | 문장 | 뺀 것 |
| --- | --- | --- |
| 별표1 (상시 4명 이하) | 주휴(제55조제1항) 적용 / 서면 근로조건·임금 지급·휴게 적용 / 목록에 없는 제50·53·56·60조 미적용 | 여성·소년, 안전보건, 재해보상, 근로감독, 벌칙 |
| 별표2 (단시간근로자) | 1일 소정근로시간 계산 / 시간급 원칙·일급 통상임금 / 주휴 / 연차(시간 단위) / 서면 계약 / 초과근로는 합의 시에만 | 생리·출산휴가, 취업규칙, 기간제법 가산임금 세부 |

| 대조 (`checks`) | 내용 |
| --- | --- |
| `contains` | 원문에 이 구절이 있어야 함. 공백·줄바꿈은 무시(PDF의 "통상 근로\n자" 대응). 없으면 `source_ko` 전체로 대조 |
| `listed` / `not_listed` | 별표1 목록에 이 조가 있어야 / 없어야 함. `제A조부터 제B조까지` 범위를 펼쳐 비교 |
| 개정일 | 별표 머리 `<개정 YYYY. M. D.>`가 `annexes[*].revised`와 같아야 함 |

대조에 실패한 문장은 문서로 내보내지 않는다. 별표가 개정되면 새 PDF를 `register`하고 `curated`를 다시 돌려 확인한다.
문장을 사람이 확인하면 `reviewed_by`·`reviewed_at`을 채운다. 그 전에는 `status: unreviewed`(검색 제외),
채우면 `curated`(답변에 "비공식 번역" 표시).

## 금융 가이드북

영어·한국어가 한 쪽에 섞여 있고 레이아웃이 쪽마다 달라서, **글꼴로 언어를 나눈다**
(영어: MyriadPro·Univers·Helvetica, 한국어: SDGothic 계열, 쪽 번호 DINPro는 버림).

| 규칙 | 내용 |
| --- | --- |
| 섹션 지도 | 목차(6~11쪽)를 읽어 장·절·소절과 시작 쪽을 얻는다. 목차 머리글은 왼쪽 쪽에만 있어서 오른쪽 쪽은 형식으로 판별 |
| 문서 단위 | 소절 `(n)` 하나가 문서 하나 (`GUIDE:<장>-<절>-(<소절>)`). 목차에 없는 사례(`-cases`)·요약(`-wrapup`)은 별도 문서 |
| 제외 | 표지·목차, 장 시작~첫 절·절 시작~첫 소절 사이의 만화 도입부, 빈 쪽, 본문 중간의 연락처 표(전화번호 6개 이상이면서 100자당 1개 이상) |
| 부록 | References(161쪽~)는 `data/reference/guidebook_references.json` 규칙으로 따로 처리. 참고자료 2·3·4는 은행·카드사 하나당 문서 하나(`GUIDE:REF-<n>:<기관>`, `group: GUIDE:REF-<n>`, `status: unverified`), 참고자료 1(지점 목록)과 집필진·판권 쪽은 제외 |
| 연결 | 본문의 `Reference n`·`참고 자료 n`·`p.NNN`(부록 쪽)을 찾아 `see_also: ["GUIDE:REF-n"]`. 제외한 부록을 가리키면 `notes`에 안내 문장. 149쪽처럼 번호 없이 가리키는 곳은 `extra_links` 패턴 |
| 쪽 나누기 | 한 쪽에서 여러 소절이 시작하면 본문의 `(n)` 제목 줄에서 나눈다. 한국어도 같은 번호로 나눈다(원문 오타 `6)`도 인정) |
| 정리 | 세로 장 표시(`VI.` + 한 단어씩) 제거, 영어 줄 끝 하이픈 잇기, 장식 첫 글자 붙이기(`S cammers` → `Scammers`, `I am`은 유지), `① ①` → `①` |
| 제목 줄 | 글자 과반이 11pt 이상이거나 굵은 글꼴인 줄을 제목으로 보고 본문과 잇지 않는다. 모양(크기·굵기)이 같은 연속 줄만 한 제목으로 잇는다 |
| 그림 | 쪽 면적 3% 이상 이미지는 읽지 않고 `figures: [{page, count, source}]`만 남긴다. 그림 30% 이상·영어 400자 미만 쪽은 `report.md`에 직접 확인할 쪽으로 출력 |
| topic | `data/reference/guidebook_topics.json` (장 기본값 + 절 단위 예외) |

## see_also는 어떻게 쓰나 (검색 단계)

1. 질문으로 유사도 검색 → 본문 문서(예: `GUIDE:1-2-(3)` ATM 이용하기)가 뽑힌다.
2. 뽑힌 문서의 `see_also`(`GUIDE:REF-4`)와 `group`이 같은 문서를 **키로** 가져와 근거에 붙인다(유사도 검색 아님).
3. `status: unverified` 부록이 근거에 들어가면 답변에 "2022년 가이드북 기준, 은행에 확인" 문구를 붙인다(`scope_policy.json`의 status 규칙).
4. `notes`가 있으면 그 문장을 답변 안내로 쓴다. 사용자가 갖고 있지 않은 책의 쪽 번호("p.172 참조")는 답변에 쓰지 않는다.

## 청크와 release

| 출처 | 자르는 규칙 | 청크 앞 머리말 |
| --- | --- | --- |
| 법령 | 조문 = 청크. `max_chars`를 넘으면 항 → 줄(호) → 문장 → `;` 순서로 나눔 | `Labor Standards Act, Article 55 (Holidays)` |
| 가이드북 본문 | 줄(제목·소제목·문단)을 `target_chars`까지 모음. 제목 줄은 청크 끝에 남기지 않고 다음 내용과 함께 | `Financial Guidebook … > 장 > 절 > 소절` |
| 부록·별표 문장 | 문서 = 청크 | 부록 이름 / 별표 이름 + `(unofficial summary)` |

- 설정: `data/reference/chunking.json` (target 1,000자, max 1,400자). 겹치게(overlap) 자르지 않는다.
- `status: deleted`(내용 없음)만 빼고 모두 넣는다. 범위·상태에 따른 제외는 검색 단계(`scope_policy.json`)에서 한다.
- 청크 필드: `chunk_id`(`<doc_key>#<n>`), `corpus`, `part`/`parts`, `text`(머리말 포함), `pages`, `doc_key`, `topic`, `status`, `kind`,
  `as_of`, `law`/`article_no`, `group`/`see_also`, `answer_notes`(가이드북·별표의 안내 문장), `related_conditions`, `translation`.
- 한국어 짝은 청크에 넣지 않는다. release의 `documents.jsonl`에서 `doc_key`로 찾는다.

```
data/processed/releases/
  20261127-153000/   documents.jsonl  chunks.jsonl  manifest.json  report.md
  CURRENT            → 지금 쓰는 release id
```

- `chunks`는 새 release만 만들고 CURRENT는 건드리지 않는다. `manifest.json`에 입력 파일 해시, 설정, 개수, 점검 결과,
  직전 CURRENT와의 차이(added / removed / changed 청크)를 남긴다.
- 점검: doc_key 중복 없음, 청크 길이 ≤ max + header_allowance, see_also가 가리키는 group 존재, 모든 문서가 청크됨, 빈 청크 없음.
- `promote`는 점검 실패 release와 만든 뒤 바뀐 `chunks.jsonl`을 거부한다(`--force`로만 통과). CURRENT는 임시 파일을 쓴 뒤 바꿔치기한다.
- 법령이 개정되면: `register` → `statutes` → `chunks` → report의 차이 확인 → `promote`. 문제가 있으면 `promote <이전 id>`.

## 알려진 한계

- 한국어 PDF는 줄이 단어 중간에서 바뀌기도 해서, 이어 붙인 문장에 띄어쓰기가 하나 더 들어갈 수 있다(예: "통상 근로 자"). 한국어 원문은 검증·근거용이고 답변에는 출처 조문과 쪽을 함께 표시한다.
- 한국어 부칙은 파싱하지 않는다. 시행일은 조문 아래의 `[시행일: …]` 표기로만 판단한다.
- 가이드북 한국어 본문은 글자 단위로 줄이 바뀌므로 한글끼리 이어지는 줄은 공백 없이 붙인다. 실제 띄어쓰기 자리에서 줄이 바뀐 경우에는 붙어 버린다(예: "수있습니다"). 제목 줄은 이 규칙에서 빠진다.
- 가이드북 그림(주로 2022년 은행·공공 사이트 화면 캡처) 안의 글자는 읽지 않는다. 단계 설명은 그림 옆 글상자에 텍스트로 있다. 149쪽 카드사 번호표 이미지는 같은 내용인 참고자료 3과 연결해 대신한다.
- 부록 표는 PDF 표 선이 일부만 있어 표 추출 대신 기관명 목록(`entities`)으로 행을 나눈다. 판이 바뀌면 기관명 목록과 쪽 범위를 다시 확인해야 한다.
- 가이드북 차트의 숫자 라벨은 한국어 글꼴이라 영어 본문에서 빠진다. 통계가 2022년 기준이라 답변에 쓰지 않는 것을 전제로 둔다.
- 가이드북 영어에 줄 끝 하이픈이 다음 단으로 넘어간 경우 5건이 남는다(`report.md`의 하이픈 잔여).
