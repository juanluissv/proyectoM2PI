"""Hybrid retrieval: Pinecone (vector) + BM25 + RRF (reference: instructions/fusionRffExample.py)."""

from __future__ import annotations

import os
from collections import defaultdict
from types import SimpleNamespace
from typing import Any

from ingest.chunking import chunk_corpus
from ingest.embeddings import embed_texts
from ingest.pinecone_setup import connect_index, get_openai_client, get_pinecone_client

from .bm25 import BM25

DEFAULT_RRF_K = 60
DEFAULT_HYBRID_CANDIDATES = 20

_index_cache: dict[str, tuple[list[str], list[str], BM25]] = {}


def rrf_k() -> int:
	return int(os.getenv('RRF_K', str(DEFAULT_RRF_K)))


def hybrid_candidates() -> int:
	return int(os.getenv('HYBRID_CANDIDATES', str(DEFAULT_HYBRID_CANDIDATES)))


def fusion_rrf(
	rankings: list[list[str]],
	*,
	k: int | None = None,
) -> list[tuple[str, float]]:
	"""Combine ranked id lists; higher score = better (reference fusion_rrf)."""
	constant = k if k is not None else rrf_k()
	puntajes: dict[str, float] = defaultdict(float)
	for ranking in rankings:
		for posicion, chunk_id in enumerate(ranking, 1):
			puntajes[chunk_id] += 1 / (constant + posicion)
	return sorted(puntajes.items(), key=lambda x: -x[1])


def _get_bm25_index(strategy: str) -> tuple[list[str], list[str], BM25]:
	if strategy in _index_cache:
		return _index_cache[strategy]

	chunks = chunk_corpus(strategy=strategy)  # type: ignore[arg-type]
	ids = [c.chunk_id for c in chunks]
	texts = [c.content for c in chunks]
	bm25 = BM25(texts)
	_index_cache[strategy] = (ids, texts, bm25)
	return ids, texts, bm25


def search_vector_ranking(
	question: str,
	*,
	strategy: str,
	k: int,
	query_vector: list[float] | None = None,
) -> list[str]:
	openai_client = get_openai_client()
	pc = get_pinecone_client()
	index = connect_index(pc, strategy)
	vector = query_vector or embed_texts(openai_client, [question])[0]
	response = index.query(
		vector=vector,
		top_k=k,
		include_metadata=False,
	)
	return [match.id for match in response.matches]


def search_bm25_ranking(question: str, *, strategy: str, k: int) -> list[str]:
	ids, _, bm25 = _get_bm25_index(strategy)
	return bm25.top_chunk_ids(question, ids, k=k)


def _matches_from_ids(
	strategy: str,
	ranked: list[tuple[str, float]],
) -> list[Any]:
	pc = get_pinecone_client()
	index = connect_index(pc, strategy)
	chunk_ids = [cid for cid, _ in ranked]
	if not chunk_ids:
		return []

	fetched = index.fetch(ids=chunk_ids)
	matches: list[Any] = []
	for chunk_id, score in ranked:
		record = fetched.vectors.get(chunk_id)
		if record is None:
			continue
		matches.append(
			SimpleNamespace(
				id=chunk_id,
				score=score,
				metadata=dict(record.metadata or {}),
			)
		)
	return matches


def retrieve_hybrid(
	question: str,
	*,
	top_k: int,
	strategy: str,
) -> tuple[list[Any], dict[str, Any]]:
	"""
	RRF over vector + BM25 candidate lists; returns matches and fusion metadata.
	"""
	candidates = max(hybrid_candidates(), top_k)
	openai_client = get_openai_client()
	query_vector = embed_texts(openai_client, [question])[0]

	vector_ranking = search_vector_ranking(
		question,
		strategy=strategy,
		k=candidates,
		query_vector=query_vector,
	)
	bm25_ranking = search_bm25_ranking(question, strategy=strategy, k=candidates)
	fused = fusion_rrf([vector_ranking, bm25_ranking])[:top_k]

	meta = {
		'method': 'rrf',
		'rrf_k': rrf_k(),
		'candidates_per_ranker': candidates,
		'vector_ranking_top': vector_ranking[:5],
		'bm25_ranking_top': bm25_ranking[:5],
	}
	return _matches_from_ids(strategy, fused), meta


def invalidate_bm25_cache() -> None:
	_index_cache.clear()