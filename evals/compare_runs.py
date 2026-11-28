"""
Compara dos salidas de evals.runner (--output) para la tabla de chunking.

  python -m evals.compare_runs evals/header_based.json evals/fixed_overlap.json
  python -m evals.compare_runs ... --output evals/chunking_comparison.json
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any


def _load(path: Path) -> dict[str, Any]:
	with path.open(encoding='utf-8') as fh:
		return json.load(fh)


def _pct(val: float | None) -> str:
	if val is None:
		return '—'
	return f'{val * 100:.1f}%'


def compare(a: dict[str, Any], b: dict[str, Any]) -> dict[str, Any]:
	ret_a = a.get('retrieval_summary') or {}
	ret_b = b.get('retrieval_summary') or {}
	gen_a = a.get('generation_summary') or {}
	gen_b = b.get('generation_summary') or {}
	strat_a = (a.get('config') or {}).get('strategy', 'A')
	strat_b = (b.get('config') or {}).get('strategy', 'B')
	rows = [
		{
			'metric': 'precision@k',
			'retrieval': True,
			strat_a: ret_a.get('precision@k'),
			strat_b: ret_b.get('precision@k'),
		},
		{
			'metric': 'recall@k',
			'retrieval': True,
			strat_a: ret_a.get('recall@k'),
			strat_b: ret_b.get('recall@k'),
		},
		{
			'metric': 'hit@k',
			'retrieval': True,
			strat_a: ret_a.get('hit@k'),
			strat_b: ret_b.get('hit@k'),
		},
		{
			'metric': 'mrr',
			'retrieval': True,
			strat_a: ret_a.get('mrr'),
			strat_b: ret_b.get('mrr'),
		},
		{
			'metric': 'hit_expected_chunks',
			'retrieval': True,
			strat_a: ret_a.get('hit_expected_chunks'),
			strat_b: ret_b.get('hit_expected_chunks'),
		},
		{
			'metric': 'faithfulness',
			'retrieval': False,
			strat_a: gen_a.get('faithfulness'),
			strat_b: gen_b.get('faithfulness'),
		},
		{
			'metric': 'hechos_cubiertos',
			'retrieval': False,
			strat_a: gen_a.get('hechos_cubiertos'),
			strat_b: gen_b.get('hechos_cubiertos'),
		},
		{
			'metric': 'citas_validas',
			'retrieval': False,
			strat_a: gen_a.get('citas_validas'),
			strat_b: gen_b.get('citas_validas'),
		},
		{
			'metric': 'abstencion_ok_fuera',
			'retrieval': False,
			strat_a: gen_a.get('abstencion_ok_fuera'),
			strat_b: gen_b.get('abstencion_ok_fuera'),
		},
	]
	return {
		'config_a': a.get('config'),
		'config_b': b.get('config'),
		'strategies': [strat_a, strat_b],
		'comparison_rows': rows,
		'recall_por_tipo_a': a.get('recall_por_tipo'),
		'recall_por_tipo_b': b.get('recall_por_tipo'),
	}


def print_table(data: dict[str, Any]) -> None:
	sa, sb = data['strategies']
	print('\n=== Comparación de chunking (hybrid, mismo dataset) ===')
	print(f'  A: {sa}  |  B: {sb}')
	print(f'  top_k={data["config_a"].get("top_k")}  mode={data["config_a"].get("mode")}')
	print('\n| Métrica | ' + sa + ' | ' + sb + ' |')
	print('|---------|' + '---|' * 2)
	for row in data['comparison_rows']:
		m = row['metric']
		print(
			f'| {m} | {_pct(row[sa])} | {_pct(row[sb])} |'
		)


def main() -> None:
	parser = argparse.ArgumentParser(description='Comparar dos runs de evals')
	parser.add_argument('run_a', type=Path)
	parser.add_argument('run_b', type=Path)
	parser.add_argument('--output', type=Path, default=None)
	args = parser.parse_args()
	data = compare(_load(args.run_a), _load(args.run_b))
	print_table(data)
	if args.output:
		args.output.write_text(
			json.dumps(data, ensure_ascii=False, indent=2),
			encoding='utf-8',
		)
		print(f'\nGuardado: {args.output}')


if __name__ == '__main__':
	main()