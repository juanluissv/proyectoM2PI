"""Groundedness vía faithfulness (LLM-as-judge) — ref. instructions/Groundedness.txt."""

from __future__ import annotations

import json
import os
import re
import unicodedata
from typing import Any

from ingest.pinecone_setup import get_openai_client

from src.prompts_loader import load_prompt

DEFAULT_JUDGE_MODEL = 'gpt-4o-mini'

_ABSTENCION_RE = re.compile(
	r'no (está|encontré|tengo|hay|puedo encontrar)|'
	r'sin información|fuera del contexto|no figura',
	re.IGNORECASE,
)


def judge_model() -> str:
	return os.getenv('OPENAI_JUDGE_MODEL', _chat_model_fallback())


def _chat_model_fallback() -> str:
	return os.getenv('OPENAI_MODEL', DEFAULT_JUDGE_MODEL)


def format_context_for_judge(chunks: list[dict[str, Any]]) -> str:
	parts: list[str] = []
	for ch in chunks:
		cid = ch.get('chunk_id', '')
		content = ch.get('content', '')
		parts.append(f'[{cid}]\n{content}'.strip())
	return '\n\n---\n\n'.join(parts)


def parece_abstencion(texto: str) -> bool:
	t = (texto or '').strip()
	if not t:
		return True
	return bool(_ABSTENCION_RE.search(t))


def juzgar_fidelidad(
	answer: str,
	chunks: list[dict[str, Any]],
) -> dict[str, Any]:
	"""Llama al juez; devuelve dict con raw_json y texto crudo."""
	cfg = load_prompt('groundedness')
	context = format_context_for_judge(chunks)
	user = cfg['user_template'].format(context=context, answer=answer)
	client = get_openai_client()
	res = client.chat.completions.create(
		model=judge_model(),
		messages=[
			{'role': 'system', 'content': cfg['system'].strip()},
			{'role': 'user', 'content': user},
		],
		temperature=0,
	)
	raw = (res.choices[0].message.content or '').strip()
	return {'raw': raw, 'texto': raw}


def faithfulness(veredicto_json: str) -> tuple[float | None, list[dict[str, Any]]]:
	"""Fracción de afirmaciones respaldadas. None si vacío o JSON ilegible."""
	try:
		# tolerar markdown con fences
		texto = veredicto_json.strip()
		if texto.startswith('```'):
			texto = texto.split('```')[1]
			if texto.startswith('json'):
				texto = texto[4:]
		items = json.loads(texto)['afirmaciones']
		afirmaciones = [
			{'texto': str(a['texto']), 'respaldada': bool(a['respaldada'])}
			for a in items
		]
	except (ValueError, KeyError, TypeError, json.JSONDecodeError):
		return None, []
	if not afirmaciones:
		return None, []
	supported = sum(a['respaldada'] for a in afirmaciones)
	return supported / len(afirmaciones), afirmaciones


def normalizar(texto: str) -> str:
	t = unicodedata.normalize('NFKD', texto.lower())
	t = ''.join(c for c in t if not unicodedata.combining(c))
	return t


def hechos_cubiertos(
	texto: str,
	hechos: list[Any] | None,
) -> float | None:
	"""Fracción de hechos clave presentes en la respuesta (sin LLM)."""
	if not hechos:
		return None
	total = 0
	ok = 0
	norm_resp = normalizar(texto)
	for h in hechos:
		alts = h if isinstance(h, list) else [h]
		total += 1
		if any(normalizar(str(a)) in norm_resp for a in alts):
			ok += 1
	return ok / total if total else None


def citas_en_respuesta(texto: str) -> list[str]:
	return re.findall(r'\[([a-zA-Z0-9_]+\.md_\d+)\]', texto)


def fraccion_citas_validas(texto: str, chunk_ids: set[str]) -> float | None:
	citas = citas_en_respuesta(texto)
	if not citas:
		return None
	valid = sum(1 for c in citas if c in chunk_ids)
	return valid / len(citas)