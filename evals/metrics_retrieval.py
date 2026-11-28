"""Métricas de retrieval (precision/recall) — ref. instructions/precisionAndRecall.txt."""

from __future__ import annotations

from typing import Any


def _alternativas(pieza: str | list[str]) -> list[str]:
	if isinstance(pieza, list):
		return [str(p) for p in pieza]
	return [str(pieza)]


def cubre_fragmento(texto: str, pieza: str | list[str]) -> bool:
	"""Un fragmento cubre una pieza si el texto contiene alguna alternativa completa."""
	return any(alt in texto for alt in _alternativas(pieza))


def metricas_retrieval(
	textos_top_k: list[str],
	evidencia: list[Any],
	k: int,
) -> dict[str, float]:
	"""
	precision@k, recall@k, hit@k y MRR (rr).

	textos_top_k: contenido de los chunks recuperados en orden.
	evidencia: lista de piezas; cada pieza puede ser str o lista de alternativas.
	"""
	if not evidencia:
		return {
			'precision': 0.0,
			'recall': 0.0,
			'hit': 0.0,
			'rr': 0.0,
		}

	top = textos_top_k[:k]
	cubre = [
		any(cubre_fragmento(t, pieza) for pieza in evidencia) for t in top
	]
	cubiertas = sum(
		1 for pieza in evidencia if any(cubre_fragmento(t, pieza) for t in top)
	)
	primera = next((i for i, c in enumerate(cubre, 1) if c), None)
	return {
		'precision': sum(cubre) / k,
		'recall': cubiertas / len(evidencia),
		'hit': 1.0 if primera else 0.0,
		'rr': (1 / primera) if primera else 0.0,
	}