"""Carga prompts desde prompts/*.yaml."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import yaml

_PROMPTS_DIR = Path(__file__).resolve().parent.parent / 'prompts'
_CACHE: dict[str, dict[str, Any]] = {}


def load_prompt(name: str) -> dict[str, Any]:
	"""name sin extensión, ej. 'generation' o 'groundedness'."""
	if name in _CACHE:
		return _CACHE[name]
	path = _PROMPTS_DIR / f'{name}.yaml'
	if not path.is_file():
		raise FileNotFoundError(f'Prompt no encontrado: {path}')
	with path.open(encoding='utf-8') as fh:
		data = yaml.safe_load(fh)
	if not isinstance(data, dict):
		raise ValueError(f'YAML inválido en {path}')
	_CACHE[name] = data
	return data