# 검색 (retrieval)

CURRENT release의 청크 → 임베딩 → Chroma 인덱스 → 질문마다 근거 조립. 평가 기준은 「검색(임베딩) 평가서」.

## 준비

```powershell
pip install -e ".[dev]"            # chromadb, httpx, python-dotenv 포함
copy .env.example .env             # API_KEY 채우기 (커밋 금지)
python -m app.retrieval ping       # 게이트웨이 확인: 모델, 차원, 토큰
```

## 명령

```powershell
python -m app.retrieval index --model text-embedding-3-small      # CURRENT release 인덱스
python -m app.retrieval search "boss not pay holiday money" --route LABOR_QA
python -m app.retrieval eval --models text-embedding-3-small,text-embedding-3-large,gemini-embedding-2,text-embedding-v4 --build
python -m app.retrieval list
```

`--model hash-test`는 네트워크 없이 단어 해시로 돌리는 점검용 기준선이다(성능 비교 대상 아님).

## 구조

| 파일 | 역할 |
| --- | --- |
| `app/retrieval/config.py` | `.env`(API_KEY, BASE_URL, EMBED_MODEL), 경로, `scope_policy.json` |
| `app/retrieval/embedder.py` | 게이트웨이 `/embeddings/` 호출(배치 64, 429·5xx 재시도, 토큰 집계), `HashEmbedder` |
| `app/retrieval/release_store.py` | CURRENT release의 청크·문서·부록 group 읽기 |
| `app/retrieval/index.py` | `data/index/<release>/<모델>/` Chroma(코사인) + `index_manifest.json`. 청크 해시가 다르면 열지 않음 |
| `app/retrieval/search.py` | 필터 없는 문서 순위 → 거절 판단 → 정책 적용 근거 조립(see_also, stale 한국어 원문) |
| `app/retrieval/evaluate.py` | 평가 지표 계산, `data/eval/results/`에 json + 비교표 md |
| `data/eval/retrieval_questions.jsonl` | 평가 질문 40개 (영어만) |

## 검색 순서

1. 질문 임베딩으로 청크 20개 → 문서 단위로 합쳐 순위(필터 없음). 평가는 이 순위로 한다.
2. 상위 5개 문서 중 경로의 `refuse_topics` 비율이 `refuse_share`(0.6) 이상이면 거절.
3. 근거: status가 exclude(`deleted`, `unreviewed`, `unmatched`)인 문서와 거절 topic 문서를 빼고,
   `see_also`의 부록 group 문서를 키로 덧붙인다. `stale`은 한국어 현행 원문을 함께 싣는다.

## 교체

release가 바뀌면(`promote`) 인덱스도 새 release id 폴더에 새로 만든다. 예전 인덱스는 지워도 되고,
되돌릴 때를 위해 남겨 둬도 된다. 임베딩 모델을 바꾸면 같은 release 아래 모델 폴더가 하나 더 생긴다.
