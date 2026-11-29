"""질문 → 근거.

1. 검색(필터 없음): 질문 임베딩으로 청크 n개를 받고, 문서 단위로 합쳐 순위를 매긴다.
   평가는 이 순위로 한다.
2. 근거 조립: 상위 k개 문서에서
   - status 정책이 exclude인 문서(삭제, 검토 전 등)를 뺀다 (excluded에 사유를 남김)
   - 남은 문서의 see_also가 가리키는 부록 group 문서를 키로 덧붙인다 (via='see_also')
   - stale 문서는 한국어 현행 원문을 함께 싣는다 (action='answer_from_korean_original')

범위 밖 판단(거절)은 하지 않는다. 거절은 라우터만 정한다. 문서 주제는 질문의 의도가 아니라
단어가 비슷한지를 따라가서, 검색 결과로 거절하면 범위 안 질문을 막을 수 있기 때문이다
(예: 임금 체불 질문에 산재·해고 조문이 상위에 오는 경우).
"""

from __future__ import annotations

from dataclasses import dataclass, field

from app.retrieval.embedder import Embedder
from app.retrieval.index import Index
from app.retrieval.release_store import Release

DEFAULT_N_CHUNKS = 20
DEFAULT_TOP_K = 5
MAX_LINKED_DOCS = 20


@dataclass
class DocHit:
    doc_key: str
    rank: int
    score: float                 # 1 - 코사인 거리 (클수록 가까움)
    chunk_ids: list[str]
    topic: str
    status: str


@dataclass
class ContextItem:
    doc_key: str
    via: str                     # search | see_also
    action: str                  # scope_policy의 status 규칙
    text: str                    # 검색된 청크(들) 또는 부록 문서 전체
    korean: str | None = None    # stale일 때 한국어 현행 원문
    answer_notes: list[str] = field(default_factory=list)
    as_of: str | None = None
    title: str | None = None


@dataclass
class Retrieval:
    query: str
    ranked: list[DocHit]                         # 필터 없는 문서 순위 (평가용)
    context: list[ContextItem]
    excluded: list[tuple[str, str]]              # (doc_key, 사유)


class Retriever:
    def __init__(self, release: Release, index: Index, embedder: Embedder, policy: dict):
        self.release = release
        self.index = index
        self.embedder = embedder
        self.policy = policy

    # 1. 필터 없는 검색
    def rank(self, query: str, n_chunks: int = DEFAULT_N_CHUNKS) -> list[DocHit]:
        vector = self.embedder.embed([query])[0]
        res = self.index.collection.query(query_embeddings=[vector], n_results=n_chunks,
                                          include=["distances", "metadatas"])
        hits: dict[str, DocHit] = {}
        for cid, dist, meta in zip(res["ids"][0], res["distances"][0], res["metadatas"][0]):
            key = meta["doc_key"]
            if key in hits:
                hits[key].chunk_ids.append(cid)
                continue
            hits[key] = DocHit(key, len(hits) + 1, round(1 - dist, 4), [cid], meta["topic"], meta["status"])
        return list(hits.values())

    # 2. 정책 적용
    def retrieve(self, query: str, top_k: int | None = None) -> Retrieval:
        top_k = top_k or self.policy.get("top_k", DEFAULT_TOP_K)
        ranked = self.rank(query)
        top = ranked[:top_k]

        context: list[ContextItem] = []
        excluded: list[tuple[str, str]] = []
        linked_groups: list[str] = []
        for hit in top:
            doc = self.release.docs[hit.doc_key]
            action = self.policy["status"].get(hit.status, "exclude")
            if action == "exclude":
                excluded.append((hit.doc_key, f"status:{hit.status}"))
                continue
            text = "\n\n".join(self.release.chunks[c]["text"] for c in hit.chunk_ids)
            context.append(self._item(doc, "search", action, text))
            linked_groups += [g for g in doc.get("see_also", []) if g not in linked_groups]

        seen = {c.doc_key for c in context}
        for group in linked_groups:
            for key in self.release.groups.get(group, [])[:MAX_LINKED_DOCS]:
                if key in seen:
                    continue
                doc = self.release.docs[key]
                action = self.policy["status"].get(doc["status"], "exclude")
                if action != "exclude":
                    context.append(self._item(doc, "see_also", action, doc["text"]))
                    seen.add(key)
        return Retrieval(query, ranked, context, excluded)

    @staticmethod
    def _item(doc: dict, via: str, action: str, text: str) -> ContextItem:
        korean = None
        if action == "answer_from_korean_original" and doc.get("pair"):
            korean = doc["pair"].get("text")
        notes = doc.get("notes", []) if doc.get("kind") else []     # 법령의 notes는 개정 표기라 제외
        return ContextItem(doc["doc_key"], via, action, text, korean, list(notes), doc.get("as_of"),
                           doc.get("title") or doc.get("article_title"))
