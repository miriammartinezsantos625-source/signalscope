"""
signal_detector.py — Detección de señales de farmacovigilancia (FAERS).

Una "señal" es un indicio estadístico de que un fármaco se asocia a un evento
adverso más de lo esperable. NO prueba causalidad: dice "esto merece revisión".

Se calcula sobre una tabla 2x2 de las notificaciones de FAERS:

                     Evento Y     NO evento Y
    Fármaco X            a             b
    Otros fármacos       c             d

Métricas:
  - PRR (Proportional Reporting Ratio) = [a/(a+b)] / [c/(c+d)]
  - ROR (Reporting Odds Ratio)         = (a*d) / (b*c)
  - Chi² = N*(ad - bc)² / [(a+b)(c+d)(a+c)(b+d)]

Criterio de señal (Evans 2001):  PRR ≥ 2  Y  Chi² ≥ 4  Y  a ≥ 3

Rigor estadístico añadido:
  - Intervalos de confianza al 95% del PRR y del ROR (van Puijenbroek 2002).
    Con pocos casos el intervalo es ancho (incertidumbre alta); con muchos,
    estrecho. Criterio más exigente: límite INFERIOR del ROR > 1.
  - Information Component (IC) = log2(observado/esperado), con su límite
    inferior IC025 (aproximación normal-Poisson; la versión rigurosa BCPNN es
    bayesiana y necesita toda la base, no solo estos 4 recuentos).
"""

import math


# Umbrales del criterio de Evans (2001)
PRR_MINIMO = 2.0
CHI2_MINIMO = 4.0
CASOS_MINIMOS = 3

# Valor z para el intervalo de confianza al 95% (distribución normal)
Z_95 = 1.96


def calculate_prr(a, b, c, d):
    """Proportional Reporting Ratio. Devuelve None si no se puede calcular."""
    expuestos = a + b          # total notificaciones del fármaco
    no_expuestos = c + d       # total notificaciones de los demás
    if expuestos == 0 or no_expuestos == 0 or c == 0:
        return None
    return (a / expuestos) / (c / no_expuestos)


def calculate_ror(a, b, c, d):
    """Reporting Odds Ratio. Devuelve None si hay división por cero."""
    if b == 0 or c == 0:
        return None
    return (a * d) / (b * c)


def calculate_chi2(a, b, c, d):
    """Chi-cuadrado (sin corrección de Yates, como en el criterio de Evans)."""
    n = a + b + c + d
    denominador = (a + b) * (c + d) * (a + c) * (b + d)
    if denominador == 0:
        return None
    return n * ((a * d - b * c) ** 2) / denominador


def calculate_prr_ci(a, b, c, d):
    """
    Intervalo de confianza al 95% del PRR (van Puijenbroek 2002).
    Devuelve (inferior, superior) o None si no se puede calcular.

    La incertidumbre se calcula sobre ln(PRR) (escala logarítmica, donde la
    distribución es ~simétrica) y luego se "deshace" el logaritmo con exp().
        SE(ln PRR) = sqrt(1/a - 1/(a+b) + 1/c - 1/(c+d))
    """
    prr = calculate_prr(a, b, c, d)
    if prr is None or a == 0 or c == 0:
        return None
    se = math.sqrt(1 / a - 1 / (a + b) + 1 / c - 1 / (c + d))
    return prr * math.exp(-Z_95 * se), prr * math.exp(Z_95 * se)


def calculate_ror_ci(a, b, c, d):
    """
    Intervalo de confianza al 95% del ROR (van Puijenbroek 2002).
    Devuelve (inferior, superior) o None si alguna celda es 0.
        SE(ln ROR) = sqrt(1/a + 1/b + 1/c + 1/d)
    """
    ror = calculate_ror(a, b, c, d)
    if ror is None or a == 0 or d == 0:
        return None
    se = math.sqrt(1 / a + 1 / b + 1 / c + 1 / d)
    return ror * math.exp(-Z_95 * se), ror * math.exp(Z_95 * se)


def calculate_ic(a, b, c, d):
    """
    Information Component: IC = log2(observado / esperado).
        observado = a
        esperado  = (a+b)*(a+c) / N      (lo que se esperaría si no hubiera asociación)
    IC = 0  -> notificado justo lo esperable; IC > 0 -> más de lo esperado.
    Devuelve None si no se puede calcular.
    """
    n = a + b + c + d
    esperado_num = (a + b) * (a + c)
    if a == 0 or esperado_num == 0 or n == 0:
        return None
    return math.log2((a * n) / esperado_num)


def calculate_ic025(a, b, c, d):
    """
    Límite inferior (2,5%) del IC mediante una APROXIMACIÓN normal-Poisson:
    tratamos el recuento observado 'a' como Poisson (Var(ln a) ≈ 1/a) y el
    valor esperado como fijo. IC025 > 0 sugiere señal.

    AVISO honesto: esto es una aproximación. La versión rigurosa de la OMS
    (BCPNN) usa la posterior bayesiana, que necesita toda la base de datos,
    no solo estos 4 recuentos. La usamos como indicador conservador.
    """
    ic = calculate_ic(a, b, c, d)
    if ic is None or a == 0:
        return None
    se = (1 / math.log(2)) * math.sqrt(1 / a)
    return ic - Z_95 * se


def evaluate_signal(a, b, c, d):
    """
    Calcula las tres métricas y aplica el criterio de Evans.
    Devuelve un diccionario con los valores y si es señal o no.
    """
    prr = calculate_prr(a, b, c, d)
    ror = calculate_ror(a, b, c, d)
    chi2 = calculate_chi2(a, b, c, d)
    prr_ci = calculate_prr_ci(a, b, c, d)
    ror_ci = calculate_ror_ci(a, b, c, d)
    ic = calculate_ic(a, b, c, d)
    ic025 = calculate_ic025(a, b, c, d)

    # Es señal solo si se cumplen las TRES condiciones de Evans
    es_senal = (
        prr is not None and prr >= PRR_MINIMO
        and chi2 is not None and chi2 >= CHI2_MINIMO
        and a >= CASOS_MINIMOS
    )

    # Criterio conservador adicional (van Puijenbroek): el límite INFERIOR del
    # intervalo de confianza del ROR supera 1, con al menos 3 casos.
    ror_signal = (
        ror_ci is not None and ror_ci[0] > 1 and a >= CASOS_MINIMOS
    )

    def _r(x, n=2):
        return round(x, n) if x is not None else None

    return {
        "a": a, "b": b, "c": c, "d": d,
        "prr": _r(prr),
        "ror": _r(ror),
        "chi2": _r(chi2),
        "prr_ci_low": _r(prr_ci[0]) if prr_ci else None,
        "prr_ci_high": _r(prr_ci[1]) if prr_ci else None,
        "ror_ci_low": _r(ror_ci[0]) if ror_ci else None,
        "ror_ci_high": _r(ror_ci[1]) if ror_ci else None,
        "ic": _r(ic),
        "ic025": _r(ic025),
        "is_signal": es_senal,
        "ror_signal": ror_signal,
    }


# ------------------------------------------------------------------
# Integración con openFDA: arma la tabla 2x2 con datos reales de FAERS
# ------------------------------------------------------------------

def _sanitizar_nombre(drug_name):
    """
    Limpia el nombre del fármaco antes de meterlo en la query de openFDA.
    El nombre se interpola dentro de ...medicinalproduct:"AQUÍ", así que una
    comilla doble o una barra invertida romperían la consulta. Las quitamos.
    """
    return (drug_name or "").replace('"', "").replace("\\", "").strip()


def _total_para(client, search):
    """
    Pregunta a openFDA cuántas notificaciones cumplen una búsqueda.
    Usamos limit=1 y leemos el contador total que viene en 'meta'.
    """
    data = client._get("drug/event", {"search": search, "limit": 1})
    return data.get("meta", {}).get("results", {}).get("total", 0)


# ------------------------------------------------------------------
# Filtros de subgrupo (sexo, edad, fecha) — para el buscador del dashboard
# ------------------------------------------------------------------

def build_filters(sex=None, age_min=None, age_max=None,
                  date_from=None, date_to=None):
    """
    Construye la lista de cláusulas de búsqueda openFDA para restringir el
    análisis a un SUBGRUPO (sexo, edad, fecha de notificación).

    IMPORTANTE (lección estadística): estas cláusulas se aplican a las CUATRO
    celdas de la tabla 2x2 —numerador Y denominador—, de modo que el PRR/ROR se
    calculan DENTRO del mismo subgrupo. Si solo filtráramos el fármaco pero lo
    comparáramos con la población entera, la desproporción saldría sesgada.

    Parámetros:
      sex: "male", "female" o None (cualquiera).
      age_min, age_max: edad en AÑOS (int) o None. Se añade la unidad 801=años
        para no mezclar edades expresadas en meses/días.
      date_from, date_to: fecha 'receivedate' en formato "YYYYMMDD" o None.

    Devuelve una lista de cláusulas (strings) para unir con AND. Lista vacía
    si no se pide ningún filtro (= comportamiento de siempre).
    """
    clauses = []
    if sex == "male":
        clauses.append("patient.patientsex:1")
    elif sex == "female":
        clauses.append("patient.patientsex:2")
    if age_min is not None or age_max is not None:
        lo = age_min if age_min is not None else 0
        hi = age_max if age_max is not None else 120
        clauses.append("patient.patientonsetageunit:801")   # 801 = años
        clauses.append(f"patient.patientonsetage:[{lo} TO {hi}]")
    if date_from or date_to:
        lo = date_from or "19900101"
        hi = date_to or "20991231"
        clauses.append(f"receivedate:[{lo} TO {hi}]")
    return clauses


def _search_with(base, filter_clauses=None):
    """
    Une una búsqueda base con las cláusulas de filtro mediante AND. Si no hay
    filtros, devuelve la búsqueda tal cual (sin tocar nada).
    """
    if not filter_clauses:
        return base
    return " AND ".join([base] + list(filter_clauses))


def build_contingency_from_openfda(client, drug_name, reaction):
    """
    Construye la tabla 2x2 (a, b, c, d) para un fármaco y un evento adverso,
    usando 4 consultas de conteo a openFDA/FAERS.
    """
    drug_name = _sanitizar_nombre(drug_name)
    drug_q = f'patient.drug.medicinalproduct:"{drug_name}"'
    react_q = f'patient.reaction.reactionmeddrapt:"{reaction}"'

    a = _total_para(client, f"{drug_q} AND {react_q}")  # fármaco + evento
    a_b = _total_para(client, drug_q)                   # fármaco (con y sin evento)
    a_c = _total_para(client, react_q)                  # evento (en cualquier fármaco)
    n = _total_para(client, react_q.split(":")[0] + ":*")  # total aproximado

    b = max(a_b - a, 0)
    c = max(a_c - a, 0)
    d = max(n - a - b - c, 0)
    return a, b, c, d


def detect_signal_openfda(client, drug_name, reaction):
    """Atajo: arma la tabla 2x2 desde FAERS y evalúa la señal."""
    a, b, c, d = build_contingency_from_openfda(client, drug_name, reaction)
    resultado = evaluate_signal(a, b, c, d)
    resultado["drug"] = drug_name
    resultado["reaction"] = reaction
    return resultado


# ------------------------------------------------------------------
# Análisis EN VIVO de un fármaco cualquiera (para el buscador del dashboard)
# ------------------------------------------------------------------

def get_top_reactions(client, drug_name, limit=8, filter_clauses=None):
    """
    Devuelve las reacciones adversas MÁS notificadas para un fármaco, usando
    una consulta 'count' de openFDA (que agrupa y cuenta por término MedDRA).
    Devuelve una lista de tuplas (reaccion, nº_notificaciones).

    Si se pasan filtros de subgrupo (sexo/edad/fecha), se buscan las reacciones
    más notificadas DENTRO de ese subgrupo.
    """
    drug_q = f'patient.drug.medicinalproduct:"{_sanitizar_nombre(drug_name)}"'
    data = client._get("drug/event", {
        "search": _search_with(drug_q, filter_clauses),
        "count": "patient.reaction.reactionmeddrapt.exact",
        "limit": limit,
    })
    return [(r["term"], r["count"]) for r in data.get("results", [])]


def analyze_drug(client, drug_name, top_n=8, filter_clauses=None):
    """
    Analiza un fármaco EN VIVO: busca sus reacciones más notificadas y calcula
    PRR/ROR para cada una. Devuelve una lista de diccionarios (los de
    evaluate_signal + drug/reaction), ordenada de mayor a menor PRR.

    filter_clauses: cláusulas de subgrupo de build_filters() (sexo/edad/fecha).
    Se aplican a TODAS las consultas de conteo, para que las cuatro celdas de
    la tabla 2x2 pertenezcan al mismo subgrupo (si no, el PRR saldría sesgado).

    Eficiencia: las dos consultas que NO dependen de la reacción (total del
    fármaco y total global) se hacen UNA sola vez, no por cada reacción.
    """
    drug_name = _sanitizar_nombre(drug_name)
    drug_q = f'patient.drug.medicinalproduct:"{drug_name}"'
    top = get_top_reactions(client, drug_name, limit=top_n,
                            filter_clauses=filter_clauses)
    if not top:
        return []

    # total del fármaco (en el subgrupo)
    a_b = _total_para(client, _search_with(drug_q, filter_clauses))
    # total global aprox. (en el subgrupo)
    n = _total_para(client, _search_with("patient.reaction.reactionmeddrapt:*",
                                         filter_clauses))

    resultados = []
    for reaccion, _count in top:
        react_q = f'patient.reaction.reactionmeddrapt:"{reaccion}"'
        # fármaco + reacción (en el subgrupo)
        a = _total_para(client, _search_with(f"{drug_q} AND {react_q}",
                                             filter_clauses))
        # reacción en cualquier fármaco (en el subgrupo)
        a_c = _total_para(client, _search_with(react_q, filter_clauses))
        b = max(a_b - a, 0)
        c = max(a_c - a, 0)
        d = max(n - a - b - c, 0)
        res = evaluate_signal(a, b, c, d)
        res["drug"] = drug_name
        res["reaction"] = reaccion
        resultados.append(res)

    # Ordenamos por PRR descendente (los None, al final)
    resultados.sort(key=lambda r: (r["prr"] is None, -(r["prr"] or 0)))
    return resultados


# ------------------------------------------------------------------
# Prueba: "python -m src.analysis.signal_detector"
# ------------------------------------------------------------------
if __name__ == "__main__":
    # Ejemplo didáctico con números inventados claros:
    # 50 notificaciones del fármaco con el evento, 200 sin él;
    # en los demás fármacos, 100 con el evento y 50.000 sin él.
    print("Ejemplo con tabla 2x2 conocida (a=50, b=200, c=100, d=50000):")
    resultado = evaluate_signal(a=50, b=200, c=100, d=50000)
    for k, v in resultado.items():
        print(f"   {k}: {v}")
    print(f"\n   ¿Es señal según Evans? {'🚨 SÍ' if resultado['is_signal'] else 'no'}")
