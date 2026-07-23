"""
dashboard_data.py — Capa de lectura para el dashboard (el "bibliotecario").

El dashboard NO habla SQL ni conoce la estructura de las tablas. Le pide a
este módulo "tráeme las señales" / "tráeme los KPIs" y recibe los datos ya
limpios y ordenados, normalmente como un DataFrame de pandas (una tabla en
memoria, lista para que Streamlit la dibuje).

Si mañana cambia la base de datos, solo hay que tocar este archivo, no el
dashboard. Eso es la "separación de responsabilidades".
"""

import json

import pandas as pd

from src.processing import database as db
# Reutilizamos los umbrales del criterio de Evans de la Sesión 3 en vez de
# repetir números mágicos. Si cambian allí, aquí se actualizan solos.
from src.analysis.signal_detector import PRR_MINIMO, CASOS_MINIMOS, CHI2_MINIMO


# ------------------------------------------------------------------
# Conexión: un atajo para que el dashboard no importe database directamente
# ------------------------------------------------------------------

def abrir_conexion(db_path="data/regulatory_radar.db", check_same_thread=True):
    """Abre la base de datos y devuelve la conexión (la cierra quien la pide).
    Garantiza también las reglas anti-duplicado, porque el dashboard no pasa
    por init_db."""
    conn = db.get_connection(db_path, check_same_thread=check_same_thread)
    db.ensure_constraints(conn)
    return conn


# ------------------------------------------------------------------
# KPIs — los números grandes de la cabecera
# ------------------------------------------------------------------

def get_kpis(conn):
    """
    Devuelve un diccionario con los indicadores clave del sistema:
      - n_farmacos, n_eventos, n_senales_total
      - n_senales_alerta: cuántas superan el umbral del criterio de Evans
      - ultimo_evento: la fecha del evento más reciente (o None)
    """
    # Una señal "cuenta como alerta" si su PRR y su nº de casos superan el
    # umbral. OJO: aquí no comprobamos Chi² (no lo guardamos en la BD), así que
    # es una aproximación de "vigilancia"; el cálculo riguroso ya lo hizo la
    # Sesión 3 al detectarlas.
    # Criterio de Evans completo: PRR, Chi² y casos mínimos. El Chi² puede ser
    # NULL en señales guardadas antes de añadir la columna -> las toleramos.
    n_alerta = conn.execute(
        "SELECT COUNT(*) FROM safety_signals "
        "WHERE prr >= ? AND report_count >= ? AND (chi2 IS NULL OR chi2 >= ?)",
        (PRR_MINIMO, CASOS_MINIMOS, CHI2_MINIMO),
    ).fetchone()[0]

    ultimo = conn.execute(
        "SELECT MAX(event_date) FROM regulatory_events"
    ).fetchone()[0]

    return {
        "n_farmacos": db.count_rows(conn, "drugs"),
        "n_eventos": db.count_rows(conn, "regulatory_events"),
        "n_senales_total": db.count_rows(conn, "safety_signals"),
        "n_senales_alerta": n_alerta,
        "n_cambios_ficha": db.count_rows(conn, "label_changes"),
        "ultimo_evento": ultimo,
    }


# ------------------------------------------------------------------
# Señales de seguridad — con el nombre del fármaco ya unido
# ------------------------------------------------------------------

def get_signals_df(conn):
    """
    Devuelve las señales como DataFrame, con el nombre del fármaco (un 'JOIN'
    une la tabla de señales con la de fármacos por el drug_id) y una columna
    'es_senal' que marca las que superan el umbral de vigilancia.
    Ordenadas de mayor a menor PRR (las más llamativas arriba).
    """
    sql = """
        SELECT
            d.generic_name        AS farmaco,
            s.adverse_event       AS evento_adverso,
            s.report_count        AS notificaciones,
            s.prr                 AS PRR,
            s.ror                 AS ROR,
            s.chi2                AS Chi2
        FROM safety_signals s
        LEFT JOIN drugs d ON d.id = s.drug_id
        ORDER BY s.prr DESC
    """
    df = pd.read_sql_query(sql, conn)

    # Columna derivada: ¿es señal por el criterio de Evans completo (PRR, Chi²
    # y casos mínimos)? El Chi² vacío (NULL) se tolera para no perder las
    # señales guardadas antes de añadir la columna.
    if not df.empty:
        df["es_senal"] = (
            (df["PRR"] >= PRR_MINIMO)
            & (df["notificaciones"] >= CASOS_MINIMOS)
            & (df["Chi2"].isna() | (df["Chi2"] >= CHI2_MINIMO))
        )
    return df


# ------------------------------------------------------------------
# Eventos regulatorios — opcionalmente filtrados por tipo
# ------------------------------------------------------------------

def get_events_df(conn, event_type=None, limit=200):
    """
    Devuelve eventos como DataFrame, del más reciente al más antiguo.
    Si se pasa 'event_type' (ej. 'approval'), filtra solo ese tipo.
    """
    if event_type:
        sql = """
            SELECT event_date AS fecha, event_type AS tipo,
                   title AS titulo, source AS fuente
            FROM regulatory_events
            WHERE event_type = ?
            ORDER BY event_date DESC
            LIMIT ?
        """
        params = (event_type, limit)
    else:
        sql = """
            SELECT event_date AS fecha, event_type AS tipo,
                   title AS titulo, source AS fuente
            FROM regulatory_events
            ORDER BY event_date DESC
            LIMIT ?
        """
        params = (limit,)
    return pd.read_sql_query(sql, conn, params=params)


def get_events_for_ai(conn, limit=30):
    """
    Devuelve eventos que tienen texto aprovechable (un 'summary' no vacío),
    para poder analizarlos con la IA. Los recalls traen el motivo; las
    aprobaciones suelen venir sin texto, así que quedan fuera.
    Columnas: titulo, texto.
    """
    sql = """
        SELECT title AS titulo,
               (title || '. ' || summary) AS texto
        FROM regulatory_events
        WHERE summary IS NOT NULL AND TRIM(summary) <> ''
        ORDER BY event_date DESC
        LIMIT ?
    """
    return pd.read_sql_query(sql, conn, params=(limit,))


def get_drug_id_by_name(conn, generic_name):
    """Devuelve el id de un fármaco por su nombre genérico, o None si no existe."""
    fila = conn.execute(
        "SELECT id FROM drugs WHERE lower(generic_name) = lower(?)",
        (generic_name,),
    ).fetchone()
    return fila[0] if fila else None


def guardar_senales_farmaco(conn, drug_name, resultados):
    """
    Guarda en la BD un fármaco (si no existía) y las señales calculadas en vivo.
    'resultados' es la lista que devuelve signal_detector.analyze_drug().
    Devuelve cuántas señales se guardaron.
    """
    drug_id = get_drug_id_by_name(conn, drug_name)
    if drug_id is None:
        drug_id = db.insert_drug(conn, {
            "generic_name": drug_name,
            "active_substance": drug_name,
            "source": "fda",
        })
    guardadas = 0
    for r in resultados:
        db.insert_signal(conn, {
            "drug_id": drug_id,
            "adverse_event": r["reaction"],
            "report_count": r["a"],
            "prr": r["prr"],
            "ror": r["ror"],
            "chi2": r["chi2"],
        })
        guardadas += 1
    return guardadas


def get_event_period(conn):
    """Devuelve la fecha más antigua y la más reciente de los eventos.
    Útil para la cabecera del informe ('Periodo analizado: X a Y')."""
    fila = conn.execute(
        "SELECT MIN(event_date), MAX(event_date) FROM regulatory_events"
    ).fetchone()
    return {"inicio": fila[0], "fin": fila[1]}


def get_recalls(conn, limit=15):
    """
    Devuelve las retiradas de mercado (recalls) con campos LIMPIOS extraídos
    del dato crudo (raw_data, en JSON): empresa, producto y motivo.
    Columnas: fecha, empresa, producto, motivo.
    """
    rows = conn.execute(
        "SELECT event_date, raw_data FROM regulatory_events "
        "WHERE event_type = 'recall' ORDER BY event_date DESC LIMIT ?",
        (limit,),
    ).fetchall()

    salida = []
    for r in rows:
        crudo = json.loads(r["raw_data"]) if r["raw_data"] else {}
        salida.append({
            "fecha": r["event_date"],
            "empresa": crudo.get("recalling_firm", "—"),
            "producto": (crudo.get("product_description") or "—")[:90],
            "motivo": (crudo.get("reason_for_recall") or "—"),
        })
    return pd.DataFrame(salida)


def get_approvals(conn, limit=15):
    """
    Devuelve las aprobaciones con campos LIMPIOS del dato crudo. Para el nombre
    del producto usa, por orden: marca → genérico → '(producto sin nombre)'.
    Así evitamos los feos '(sin marca)'.
    Columnas: fecha, producto, empresa.
    """
    rows = conn.execute(
        "SELECT event_date, raw_data FROM regulatory_events "
        "WHERE event_type = 'approval' ORDER BY event_date DESC LIMIT ?",
        (limit,),
    ).fetchall()

    salida = []
    for r in rows:
        crudo = json.loads(r["raw_data"]) if r["raw_data"] else {}
        openfda = crudo.get("openfda", {})
        productos = crudo.get("products", [])
        prod0 = productos[0] if productos else {}
        ingredientes = prod0.get("active_ingredients", [])
        # Cadena de respaldo: marca openFDA → genérico openFDA →
        # marca del producto → principio activo → texto por defecto.
        marca = (openfda.get("brand_name") or [None])[0]
        generico = (openfda.get("generic_name") or [None])[0]
        marca_prod = prod0.get("brand_name")
        ingrediente = ingredientes[0].get("name") if ingredientes else None
        producto = (marca or generico or marca_prod or ingrediente
                    or "(producto sin nombre)")
        salida.append({
            "fecha": r["event_date"],
            "producto": producto,
            "empresa": crudo.get("sponsor_name", "—"),
        })
    return pd.DataFrame(salida)


def get_events_by_type(conn):
    """
    Conteo de eventos agrupados por tipo (para un gráfico de barras/tarta).
    Devuelve un DataFrame con columnas: tipo, total.
    """
    sql = """
        SELECT event_type AS tipo, COUNT(*) AS total
        FROM regulatory_events
        GROUP BY event_type
        ORDER BY total DESC
    """
    return pd.read_sql_query(sql, conn)


# ------------------------------------------------------------------
# Catálogo de fármacos
# ------------------------------------------------------------------

def get_drugs_df(conn):
    """Devuelve el catálogo de fármacos como DataFrame, ordenado por nombre."""
    sql = """
        SELECT generic_name AS farmaco, active_substance AS sustancia,
               atc_code AS ATC, therapeutic_area AS area,
               company AS empresa, source AS fuente
        FROM drugs
        ORDER BY generic_name
    """
    return pd.read_sql_query(sql, conn)


# ------------------------------------------------------------------
# Prueba rápida: "python -m src.output.dashboard_data"
# ------------------------------------------------------------------
if __name__ == "__main__":
    conn = abrir_conexion()
    print("KPIs:", get_kpis(conn))
    print("\nSeñales:")
    print(get_signals_df(conn).to_string(index=False))
    print("\nEventos por tipo:")
    print(get_events_by_type(conn).to_string(index=False))
    conn.close()
