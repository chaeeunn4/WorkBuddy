# PDF 전처리

원본 PDF → 문서(조문·섹션) → (다음 커밋) 청크. 원본은 고치지 않고, 뒤 단계는 원본에서 언제든 다시 만든다.

## 자료 구분 (`data/reference/corpus.json`)

| source | 자료 | 역할 |
| --- | --- | --- |
| `lsa_en` | 근로기준법 영문 | 검색 대상 (한국어 `lsa_ko`와 대조) |
| `lsa_decree_en` | 근로기준법 시행령 영문 | 검색 대상 (한국어 `lsa_decree_ko`와 대조) |
| `mwa_en` | 최저임금법 영문 | 검색 대상 (한국어 원문 없음 → `unverified`) |
| `fwa_en` | 외국인근로자의 고용 등에 관한 법률 영문 | 검색 대상 (보험·정산·차별 금지 등. 체류·사업장 변경은 `stay_permit`으로 막음) |
| `lsa_ko`, `lsa_decree_ko` | 한국어 원문 | 근거·검증용 |
| `wage_notice_2026`, `wage_notice_2027` | 최저임금 고시 | 근거·검증용 (`rates.json` 대조) |
| `annex_1`, `annex_2` | 시행령 별표 1·2 | 근거·검증용 (사람이 번역한 고정 문장으로 반영, 다음 커밋) |
| `guidebook` | 금융 가이드북 | 검색 대상 (다음 커밋) |

범위 판단은 전처리에서 하지 않는다. 조문을 모두 넣고 `topic`(`statute_topics.json`)과 `status`만 붙인다.
어떤 topic을 답변에 쓸지는 검색 단계에서 `scope_policy.json`으로 정한다.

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
```

법령이 개정되면 새 PDF를 같은 source로 `register`한 뒤 `statutes`를 다시 실행한다. 같은 파일은 다시 등록되지 않는다.

## 알려진 한계

- 한국어 PDF는 줄이 단어 중간에서 바뀌기도 해서, 이어 붙인 문장에 띄어쓰기가 하나 더 들어갈 수 있다(예: "통상 근로 자"). 한국어 원문은 검증·근거용이고 답변에는 출처 조문과 쪽을 함께 표시한다.
- 한국어 부칙은 파싱하지 않는다. 시행일은 조문 아래의 `[시행일: …]` 표기로만 판단한다.
