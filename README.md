# Nubbix Assist — RAG interno (Módulo 2)

Asistente de conocimiento para empleados de **Nubbix** que responde **solo** con documentación oficial (políticas HR, manual IT, procesos Finance). El flujo es **RAG**: recuperación de fragmentos + generación con LLM. La recuperación por defecto es **híbrida** (BM25 léxico + búsqueda vectorial en **Pinecone** + fusión **RRF**). Las respuestas van en **JSON** con citas `[chunk_id]` y se evalúan por separado **retrieval** (precision/recall) y **generación** (faithfulness / groundedness).

**Proyecto Integrador — AI Engineering, Módulo 2**

---

## 1. Requisitos e instalación

### Requisitos

| Requisito | Detalle |
|-----------|---------|
| Python | **3.10+** (recomendado 3.11 o 3.12) |
| Cuentas API | **OpenAI** (embeddings + chat + juez de evals) y **Pinecone** (índices serverless) |
| Red | Acceso a `api.openai.com` y API de Pinecone |
| Sistema | macOS, Linux o Windows con `python3` en PATH |
| Corpus | Tres Markdown en `data/corpus/` (incluidos en el repo; deben coincidir con el material del curso) |

### Instalación en una máquina nueva

Desde la raíz del proyecto (`proyectoM2PI/`):

```bash
# 1. Obtener el código
git clone <url-de-tu-repo>
cd proyectoM2PI

# 2. Entorno virtual
python3 -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate

# 3. Dependencias
pip install -r requirements.txt

# 4. Variables de entorno (nunca commitear .env)
cp .env.example .env
```

Editá `.env` y completá al menos:

| Variable | Obligatoria | Uso |
|----------|-------------|-----|
| `OPENAI_API_KEY` | Sí | Embeddings, respuesta del asistente, juez de faithfulness |
| `PINECONE_API_KEY` | Sí | Crear índices y consultas vectoriales |
| `PINECONE_INDEX_HEADER_BASED` | No (hay default) | Default: `nubbix-header-based` |
| `PINECONE_INDEX_FIXED_OVERLAP` | No | Default: `nubbix-fixed-overlap` |
| `EMBEDDING_MODEL` | No | Default: `text-embedding-3-small` |
| `EMBEDDING_DIMENSION` | No | Default: `1536` (debe coincidir con el índice) |
| `OPENAI_MODEL` | No | Chat en consulta; default `gpt-4o-mini` |
| `OPENAI_JUDGE_MODEL` | No | Juez en evals; default = `OPENAI_MODEL` |
| `HYBRID_CANDIDATES` | No | Candidatos por ramo antes de RRF; default `20` |
| `RRF_K` | No | Constante RRF; default `60` |

`GEMINI_API_KEY` figura en `.env.example` como referencia del curso; **esta entrega no usa Gemini** en la consulta.

### Verificar el corpus

Deben existir:

```
data/corpus/hr_policies.md
data/corpus/it_manual.md
data/corpus/finance_processes.md
```

Si clonás el repo y estos archivos ya están, no hace falta copiarlos de nuevo.

---

## 2. Guía rápida: correr todo desde cero

Orden recomendado para un revisor o para probar en otra PC (con `.env` configurado):

```bash
source .venv/bin/activate

# A) Crear índices Pinecone serverless (una vez por cuenta/proyecto)
python -m ingest.create_indexes

# B) Ingestar ambas estrategias (embed + upsert; genera ingest/chunks.jsonl)
python -m ingest.ingest --strategy header_based    # → 18 vectores
python -m ingest.ingest --strategy fixed_overlap   # → 21 vectores

# C) Una consulta de prueba (híbrido + LLM, estrategia por defecto header_based)
python -m src.query -q "¿Hasta qué día cargo rendiciones en ExpenseHub?" --pretty

# D) Solo retrieval (sin costo de respuesta)
python -m src.query -q "¿Cuántos días de vacaciones tengo?" --retrieval-only --pretty

# E) Evaluaciones (requieren API; la suite completa tarda varios minutos)
python -m evals.runner --strategy header_based --output evals/header_based.json
python -m evals.runner --strategy fixed_overlap --output evals/fixed_overlap.json
python -m evals.compare_runs evals/header_based.json evals/fixed_overlap.json \
  --output evals/chunking_comparison.json
```

**Notas para el revisor:**

- **Ingesta y consulta están desacopladas**: Pinecone guarda los vectores; las consultas no re-ingieren.
- **BM25** se arma en memoria al consultar, leyendo los mismos chunks que `chunk_corpus()` para la estrategia elegida (no hay archivo BM25 en disco).
- Tras `ingest`, `ingest/chunks.jsonl` refleja la **última** estrategia ingestada; para inspeccionar chunking sin indexar: `python -m ingest.chunking --strategy header_based`.
- Los JSON grandes en `evals/*.json` son **reportes** opcionales; podés regenerarlos con los comandos de la sección 6.

---

## 3. Estructura del repositorio

```
proyectoM2PI/
├── README.md                 # Este documento
├── requirements.txt          # openai, pinecone, python-dotenv, PyYAML, …
├── .env.example              # Plantilla de secretos (copiar a .env)
├── .gitignore
│
├── data/
│   └── corpus/               # Corpus fijo del enunciado (3 .md)
│
├── ingest/                   # Pipeline de ingesta → Pinecone
│   ├── chunking.py           # Estrategias header_based y fixed_overlap
│   ├── embeddings.py         # Embeddings OpenAI por lotes
│   ├── pinecone_setup.py     # Clientes, nombres de índice, ensure_indexes
│   ├── create_indexes.py     # CLI: crear índices serverless
│   ├── ingest.py             # CLI: chunk → embed → upsert
│   ├── chunks.jsonl          # Export de metadatos (última ingest)
│   └── chunks.md             # Vista humana de chunks (última ingest)
│
├── src/                      # Consulta RAG (recuperación + generación)
│   ├── query.py              # CLI principal run_query / main
│   ├── hybrid.py             # BM25 + vector + RRF + retrieve_hybrid
│   ├── bm25.py               # Índice léxico in-memory
│   └── prompts_loader.py     # Carga prompts/*.yaml
│
├── prompts/
│   ├── generation.yaml         # Sistema + reglas + plantilla con Context
│   └── groundedness.yaml       # Prompt del juez LLM-as-judge (evals)
│
├── evals/
│   ├── dataset.jsonl           # Golden dataset (26 preguntas)
│   ├── runner.py               # CLI evaluación retrieval + generación
│   ├── metrics_retrieval.py    # precision@k, recall@k, hit, MRR
│   ├── faithfulness.py         # Juez + métricas de citas/hechos
│   ├── compare_runs.py         # Tabla comparativa entre dos JSON de runner
│   ├── header_based.json       # Último run completo estrategia A (opcional en repo)
│   ├── fixed_overlap.json      # Último run completo estrategia B
│   └── chunking_comparison.json  # Resumen A vs B para el README
│
├── instructions/               # Enunciado, guías del curso, scripts de referencia
└── agentConversations/         # Notas de desarrollo con agente (no requerido para correr)
```

---

## 4. Cómo se conectan los módulos

```mermaid
flowchart TB
  subgraph data [data/corpus]
    MD[hr / it / finance .md]
  end

  subgraph ingest [ingest/]
    CH[chunking.py]
    EM[embeddings.py]
    PC[pinecone_setup.py]
    ING[ingest.py]
  end

  subgraph pinecone [Pinecone cloud]
    IDX_A[nubbix-header-based]
    IDX_B[nubbix-fixed-overlap]
  end

  subgraph src_mod [src/]
    HY[hybrid.py + bm25.py]
    QY[query.py]
    PL[prompts_loader.py]
  end

  subgraph prompts [prompts/]
    GEN[generation.yaml]
    GRD[groundedness.yaml]
  end

  subgraph evals_mod [evals/]
    DS[dataset.jsonl]
    RUN[runner.py]
    MR[metrics_retrieval.py]
    FF[faithfulness.py]
  end

  MD --> CH
  CH --> ING
  EM --> ING
  PC --> ING
  ING --> IDX_A
  ING --> IDX_B

  MD --> CH
  CH --> HY
  IDX_A --> HY
  IDX_B --> HY
  HY --> QY
  GEN --> QY
  PL --> QY

  DS --> RUN
  QY --> RUN
  MR --> RUN
  GRD --> FF
  FF --> RUN
```

| Paso | Qué pasa |
|------|-----------|
| **Ingesta** | `chunk_corpus(strategy)` lee `data/corpus/`, produce lista de `Chunk` → `embed_texts` → `upsert` en el índice Pinecone de esa estrategia. Metadatos (`doc`, `seccion`, `estrategia`, texto en metadata) viajan con cada vector. |
| **Consulta** | `run_query` llama `retrieve_hybrid` (o solo vector): embed de la pregunta, top candidatos BM25 y vectoriales, **RRF**, fetch de textos desde metadatos Pinecone → `generation.yaml` arma el prompt → OpenAI chat → JSON con `system_answer` y `chunks_related`. |
| **Evals** | Por cada fila de `dataset.jsonl`, el runner usa **el mismo** `run_query` que producción; métricas de retrieval usan subcadenas `evidencia`; generación usa el juez en `faithfulness.py` + `groundedness.yaml`. |

---

## 5. Ingesta (`ingest/`)

### `chunking.py`

- **`header_based`**: un chunk por sección `##` del Markdown (cuerpo completo; rutas `header_path` en el texto embeddeado). **18 chunks** en el corpus actual.
- **`fixed_overlap`**: documento linealizado por secciones, ventanas de **512** caracteres, **overlap 80**, corte en límite de palabra. **21 chunks** (≥20 exigido por consigna).
- Exporta `pinecone_upsert_record(chunk)` (id estable: `archivo.md_N`).
- CLI de revisión: `python -m ingest.chunking --strategy header_based|fixed_overlap`.

### `embeddings.py`

- `embed_texts(client, texts)` — modelo `EMBEDDING_MODEL`, lotes de 100.

### `pinecone_setup.py`

- Carga `.env`, clientes OpenAI/Pinecone, mapa estrategia → nombre de índice, `ensure_indexes()` (cosine, dim 1536, serverless AWS `us-east-1` por defecto).

### `create_indexes.py` / `ingest.py`

```bash
python -m ingest.create_indexes          # Crea nubbix-header-based y nubbix-fixed-overlap si no existen
python -m ingest.ingest --strategy header_based
python -m ingest.ingest --strategy fixed_overlap
```

`ingest` puede volver a ejecutarse tras cambios en corpus o chunking; hace **upsert** por `chunk_id` (idempotente en la práctica).

---

## 6. Consulta (`src/`)

### Recuperación híbrida (`hybrid.py`, `bm25.py`)

1. **Vector**: embedding de la pregunta → `index.query(top_k=HYBRID_CANDIDATES)`.
2. **BM25**: sobre textos de `chunk_corpus(strategy)` en RAM (`bm25.py`).
3. **RRF**: `fusion_rrf([ranking_vector, ranking_bm25], k=RRF_K)` → orden final → `top_k` chunks (default **3**).

Flags en CLI:

| Flag | Efecto |
|------|--------|
| `--vector-only` | Solo Pinecone, sin BM25/RRF |
| `--retrieval-only` | Sin LLM; útil para depurar retrieval |
| `--strategy fixed_overlap` | Usa índice `nubbix-fixed-overlap` |
| `--top-k N` | Chunks finales tras fusión |

### Generación (`query.py` + `prompts/generation.yaml`)

- Carga reglas y plantilla desde YAML (`prompts_loader.py`).
- Pide citar `[chunk_id]` y abstenerse si no hay contexto.
- Modelo chat: `OPENAI_MODEL` o `gpt-4o-mini`.

Ejemplo:

```bash
python -m src.query -q "¿Cuánta plata me dan por internet en casa?" --pretty
```

Salida JSON (contrato):

```json
{
  "user_question": "...",
  "system_answer": "... [hr_policies.md_1]",
  "chunks_related": [
    {
      "chunk_id": "hr_policies.md_1",
      "source": "hr_policies.md",
      "content": "...",
      "score": 0.031
    }
  ]
}
```

Con `--retrieval-only`, `system_answer` va vacío y solo aparecen los chunks.

---

## 7. Evaluaciones (`evals/`)

### `dataset.jsonl`

- **26** preguntas: `directa`, `sinonimo`, `codigo`, `multi_doc`, `hard_negative`, `fuera_de_base` (R-24, R-25).
- Cada fila: `pregunta`, `evidencia` (subcadenas para retrieval), `expected_chunks.header_based` y `expected_chunks.fixed_overlap`, `hechos_clave`, `fuera_de_base`.

### `runner.py`

Separa **retrieval** y **generación** (consigna del módulo):

```bash
python -m evals.runner --strategy header_based --retrieval-only
python -m evals.runner --strategy fixed_overlap --output evals/fixed_overlap.json
python -m evals.runner --generation-only --limit 5   # muestra rápida
python -m evals.runner --skip-judge                   # sin juez LLM
```

### Métricas

| Módulo | Métricas |
|--------|----------|
| `metrics_retrieval.py` | precision@k, recall@k, hit@k, MRR sobre texto recuperado vs `evidencia` |
| `faithfulness.py` | Juez atomic claims; `citas_validas`, `hechos_cubiertos`, detección de abstención |

### `compare_runs.py`

Compara dos salidas `--output` del runner (mismo dataset, mismos `top_k`).

---

## 8. Prompts (`prompts/`)

| Archivo | Consumido por | Rol |
|---------|---------------|-----|
| `generation.yaml` | `src/query.py` | Instrucciones de respuesta anclada al Context + citas |
| `groundedness.yaml` | `evals/faithfulness.py` | Juez: cada afirmación ¿respaldada por los chunks recuperados? |

Los textos del asistente **no están hardcodeados** en Python; se editan en YAML.

---

## 9. Decisiones técnicas

### Embeddings

| Campo | Valor |
|-------|--------|
| Modelo | `text-embedding-3-small` |
| Dimensiones | **1536** |
| Métrica en Pinecone | **cosine** |

### Vector database

| Campo | Valor |
|-------|--------|
| Motor | **Pinecone** (serverless) |
| Índices | `nubbix-header-based`, `nubbix-fixed-overlap` (un índice por estrategia) |
| Región / cloud | `aws` / `us-east-1` (configurable en `.env`) |

### Búsqueda híbrida

| Campo | Valor |
|-------|--------|
| Léxico | **BM25** sobre chunks en memoria |
| Vectorial | Top `HYBRID_CANDIDATES` (=20) en Pinecone |
| Fusión | **RRF** con `RRF_K=60` |
| `top_k` en producción y evals | **3** |

### Estrategias de chunking

| Estrategia | Idea | Parámetros | Chunks |
|------------|------|------------|--------|
| **header_based** (A) | Un fragmento por sección `##`; contexto semántico por política | Sección Markdown completa | **18** |
| **fixed_overlap** (B) | Ventana fija con solapamiento; más fragmentos, texto mezclado en bordes | 512 chars, overlap 80 | **21** |

---

## 10. Comparación de chunking y decisión

Condiciones: `evals/dataset.jsonl`, `top_k=3`, modo **hybrid_rrf**, mismas métricas en `evals/metrics_retrieval.py` y juez en `evals/faithfulness.py`. Fuente: `evals/chunking_comparison.json`.

| Métrica | header_based | fixed_overlap |
|---------|--------------|---------------|
| Precision@k | 36.1% | **43.1%** |
| Recall@k | 100% | 100% |
| Hit@k | 100% | 100% |
| MRR | 97.9% | 97.9% |
| hit_expected_chunks | 100% | 100% |
| Faithfulness (juez) | **100%** | 97.9% |
| hechos_cubiertos | 95.8% | 95.8% |
| citas_validas | 100% | 100% |
| abstencion_ok_fuera | 100% | 100% |

**Interpretación:** con una sola pieza de `evidencia` y `k=3`, precision@k suele ser baja aunque recall sea perfecto (dos de tres slots son “vecinos” no anotados). `fixed_overlap` sube precision al densificar señal útil en cada ventana; mezcla secciones en los bordes y en un caso (**R-23**, VPN) el modelo extrapoló “café del edificio”, bajando faithfulness.

**Decisión:** estrategia en producción del asistente → **`header_based`**.

- Chunks alineados a secciones oficiales → citas más estables y **faithfulness 100%** en el golden.
- Trade-off aceptado: precision@k algo menor que `fixed_overlap` en el mismo corpus pequeño.

`fixed_overlap` queda como contraste experimental documentado con los mismos números.

---

## 11. Resultados de evaluación (detalle)

### Retrieval y generación por estrategia

Reportes completos (por pregunta): `evals/header_based.json`, `evals/fixed_overlap.json`.

| Estrategia | faithfulness | abstencion_indebida (en base) |
|------------|--------------|-------------------------------|
| header_based | 1.0 | 0% |
| fixed_overlap | 0.979 | 0% |

### Bonus: rechazo honesto

Preguntas **fuera_de_base** (estacionamiento, guardería): el asistente debe no inventar. En ambos runs: **abstencion_ok_fuera = 100%** (R-24, R-25).

---

## 12. Golden dataset (resumen)

Archivo: `evals/dataset.jsonl`.

| Tipo | Cantidad aprox. | Notas |
|------|-----------------|--------|
| directa | 9 | Fact literal en un doc |
| sinonimo | 4 | Paráfrasis |
| codigo | 4 | Slack, ExpenseHub, tickets |
| multi_doc | 3 | HR + IT + Finance |
| hard_negative | 4 | Misma sección, respuesta distinta |
| fuera_de_base | 2 | Sin evidencia en corpus |

---

## 13. Limitaciones conocidas

- **Corpus cerrado**: solo 3 documentos; temas no listados deben abstenerse (puede recuperar chunks tangenciales igual).
- **BM25 en memoria**: se reconstruye al procesar; depende de que `chunking.py` coincida con lo indexado en Pinecone.
- **Costo/latencia evals**: suite completa = ~26 × (retrieval + respuesta + juez) llamadas OpenAI.
- **hechos_clave**: chequeo léxico simple (p. ej. `$45,000` vs `45.000` puede marcar 0 aunque la respuesta sea correcta).
- **Sin Gemini en query** en esta versión; solo OpenAI.
- **Pinecone**: requiere cuenta propia; índices en la nube, no incluidos en el repo.

---

## 14. Carpeta `instructions/` y otros

| Ruta | Uso |
|------|-----|
| `instructions/steps.md` | Checklist de avance del proyecto |
| `instructions/*.txt`, `*.py` | Referencias del curso (precision/recall, groundedness, BM25, RRF) |
| `agentConversations/` | Registro de sesiones de desarrollo; no interviene en el runtime |

---

## 15. Checklist de entrega

- [x] API keys solo en `.env`, nunca en el código
- [x] Ingesta de cero con un comando **por estrategia** → índices Pinecone
- [x] Consulta con JSON válido y citas a `chunk_id` reales
- [x] Evals corridas sobre **ambas** estrategias; números en este README y en `evals/chunking_comparison.json`
- [x] Repo autocontenido: clonar → `pip install` → `.env` → `create_indexes` → `ingest` → `src.query` (sin pasos no documentados)

---

## 16. Criterios de evaluación (rúbrica)

Aprobación: **70/100**; destacado: **81–100**.

| Categoría | Qué se evalúa |
|-----------|----------------|
| Ingesta y reproducibilidad | Pipeline por comando, Pinecone, híbrida BM25 + vectorial |
| Chunking | Dos estrategias comparadas con decisión basada en números |
| Retrieval | Golden ≥25, precision/recall separados de generación |
| Groundedness | JSON con citas + juez automatizado |
| Código y README | Módulos `ingest/`, `src/`, `evals/`, documentación reproducible |

**Extra credit (no implementado aquí):** re-ranking cross-encoder, query rewriting, UI Streamlit.

---

## Licencia

Proyecto académico — Módulo 2 AI Engineering (Henry / Nubbix Assist).