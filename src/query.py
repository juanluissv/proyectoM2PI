"""
Hybrid search (BM25 + Pinecone vector + RRF) and LLM answer (header_based index).

Usage:
  python -m src.query --question "¿Cuántos días de vacaciones tengo?"
  python -m src.query -q "ExpenseHub día 25" --vector-only --retrieval-only --pretty
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from typing import Any

from ingest.chunking import STRATEGY_FIXED_OVERLAP, STRATEGY_HEADER_BASED
from ingest.embeddings import embed_texts
from ingest.pinecone_setup import (
	connect_index,
	embedding_model,
	get_openai_client,
	get_pinecone_client,
	index_name_for_strategy,
)

from .hybrid import hybrid_candidates, retrieve_hybrid, rrf_k
from .prompts_loader import load_prompt

DEFAULT_TOP_K = 3
DEFAULT_CHAT_MODEL = 'gpt-4o-mini'


def _chat_model() -> str:
	return os.getenv('OPENAI_MODEL', DEFAULT_CHAT_MODEL)


def retrieve_vector(
	question: str,
	*,
	top_k: int = DEFAULT_TOP_K,
	strategy: str = STRATEGY_HEADER_BASED,
) -> list[Any]:
	"""Embed the question and query Pinecone only (no BM25/RRF)."""
	openai_client = get_openai_client()
	pc = get_pinecone_client()
	index = connect_index(pc, strategy)

	query_vector = embed_texts(openai_client, [question])[0]
	response = index.query(
		vector=query_vector,
		top_k=top_k,
		include_metadata=True,
	)
	return list(response.matches)


def match_to_chunk_related(match: Any) -> dict[str, Any]:
	meta = match.metadata or {}
	content = meta.get('texto') or meta.get('content') or ''
	return {
		'chunk_id': match.id,
		'source': meta.get('source', ''),
		'content': content,
		'score': float(match.score) if match.score is not None else 0.0,
	}


def format_context_chunks(matches: list[Any]) -> list[str]:
	blocks: list[str] = []
	for match in matches:
		meta = match.metadata or {}
		texto = meta.get('texto') or ''
		path = meta.get('header_path', '')
		header = f'[{match.id}] {path}'.strip()
		blocks.append(f'{header}\n{texto}'.strip())
	return blocks


def prompt_with_context_builder(question: str, docs: list[str]) -> str:
	cfg = load_prompt('generation')
	delim = '\n\n---\n\n'
	rules = cfg['user_rules'].strip()
	context = delim.join(docs)
	return cfg['user_template'].format(
		rules=rules,
		context=context,
		question=question,
	).strip()


def generate_answer(question: str, matches: list[Any]) -> str:
	if not matches:
		return (
			'No encontré fragmentos relevantes en la documentación '
			'para esta pregunta.'
		)

	client = get_openai_client()
	docs = format_context_chunks(matches)
	prompt = prompt_with_context_builder(question, docs)
	gen_cfg = load_prompt('generation')
	system = gen_cfg['system'].strip()
	res = client.chat.completions.create(
		model=_chat_model(),
		messages=[
			{'role': 'system', 'content': system},
			{'role': 'user', 'content': prompt},
		],
		temperature=0,
	)
	return (res.choices[0].message.content or '').strip()


def build_response(
	question: str,
	matches: list[Any],
	system_answer: str,
	*,
	retrieval: dict[str, Any] | None = None,
) -> dict[str, Any]:
	out: dict[str, Any] = {
		'user_question': question,
		'system_answer': system_answer,
		'chunks_related': [match_to_chunk_related(m) for m in matches],
	}
	if retrieval is not None:
		out['retrieval'] = retrieval
	return out


def run_query(
	question: str,
	*,
	top_k: int = DEFAULT_TOP_K,
	strategy: str = STRATEGY_HEADER_BASED,
	retrieval_only: bool = False,
	vector_only: bool = False,
) -> dict[str, Any]:
	retrieval_meta: dict[str, Any] | None = None

	if vector_only:
		matches = retrieve_vector(question, top_k=top_k, strategy=strategy)
		retrieval_meta = {
			'method': 'vector',
			'top_k': top_k,
		}
	else:
		matches, fusion_meta = retrieve_hybrid(
			question,
			top_k=top_k,
			strategy=strategy,
		)
		retrieval_meta = fusion_meta
		retrieval_meta['top_k'] = top_k

	if retrieval_only:
		return build_response(
			question,
			matches,
			'',
			retrieval=retrieval_meta,
		)

	answer = generate_answer(question, matches)
	return build_response(
		question,
		matches,
		answer,
		retrieval=retrieval_meta,
	)


def main() -> None:
	parser = argparse.ArgumentParser(
		description='Consulta Nubbix Assist (híbrida BM25 + vector + RRF)',
	)
	parser.add_argument(
		'-q',
		'--question',
		required=True,
		help='Pregunta del empleado',
	)
	parser.add_argument(
		'--top-k',
		type=int,
		default=DEFAULT_TOP_K,
		help=f'Chunks finales tras fusión (default {DEFAULT_TOP_K})',
	)
	parser.add_argument(
		'--strategy',
		default=STRATEGY_HEADER_BASED,
		choices=[STRATEGY_HEADER_BASED, STRATEGY_FIXED_OVERLAP],
		help='Índice Pinecone según estrategia de chunking',
	)
	parser.add_argument(
		'--vector-only',
		action='store_true',
		help='Solo búsqueda vectorial en Pinecone (sin BM25/RRF)',
	)
	parser.add_argument(
		'--retrieval-only',
		action='store_true',
		help='Solo recuperar chunks (sin llamar al LLM)',
	)
	parser.add_argument(
		'--pretty',
		action='store_true',
		help='JSON indentado en stdout',
	)
	args = parser.parse_args()

	try:
		result = run_query(
			args.question,
			top_k=args.top_k,
			strategy=args.strategy,
			retrieval_only=args.retrieval_only,
			vector_only=args.vector_only,
		)
	except (RuntimeError, ValueError) as err:
		print(err, file=sys.stderr)
		sys.exit(1)

	index_name = index_name_for_strategy(args.strategy)
	mode = 'vector' if args.vector_only else 'hybrid_rrf'
	print(
		f'# index={index_name} | mode={mode} | embedding={embedding_model()} '
		f'| top_k={args.top_k} | rrf_k={rrf_k()} | candidates={hybrid_candidates()}',
		file=sys.stderr,
	)

	indent = 2 if args.pretty else None
	print(json.dumps(result, ensure_ascii=False, indent=indent))


if __name__ == '__main__':
	main()