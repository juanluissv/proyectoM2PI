

"""
recuperar devuelve los k chunks que van al LLM según la configuración, y cuánto tardó:

vectorial: sólo embeddings (C1).
hibrida: vectorial + BM25 con RRF (C3). Es la de producción desde C3.
hibrida+rerank: 20 candidatos de la híbrida, reordenados por el cross-encoder (C4).
hibrida+rerank-10: lo mismo con 10 candidatos: más rápido (lo usamos en la Parte 4).
k = 3: son los chunks que recibe el LLM para responder (como en el repo).
"""


def recuperar(config, pregunta, k=K, cross=None):
    """Los k chunks que recibe el LLM con esta configuración, y cuánto tardó la búsqueda (segundos)."""
    t0 = time.perf_counter()
    if config == "vectorial":
        top = buscar_vectorial(pregunta, k)
    elif config == "hibrida":
        top = buscar_hibrida(pregunta, k)
    else:                                                       # hibrida+rerank (20 o 10 candidatos)
        n = 10 if config.endswith("-10") else CANDIDATOS
        candidatos = buscar_hibrida(pregunta, n)
        top = [i for i, _ in reordenar(cross or cross_cpu, pregunta, candidatos, k)[0]]
    return top, time.perf_counter() - t0


top, s = recuperar("hibrida", golden[0]["pregunta"])
print(golden[0]["pregunta"], "→", top, f"({s * 1000:.0f} ms)")


"""
metricas_retrieval
Recibe los ids que van al LLM, la evidencia de la pregunta y k:

precision = chunks del top-k que cubren alguna pieza / k. Se divide por k, no por la cantidad que se recuperó: si se recuperan menos de k, dividir por menos inflaría la precision (un error común de la guía).
recall = piezas cubiertas / piezas necesarias.
hit y rr: si apareció alguna, y 1 / el puesto de la primera.

"""


def metricas_retrieval(ranking, evidencia, k):
    """precision@k, recall@k, hit@k y rr de una pregunta, contra su evidencia etiquetada."""
    top = ranking[:k]
    relevantes = sum(es_relevante(i, evidencia) for i in top)
    cubiertas = sum(any(cubre(texto_de[i], pieza) for i in top) for pieza in evidencia)
    primera = posicion(top, evidencia)
    return {"precision": relevantes / k, "recall": cubiertas / len(evidencia),
            "hit": 1.0 if primera else 0.0, "rr": 1 / primera if primera else 0.0}


c = caso_de["R-02"]
top, _ = recuperar("hibrida", c["pregunta"])
print(c["pregunta"])
for p, i in enumerate(top, 1):
    print(f"   {p}. {'✓' if es_relevante(i, c['evidencia']) else ' '} {i:<16} {titulo_de[i]}")
print(metricas_retrieval(top, c["evidencia"], K))


"""
Los tres pipelines sobre el golden (k = 3)
Las 22 preguntas con evidencia (las 3 fuera de la base no tienen nada que buscar). Tres tablas:

El promedio por pipeline, con la latencia típica (p50) de la búsqueda.
El recall por tipo de pregunta: el promedio esconde dónde falla.
Pregunta por pregunta (recall; ✗ = ninguna evidencia en el top-k). La flecha ← marca las que cambian entre pipelines.
El re-ranking en CPU tarda unos segundos por pregunta: la celda puede tardar 1-2 minutos.

"""

PIPELINES = ["vectorial", "hibrida", "hibrida+rerank"]


def medir_retrieval(k=K, pipelines=PIPELINES):
    por_config = {}
    for config in pipelines:
        filas = []
        for i, c in enumerate(con_evidencia, 1):
            print(f"\r  {config}: {i}/{len(con_evidencia)}", end="", flush=True)
            top, s = recuperar(config, c["pregunta"], k)
            filas.append({**metricas_retrieval(top, c["evidencia"], k), "s": s})
        print()
        por_config[config] = filas
    n = len(con_evidencia)

    print(f"\n{'config':<18}{f'precision@{k}':>13}{f'recall@{k}':>11}{f'hit@{k}':>8}{'MRR':>7}{'p50 s':>8}")
    print("-" * 65)
    for config, filas in por_config.items():
        prom = {m: sum(f[m] for f in filas) / n for m in ("precision", "recall", "hit", "rr")}
        p50 = sorted(f["s"] for f in filas)[n // 2]
        print(f"{config:<18}{prom['precision']:>13.0%}{prom['recall']:>11.0%}{prom['hit']:>8.0%}"
              f"{prom['rr']:>7.2f}{p50:>8.2f}")

    print(f"\nrecall@{k} por tipo de pregunta:")
    print(f"  {'tipo':<15}{'n':>3}" + "".join(f"{c:>17}" for c in pipelines))
    for tipo in dict.fromkeys(c["tipo"] for c in con_evidencia):
        pos = [j for j, c in enumerate(con_evidencia) if c["tipo"] == tipo]
        print(f"  {tipo:<15}{len(pos):>3}" + "".join(
            f"{sum(por_config[cfg][j]['recall'] for j in pos) / len(pos):>17.0%}" for cfg in pipelines))

    print(f"\nPor pregunta (recall@{k}; ✗ = ninguna evidencia en el top-{k}; ← cambia entre pipelines):")
    print(f"  {'id':<6}{'tipo':<15}" + "".join(f"{c:>17}" for c in pipelines))
    for j, c in enumerate(con_evidencia):
        celdas = ["✗" if por_config[cfg][j]["hit"] == 0 else f"{por_config[cfg][j]['recall']:.0%}" for cfg in pipelines]
        print(f"  {c['id']:<6}{c['tipo']:<15}" + "".join(f"{x:>17}" for x in celdas)
              + ("   ←" if len(set(celdas)) > 1 else ""))
    return por_config


retrieval_k3 = medir_retrieval(k=3)

"""
EXAMPLE OUTPUT:
con k=3

 vectorial: 22/22
  hibrida: 22/22
  hibrida+rerank: 22/22

config              precision@3   recall@3   hit@3    MRR   p50 s
-----------------------------------------------------------------
vectorial                   20%        50%     50%   0.39    0.10
hibrida                     27%        73%     77%   0.61    0.13
hibrida+rerank              35%        89%     91%   0.83    9.39

recall@3 por tipo de pregunta:
  tipo             n        vectorial          hibrida   hibrida+rerank
  simple           4             100%             100%             100%
  hard_negative    7              57%              86%             100%
  sinonimo         3              67%              67%             100%
  codigo           5               0%              40%              50%
  multi_doc        3              33%              67%             100%

Por pregunta (recall@3; ✗ = ninguna evidencia en el top-3; ← cambia entre pipelines):
  id    tipo                   vectorial          hibrida   hibrida+rerank
  R-01  simple                      100%             100%             100%
  R-02  hard_negative               100%             100%             100%
  R-03  hard_negative               100%             100%             100%
  R-04  hard_negative               100%             100%             100%
  R-05  hard_negative                  ✗                ✗             100%   ←
  R-06  sinonimo                       ✗                ✗             100%   ←
  R-07  simple                      100%             100%             100%
  R-08  codigo                         ✗              50%              50%   ←
  R-09  codigo                         ✗              50%                ✗   ←
  R-10  codigo                         ✗                ✗             100%   ←
  R-11  codigo                         ✗             100%             100%   ←
  R-12  codigo                         ✗                ✗                ✗
  R-13  multi_doc                      ✗             100%             100%   ←
  R-14  multi_doc                   100%             100%             100%
  R-15  simple                      100%             100%             100%
  R-16  sinonimo                    100%             100%             100%
  R-17  sinonimo                    100%             100%             100%
  R-18  hard_negative               100%             100%             100%
  R-19  hard_negative                  ✗             100%             100%   ←
  R-20  hard_negative                  ✗             100%             100%   ←
  R-21  simple                      100%             100%             100%
  R-22  multi_doc                      ✗                ✗             100%   ←
  """


"""
Cómo leerlo (Parte 1)
Números de la guía (text-embedding-3-small, k = 3). Los tuyos van a ser distintos, porque usamos MiniLM: lo que importa son las lecturas.

config	precision@3	recall@3	hit@3	MRR	p50 (s)
vectorial	35%	91%	95%	0,91	0,45
hibrida	32%	82%	86%	0,77	0,35
hibrida+rerank	35%	89%	91%	0,86	6,72
Una precision@3 baja no es una alarma. Casi todas las preguntas tienen la evidencia en un solo chunk: con k = 3, el máximo posible es 1/3 = 33%, aunque la búsqueda sea perfecta. La precision importa como costo (tokens de ruido que el LLM lee y se pagan) y como riesgo (distractores), no como nota.
El recall es la que más importa: lo que no llega al contexto, el modelo no lo puede usar. Fija el techo de todo lo que viene después.
Punto crítico: en la guía, la híbrida de C3 pierde contra la vectorial. En C3 ganaba en un set armado con códigos; acá, con preguntas más variadas, BM25 mete ruido. Ninguna decisión tomada con un set chico es definitiva: para eso existe el golden.
Por tipo: en la guía, el re-ranking empeora un hard negative (R-20) y la clase Y (R-09). Es lo que vimos en C4 (M-05 empeoraba), ahora medido.

Parte 2 · La generación y la faithfulness
Lectura → "Groundedness y faithfulness" y "Relevancia de respuesta" · Guía C5 → Ejercicio 2.

12 · El asistente responde (la "G" que se evalúa)
Es el generador del repo (orbitair/generacion.py). Recibe la pregunta y los 3 chunks del retrieval, y responde con Gemini Flash-Lite. El prompt tiene tres decisiones de diseño que después se evalúan:

Citas obligatorias: cada dato termina con el id del chunk que lo respalda, [POL-EQ-01#5.2]. Le sirven al pasajero (la fuente) y a la evaluación: ¿citó algo que de verdad recibió?
Abstención con una frase fija: si los fragmentos no alcanzan, responde exactamente ABSTENCION. Al ser fija, se detecta comparando texto, sin juez.
Sólo el contexto: nada de conocimiento externo. La política de OrbitAir no es la de "una aerolínea cualquiera".
También se define SISTEMA_INGENUO, el prompt "de primer intento", sin reglas. Lo usamos en la Parte 3.

generar devuelve la respuesta, las citas que encontró, si se abstuvo, qué fracción de las citas son válidas (apuntan a un chunk que estaba en el contexto), y los ms y USD de la llamada.
"""

