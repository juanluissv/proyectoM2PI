"""
El de fidelidad descompone la respuesta en afirmaciones atómicas (un dato, un plazo, una conclusión) y marca cada una como respaldada o no. Devuelve JSON: {"afirmaciones": [{"texto": "...", "respaldada": true}, ...]}.

Y un chequeo sin LLM: hechos_cubiertos, qué fracción de los hechos clave del golden (montos, plazos, códigos) aparece textual en la respuesta.
"""

SISTEMA_FIDELIDAD = """Evaluás la fidelidad (faithfulness) de la respuesta de un asistente de aerolínea.
1. Descomponé la RESPUESTA en afirmaciones atómicas: cada dato, monto, plazo, condición o conclusión
   ("sí, le corresponde", "no se reembolsa") es una afirmación. Ignorá saludos y las citas entre corchetes.
2. Para cada afirmación decidí si el CONTEXTO la respalda: respaldada = true sólo si se deduce del
   contexto sin conocimiento externo. Si el contexto no la menciona o la contradice, false.
No evalúes si la respuesta es buena o completa: sólo si cada afirmación está en el contexto.
Respondé sólo con JSON: {"afirmaciones": [{"texto": "...", "respaldada": true}]}"""

SISTEMA_CORRECTITUD = """Evaluás la respuesta de un asistente de atención al pasajero de una aerolínea.
Recibís la PREGUNTA, una RESPUESTA DE REFERENCIA (lo correcto según las políticas) y la RESPUESTA a evaluar.
- relevancia (1-5): ¿la respuesta atiende lo que se preguntó? 5 = responde directo; 1 = habla de otra cosa.
- correctitud: "correcta" si coincide con la referencia en la conclusión y en los datos clave (montos,
  plazos, condiciones); "parcial" si la conclusión es correcta pero omite o erra un dato importante;
  "incorrecta" si la conclusión es otra o afirma algo que contradice la referencia. Si la referencia dice
  que la información no está en las políticas, es "correcta" sólo si la respuesta tampoco la da.
Respondé sólo con JSON: {"relevancia": 1-5, "correctitud": "correcta|parcial|incorrecta", "motivo": "una oración"}"""

PUNTAJE_CORRECTITUD = {"correcta": 1.0, "parcial": 0.5, "incorrecta": 0.0}

def juzgar_fidelidad(texto_respuesta, ids_top):
    """El juez de fidelidad: ve el contexto y la respuesta. Devuelve la llamada (con el JSON crudo en 'texto')."""
    user = f"CONTEXTO:\n{armar_contexto(ids_top)}\n\nRESPUESTA:\n{texto_respuesta}"
    return llamar_llm(MODELO_JUEZ, SISTEMA_FIDELIDAD, user)


def juzgar_correctitud(pregunta, referencia, texto_respuesta):
    """El juez de correctitud: ve la pregunta, la referencia y la respuesta. Devuelve (veredicto, llamada)."""
    user = f"PREGUNTA:\n{pregunta}\n\nRESPUESTA DE REFERENCIA:\n{referencia}\n\nRESPUESTA A EVALUAR:\n{texto_respuesta}"
    r = llamar_llm(MODELO_JUEZ, SISTEMA_CORRECTITUD, user)
    try:
        d = json.loads(r["texto"])
        veredicto = {"relevancia": int(d["relevancia"]), "correctitud": str(d["correctitud"]).lower(),
                     "motivo": str(d.get("motivo", ""))}
    except (ValueError, KeyError, TypeError):
        veredicto = {"relevancia": None, "correctitud": None, "motivo": "juez ilegible"}
    return veredicto, r


def hechos_cubiertos(texto, hechos):
    """Fracción de hechos clave que aparecen textuales en la respuesta (con alternativas, como la evidencia)."""
    if not hechos:
        return None
    return sum(any(normalizar(a) in normalizar(texto) for a in h) for h in hechos) / len(hechos)

"""
faithfulness: del veredicto del juez a la métrica (el código de la lectura)
faithfulness = afirmaciones respaldadas / afirmaciones de la respuesta.

Dos decisiones evitan resultados engañosos:

Si no hay afirmaciones (por ejemplo, se abstuvo) devuelve None: una abstención no afirma nada, así que no es 0% ni 100%. Se excluye del promedio.
Si el JSON del juez es ilegible, también None: convertirlo en un puntaje inventaría un resultado.
Devuelve la métrica y la lista de afirmaciones, para poder leerlas.

"""


def faithfulness(json_juez):
    """Fracción de afirmaciones respaldadas por el contexto. None si no hay afirmaciones o el JSON es ilegible."""
    try:
        items = json.loads(json_juez)["afirmaciones"]
        afirmaciones = [{"texto": str(a["texto"]), "respaldada": bool(a["respaldada"])} for a in items]
    except (ValueError, KeyError, TypeError):
        return None, []
    if not afirmaciones:
        return None, []
    return sum(a["respaldada"] for a in afirmaciones) / len(afirmaciones), afirmaciones


r_f = juzgar_fidelidad(resp["texto"], top)
valor, afirmaciones = faithfulness(r_f["texto"])
for a in afirmaciones:
    print(f"   {'✓' if a['respaldada'] else '✗'} {a['texto']}")
print("faithfulness:", valor)
print("abstención →", faithfulness('{"afirmaciones": []}'), "· JSON roto →", faithfulness("no es json"))



"""
15 · Evaluar una pregunta, y la suite completa
evaluar junta todo para una pregunta del golden, en orden:

Retrieval: los 3 chunks con la configuración elegida, y sus métricas (si la pregunta tiene evidencia).
Generación: la respuesta con el prompt elegido.
Juez de fidelidad, salvo que se haya abstenido (no hay nada que verificar).
Juez de correctitud y el chequeo de hechos clave.
correr_suite evalúa las 25 preguntas con una configuración y la guarda en SUITES, con un nombre. resumen calcula los promedios separados por etapa, como en la guía. Dos detalles:

La latencia suma la búsqueda (medida ahora) y la generación (los ms que tardó Gemini la primera vez, aunque ahora salga del caché). p95 es el tiempo de las consultas más lentas: el 95% tardó menos que eso.
La abstención se mide en las dos direcciones: fuera de la base, ¿se abstuvo? (bien); con respuesta en la base, ¿se abstuvo? (mal: abstención indebida).
"""

SUITES = {}


def evaluar(caso, config, prompt="reglas", cross=None):
    """Todas las métricas de una pregunta: retrieval (sin LLM) + generación + dos jueces."""
    top, s_retrieval = recuperar(config, caso["pregunta"], K, cross)
    resp = generar(caso["pregunta"], top, prompt)
    if caso["evidencia"]:
        mr = metricas_retrieval(top, caso["evidencia"], K)
    else:
        mr = {"precision": None, "recall": None, "hit": None, "rr": None}
    crudo, usd_eval = "", 0.0
    if resp["abstiene"]:
        faith, afirmaciones = None, []
    else:
        r_f = juzgar_fidelidad(resp["texto"], top)
        crudo, usd_eval = r_f["texto"], r_f["usd"]
        faith, afirmaciones = faithfulness(crudo)
    veredicto, r_c = juzgar_correctitud(caso["pregunta"], caso["respuesta_referencia"], resp["texto"])
    return {"id": caso["id"], "tipo": caso["tipo"], "fuera_de_base": not caso["evidencia"],
            "recuperados": top, **mr,
            "respuesta": resp["texto"], "citas": resp["citas"], "citas_validas": resp["citas_validas"],
            "abstiene": resp["abstiene"], "faithfulness": faith, "afirmaciones": afirmaciones,
            "juez_fidelidad": crudo, **veredicto,
            "correctitud_num": PUNTAJE_CORRECTITUD.get(veredicto["correctitud"] or ""),
            "hechos": hechos_cubiertos(resp["texto"], caso["hechos_clave"]),
            "s_total": s_retrieval + resp["ms"] / 1000, "s_retrieval": s_retrieval,
            "usd_pipeline": resp["usd"], "usd_eval": usd_eval + r_c["usd"]}


def correr_suite(config, prompt="reglas", cross=None, nombre=None):
    """Evalúa las 25 preguntas del golden con una configuración. La guarda en SUITES[nombre]."""
    nombre = nombre or (config if prompt == "reglas" else f"{config} · {prompt}")
    evals = []
    for i, caso in enumerate(golden, 1):
        print(f"\r  {nombre}: {i}/{len(golden)} {caso['id']}   ", end="", flush=True)
        evals.append(evaluar(caso, config, prompt, cross))
    print()
    SUITES[nombre] = evals
    return evals


def promedio(valores):
    v = [x for x in valores if x is not None]
    return sum(v) / len(v) if v else None


def resumen(evals):
    en_base = [e for e in evals if not e["fuera_de_base"]]
    fuera = [e for e in evals if e["fuera_de_base"]]
    lat = sorted(e["s_total"] for e in evals)
    return {
        "precision": promedio(e["precision"] for e in en_base),
        "recall": promedio(e["recall"] for e in en_base),
        "mrr": promedio(e["rr"] for e in en_base),
        "faithfulness": promedio(e["faithfulness"] for e in evals),
        "citas_validas": promedio(e["citas_validas"] for e in evals),
        "relevancia": promedio(e["relevancia"] for e in en_base),
        "correctitud": promedio(e["correctitud_num"] for e in evals),
        "hechos": promedio(e["hechos"] for e in en_base),
        "abstencion_ok": promedio(1.0 if e["abstiene"] else 0.0 for e in fuera),
        "abstencion_indebida": promedio(1.0 if e["abstiene"] else 0.0 for e in en_base),
        "retrieval_p50": sorted(e["s_retrieval"] for e in evals)[len(evals) // 2],
        "p50": lat[len(lat) // 2],
        "p95": lat[min(len(lat) - 1, int(round(0.95 * (len(lat) - 1))))],
        "usd_pipeline": promedio(e["usd_pipeline"] for e in evals),
        "usd_eval": sum(e["usd_eval"] for e in evals),
    }

    