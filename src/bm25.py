"""BM25 lexical search over ingested chunks (reference: instructions/bm25Example.py)."""

from __future__ import annotations

import math
import re
import unicodedata
from collections import Counter

STOP = set(
	"""
	a al algo como con cual cuales cuando cuanto cuanta cuantos de del desde donde el ella
	ellos en entre era es esa ese eso esta estas este esto estos fue ha hay la las le les lo los
	me mi mis muy mas me nos o para pero por porque que se si sin sobre su sus te tengo tiene tu
	un una uno unos unas y ya yo e u puedo puede hace tan the of to and or is my it on for in an
	""".split()
)


def tokenizar(texto: str) -> list[str]:
	t = unicodedata.normalize('NFKD', texto.lower())
	t = ''.join(c for c in t if not unicodedata.combining(c))
	return [w for w in re.findall(r'[a-z0-9]+', t) if w not in STOP]


class BM25:
	def __init__(self, textos: list[str], k1: float = 1.5, b: float = 0.75) -> None:
		self.k1 = k1
		self.b = b
		self.docs = [Counter(tokenizar(t)) for t in textos]
		self.largos = [float(sum(d.values())) for d in self.docs]
		self.avgdl = sum(self.largos) / len(self.largos) if self.largos else 0.0
		self.df = Counter(t for d in self.docs for t in d)
		self.N = len(self.docs)

	def idf(self, term: str) -> float:
		df = self.df.get(term, 0)
		return math.log(1 + (self.N - df + 0.5) / (df + 0.5))

	def aporte(self, term: str, doc_index: int) -> float:
		tf = self.docs[doc_index].get(term, 0)
		if tf == 0:
			return 0.0
		norm = 1 - self.b + self.b * self.largos[doc_index] / self.avgdl
		return self.idf(term) * tf * (self.k1 + 1) / (tf + self.k1 * norm)

	def puntajes(self, consulta: str) -> list[float]:
		terminos = set(tokenizar(consulta))
		return [
			sum(self.aporte(t, i) for t in terminos) for i in range(self.N)
		]

	def top_chunk_ids(
		self,
		consulta: str,
		chunk_ids: list[str],
		*,
		k: int,
	) -> list[str]:
		if len(chunk_ids) != self.N:
			raise ValueError('chunk_ids length must match BM25 corpus size')
		scores = self.puntajes(consulta)
		ranked = sorted(range(self.N), key=lambda i: -scores[i])
		result: list[str] = []
		for i in ranked:
			if scores[i] <= 0:
				break
			result.append(chunk_ids[i])
			if len(result) >= k:
				break
		return result
		