# Nubbix Assist — lista de tareas (Módulo 2)

Leyenda: **✅** hecho · **🔶** parcial / falta pulir · **⬜** pendiente · **⭐** bonus / extra credit

Última revisión: ingesta + consulta `header_based` (vector + LLM + JSON en `src/query.py`).

---

## 1. Setup del proyecto

| Estado | Tarea |
|--------|--------|
| ✅ | Repositorio Git + remote (`origin` GitHub) |
| ✅ | Entorno virtual (`.venv`) |
| ✅ | `requirements.txt` (OpenAI, Pinecone, etc.) |
| ✅ | `.gitignore` |
| ✅ | `.env.example` documentado |
| ✅ | `.env` local con API keys (no commitear) |
| ✅ | `README.md` inicial (setup, corpus, estructura) |
| ✅ | `README.md` completo: instalación, arquitectura, Pinecone, evals y tabla comparativa de chunking |
| ⬜ | Push de todo el trabajo reciente a GitHub (repo público para entrega) |

---

## 2. Corpus y datos

| Estado | Tarea |
|--------|--------|
| ✅ | `data/corpus/` con `hr_policies.md`, `it_manual.md`, `finance_processes.md` |
| ⬜ | Revisión final: corpus sin modificaciones vs. material Henry |

---

## 3. Ingesta — chunking

| Estado | Tarea |
|--------|--------|
| ✅ | `ingest/chunking.py` — estrategia **`header_based`** (un chunk por `##`, texto completo) |
| ✅ | Ruta de headers en el texto a embeddear |
| ✅ | Metadatos por chunk (`doc`, `titulo_doc`, `estrategia`, `seccion`, `parte`, etc.) |
| ✅ | Export revisión: `ingest/chunks.md` + `ingest/chunks.jsonl` |
| ✅ | Helper `pinecone_upsert_record` (id + metadata para Pinecone) |
| ✅ | Segunda estrategia **`fixed_overlap`** (512 chars, overlap 80; ≥20 chunks) |
| ✅ | `chunk_corpus()` + CLI ingest/chunking con `--strategy` para ambas estrategias |

---

## 4. Ingesta — embeddings e índice (Pinecone)

| Estado | Tarea |
|--------|--------|
| ✅ | `ingest/embeddings.py` — OpenAI embeddings en batches |
| ✅ | `ingest/pinecone_setup.py` — config, nombres de índice por estrategia |
| ✅ | `ingest/create_indexes.py` — dos índices serverless (`nubbix-header-based`, `nubbix-fixed-overlap`) |
| ✅ | `ingest/ingest.py` — pipeline chunk → embed → upsert → verificación |
| ✅ | Ingesta ejecutada **`header_based`** → 18 vectores en `nubbix-header-based` |
| ✅ | Ingesta **`fixed_overlap`** → 21 vectores en `nubbix-fixed-overlap` |

**Comandos útiles**

```bash
python -m ingest.create_indexes
python -m ingest.chunking          # solo export chunks (opcional)
python -m ingest.ingest --strategy header_based
python -m ingest.ingest --strategy fixed_overlap
```

---

## 5. Consulta (RAG) — `src/`

| Estado | Tarea |
|--------|--------|
| ✅ | `src/query.py` — CLI `python -m src.query -q "..."` |
| ✅ | Embed de la pregunta (mismo modelo que ingest) |
| ✅ | Búsqueda **vectorial** en Pinecone (`nubbix-header-based`) |
| ✅ | Generación con LLM sobre chunks recuperados (default; `--retrieval-only` opcional) |
| ✅ | Salida JSON: `{ user_question, system_answer, chunks_related }` |
| 🔶 | Cliente OpenAI en consulta (listo); Gemini fallback en query **no** implementado |
| 🔶 | Citas en `system_answer` + alineación estricta con `chunks_related` (revisar calidad) |
| ✅ | **Búsqueda híbrida** BM25 + vector + **RRF** (`src/bm25.py`, `src/hybrid.py`; default en `query.py`) |

**Comando consulta**

```bash
python -m src.query -q "¿Hasta qué día cargo rendiciones en ExpenseHub?" --pretty
# comparar: --vector-only --retrieval-only
```

---

## 6. Prompts

| Estado | Tarea |
|--------|--------|
| ✅ | `prompts/generation.yaml` — generación (cargado en `src/query.py`) |
| ✅ | `prompts/groundedness.yaml` — juez de **faithfulness** |
| ✅ | Instrucciones en prompt: contexto + citar `chunk_id` + abstención |

---

## 7. Evaluación

| Estado | Tarea |
|--------|--------|
| ✅ | `evals/dataset.jsonl` — **26** preguntas (`header_based` + evidencia texto) |
| ✅ | Golden dataset: tipos directa, sinónimo, codigo, multi_doc, hard_negative, fuera_de_base |
| ✅ | Chunks esperados `fixed_overlap` en `evals/dataset.jsonl` (26 filas, `evidencia` compartida) |
| ✅ | `evals/runner.py` — retrieval + generación (faithfulness) por separado |
| ✅ | Métricas **retrieval**: precision@k, recall@k, hit@k, MRR (`evals/metrics_retrieval.py`) |
| ✅ | Métricas **generación**: groundedness / faithfulness (`evals/faithfulness.py` + juez YAML) |
| ✅ | Runner sobre **ambas** estrategias (`evals/header_based.json`, `evals/fixed_overlap.json`) |
| ✅ | `evals/compare_runs.py` → `evals/chunking_comparison.json` (tabla lista para README) |

---

## 8. Comparación de chunking y documentación (entregable central)

| Estado | Tarea |
|--------|--------|
| ✅ | Tabla en README: métricas retrieval estrategia A vs B |
| ✅ | Decisión final de estrategia con trade-offs y números (`header_based` en producción) |
| ✅ | README: modelo de embeddings, dimensión, Pinecone, método híbrido |
| ✅ | README: resultados de evals (retrieval + groundedness) |
| ✅ | README: limitaciones conocidas |
| ⬜ | Probar ingesta desde cero en clone limpio (checklist entrega) |

---

## 9. Bonus y extras (no obligatorio para aprobar)

| Estado | Tarea |
|--------|--------|
| ⬜ | ⭐ **Rechazo honesto** (preguntas fuera de corpus + métrica en runner + README) |
| ⬜ | ⭐ Re-ranking con cross-encoder (delta de métricas + latencia) |
| ⬜ | ⭐ Query rewriting / multi-query |
| ⬜ | ⭐ UI mínima (Streamlit) con citas navegables |
| ⬜ | Registro opcional `data/metrics.jsonl` por consulta (tokens, latencia, costo) — estilo M1 |

---

## 10. Checklist rápido de entrega (consigna)

| Estado | Ítem |
|--------|------|
| ✅ | API keys por entorno, no en código |
| ✅ | Ingesta de cero con un comando **por estrategia** (`header_based` + `fixed_overlap`) |
| 🔶 | Consulta con JSON válido y citas reales (`header_based` híbrido + LLM OK) |
| ✅ | Evals corridas ×2 estrategias → números en README |
| 🔶 | Repo autocontenido: documentado en README; falta prueba formal en clone limpio |

---

## Orden sugerido para lo que sigue

1. **README** §8: pegar tabla desde `evals/chunking_comparison.json` + decisión de estrategia
2. README: embeddings, Pinecone, híbrida, limitaciones
3. Push a GitHub + prueba en clone limpio (§1, §10)
4. §2: revisión corpus vs material Henry