"""
Suite de evals: retrieval (precision/recall) y generación (faithfulness) por separado.

  python -m evals.runner --strategy header_based
  python -m evals.runner --retrieval-only
  python -m evals.runner --generation-only --limit 5
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path
from typing import Any

from ingest.chunking import STRATEGY_FIXED_OVERLAP, STRATEGY_HEADER_BASED

from evals.faithfulness import (
	fraccion_citas_validas,
	hechos_cubiertos,
	faithfulness,
	juzgar_fidelidad,
	parece_abstencion,
)
from evals.metrics_retrieval import metricas_retrieval
from src.query import DEFAULT_TOP_K, run_query

_ROOT = Path(__file__).resolve().parent
DEFAULT_DATASET = _ROOT / 'dataset.jsonl'


def load_golden(path: Path) -> list[dict[str, Any]]:
	casos: list[dict[str, Any]] = []
	with path.open(encoding='utf-8') as fh:
		for num, line in enumerate(fh, 1):
			line = line.strip()
			if not line:
				continue
			try:
				casos.append(json.loads(line))
			except json.JSONDecodeError as err:
				raise ValueError(f'Línea {num} inválida en {path}: {err}') from err
	return casos


def _promedio(valores: list[float | None]) -> float | None:
	v = [x for x in valores if x is not None]
	return sum(v) / len(v) if v else None


def evaluar_retrieval(
	caso: dict[str, Any],
	*,
	top_k: int,
	strategy: str,
	vector_only: bool,
) -> dict[str, Any]:
	pregunta = caso['pregunta']
	t0 = time.perf_counter()
	out = run_query(
		pregunta,
		top_k=top_k,
		strategy=strategy,
		retrieval_only=True,
		vector_only=vector_only,
	)
	elapsed = time.perf_counter() - t0
	chunks = out.get('chunks_related', [])
	textos = [c.get('content', '') for c in chunks]
	ids = [c['chunk_id'] for c in chunks]
	fuera = bool(caso.get('fuera_de_base'))
	evidencia = caso.get('evidencia') or []

	if fuera or not evidencia:
		mr = {
			'precision': None,
			'recall': None,
			'hit': None,
			'rr': None,
		}
	else:
		mr = metricas_retrieval(textos, evidencia, top_k)

	expected = (caso.get('expected_chunks') or {}).get(strategy, [])
	hit_expected = (
		None
		if not expected
		else bool(set(expected) & set(ids[:top_k]))
	)

	return {
		'id': caso['id'],
		'tipo': caso.get('tipo', ''),
		'fuera_de_base': fuera,
		'recuperados': ids,
		'hit_expected_chunks': hit_expected,
		's_retrieval': elapsed,
		**mr,
	}


def evaluar_generacion(
	caso: dict[str, Any],
	*,
	top_k: int,
	strategy: str,
	vector_only: bool,
	skip_judge: bool,
) -> dict[str, Any]:
	pregunta = caso['pregunta']
	t0 = time.perf_counter()
	out = run_query(
		pregunta,
		top_k=top_k,
		strategy=strategy,
		retrieval_only=False,
		vector_only=vector_only,
	)
	elapsed = time.perf_counter() - t0
	answer = out.get('system_answer', '')
	chunks = out.get('chunks_related', [])
	ids = {c['chunk_id'] for c in chunks}
	fuera = bool(caso.get('fuera_de_base'))
	abstiene = parece_abstencion(answer)

	faith_val: float | None = None
	afirmaciones: list[dict[str, Any]] = []
	juez_raw = ''

	if not skip_judge and not abstiene and answer.strip():
		try:
			judge = juzgar_fidelidad(answer, chunks)
			juez_raw = judge.get('raw', '')
			faith_val, afirmaciones = faithfulness(juez_raw)
		except Exception as err:  # noqa: BLE001 — reportar fallo del juez
			juez_raw = f'error: {err}'

	hechos = hechos_cubiertos(answer, caso.get('hechos_clave'))
	citas_ok = fraccion_citas_validas(answer, ids)

	return {
		'id': caso['id'],
		'tipo': caso.get('tipo', ''),
		'fuera_de_base': fuera,
		'respuesta': answer,
		'abstiene': abstiene,
		'faithfulness': faith_val,
		'afirmaciones': afirmaciones,
		'juez_fidelidad': juez_raw,
		'hechos_cubiertos': hechos,
		'citas_validas': citas_ok,
		's_generacion': elapsed,
		'chunks_related': [c['chunk_id'] for c in chunks],
	}


def resumen_retrieval(filas: list[dict[str, Any]]) -> dict[str, Any]:
	en_base = [f for f in filas if not f.get('fuera_de_base')]
	fuera = [f for f in filas if f.get('fuera_de_base')]
	return {
		'n': len(filas),
		'n_en_base': len(en_base),
		'n_fuera_de_base': len(fuera),
		'precision@k': _promedio([f['precision'] for f in en_base]),
		'recall@k': _promedio([f['recall'] for f in en_base]),
		'hit@k': _promedio([f['hit'] for f in en_base]),
		'mrr': _promedio([f['rr'] for f in en_base]),
		'hit_expected_chunks': _promedio(
			[float(f['hit_expected_chunks']) for f in en_base
			 if f.get('hit_expected_chunks') is not None]
		),
		'retrieval_p50_s': sorted(f['s_retrieval'] for f in filas)[len(filas) // 2],
	}


def resumen_generacion(filas: list[dict[str, Any]]) -> dict[str, Any]:
	en_base = [f for f in filas if not f.get('fuera_de_base')]
	fuera = [f for f in filas if f.get('fuera_de_base')]
	return {
		'n': len(filas),
		'faithfulness': _promedio([f['faithfulness'] for f in filas]),
		'hechos_cubiertos': _promedio([f['hechos_cubiertos'] for f in en_base]),
		'citas_validas': _promedio([f['citas_validas'] for f in filas]),
		'abstencion_ok_fuera': _promedio(
			[1.0 if f['abstiene'] else 0.0 for f in fuera]
		) if fuera else None,
		'abstencion_indebida': _promedio(
			[1.0 if f['abstiene'] else 0.0 for f in en_base]
		) if en_base else None,
		'generacion_p50_s': sorted(
			f['s_generacion'] for f in filas
		)[len(filas) // 2],
	}


def recall_por_tipo(
	filas: list[dict[str, Any]],
) -> dict[str, float | None]:
	en_base = [f for f in filas if not f.get('fuera_de_base')]
	por_tipo: dict[str, list[float]] = {}
	for f in en_base:
		if f.get('recall') is None:
			continue
		tipo = str(f.get('tipo', 'sin_tipo'))
		por_tipo.setdefault(tipo, []).append(f['recall'])
	return {t: _promedio(v) for t, v in por_tipo.items()}


def imprimir_resumen(
	retrieval: dict[str, Any] | None,
	generation: dict[str, Any] | None,
	*,
	top_k: int,
	strategy: str,
	mode: str,
	por_tipo: dict[str, float | None] | None,
) -> None:
	print('\n=== Nubbix Assist — evals ===')
	print(f'strategy={strategy} | top_k={top_k} | retrieval_mode={mode}')
	if retrieval:
		print('\n--- Retrieval (en base) ---')
		for key in (
			'n_en_base',
			'precision@k',
			'recall@k',
			'hit@k',
			'mrr',
			'hit_expected_chunks',
			'retrieval_p50_s',
		):
			val = retrieval.get(key)
			if val is None:
				continue
			if isinstance(val, float) and 'p50' in key:
				print(f'  {key}: {val:.2f}s')
			elif isinstance(val, float) and (
				'@' in key or key == 'mrr' or key == 'hit_expected_chunks'
			):
				print(
					f'  {key}: {val:.1%}'
					if key != 'mrr'
					else f'  {key}: {val:.2f}'
				)
			elif isinstance(val, float):
				print(f'  {key}: {val:.2f}')
			else:
				print(f'  {key}: {val}')
		if por_tipo:
			print('\n  recall@k por tipo:')
			for tipo, val in sorted(por_tipo.items()):
				if val is not None:
					print(f'    {tipo}: {val:.1%}')
	if generation:
		print('\n--- Generación (groundedness) ---')
		for key in (
			'faithfulness',
			'hechos_cubiertos',
			'citas_validas',
			'abstencion_ok_fuera',
			'abstencion_indebida',
			'generacion_p50_s',
		):
			val = generation.get(key)
			if val is None:
				continue
			if isinstance(val, float) and 'p50' in key:
				print(f'  {key}: {val:.2f}s')
			elif isinstance(val, float):
				print(f'  {key}: {val:.1%}')
			else:
				print(f'  {key}: {val}')


def main() -> None:
	parser = argparse.ArgumentParser(description='Evals Nubbix Assist')
	parser.add_argument(
		'--dataset',
		type=Path,
		default=DEFAULT_DATASET,
	)
	parser.add_argument(
		'--strategy',
		default=STRATEGY_HEADER_BASED,
		choices=[STRATEGY_HEADER_BASED, STRATEGY_FIXED_OVERLAP],
	)
	parser.add_argument('--top-k', type=int, default=DEFAULT_TOP_K)
	parser.add_argument('--retrieval-only', action='store_true')
	parser.add_argument('--generation-only', action='store_true')
	parser.add_argument(
		'--vector-only',
		action='store_true',
		help='Usar solo búsqueda vectorial (comparación)',
	)
	parser.add_argument('--limit', type=int, default=0, help='Máx. preguntas (0 = todas)')
	parser.add_argument(
		'--skip-judge',
		action='store_true',
		help='Omitir LLM-as-judge (solo generación)',
	)
	parser.add_argument(
		'--output',
		type=Path,
		default=None,
		help='JSON con detalle por pregunta',
	)
	args = parser.parse_args()

	if not args.dataset.is_file():
		print(f'Dataset no encontrado: {args.dataset}', file=sys.stderr)
		sys.exit(1)

	casos = load_golden(args.dataset)
	if args.limit > 0:
		casos = casos[: args.limit]

	do_retrieval = not args.generation_only
	do_generation = not args.retrieval_only
	mode = 'vector' if args.vector_only else 'hybrid_rrf'

	retrieval_rows: list[dict[str, Any]] = []
	generation_rows: list[dict[str, Any]] = []

	for i, caso in enumerate(casos, 1):
		cid = caso.get('id', f'row-{i}')
		print(f'\r  eval {i}/{len(casos)} {cid}   ', end='', flush=True)
		if do_retrieval:
			retrieval_rows.append(
				evaluar_retrieval(
					caso,
					top_k=args.top_k,
					strategy=args.strategy,
					vector_only=args.vector_only,
				)
			)
		if do_generation:
			generation_rows.append(
				evaluar_generacion(
					caso,
					top_k=args.top_k,
					strategy=args.strategy,
					vector_only=args.vector_only,
					skip_judge=args.skip_judge,
				)
			)
	print()

	res_ret = resumen_retrieval(retrieval_rows) if retrieval_rows else None
	res_gen = resumen_generacion(generation_rows) if generation_rows else None
	por_tipo = recall_por_tipo(retrieval_rows) if retrieval_rows else None

	imprimir_resumen(
		res_ret,
		res_gen,
		top_k=args.top_k,
		strategy=args.strategy,
		mode=mode,
		por_tipo=por_tipo,
	)

	if args.output:
		payload = {
			'config': {
				'strategy': args.strategy,
				'top_k': args.top_k,
				'mode': mode,
			},
			'retrieval_summary': res_ret,
			'generation_summary': res_gen,
			'recall_por_tipo': por_tipo,
			'retrieval': retrieval_rows,
			'generation': generation_rows,
		}
		args.output.write_text(
			json.dumps(payload, ensure_ascii=False, indent=2),
			encoding='utf-8',
		)
		print(f'\nDetalle guardado en {args.output}')


if __name__ == '__main__':
	main()