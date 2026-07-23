"""
database.py — Gestión de la base de datos SQLite de SignalScope.

Una base de datos SQLite es UN solo archivo (data/regulatory_radar.db).
Aquí definimos:
  1. El "schema": qué tablas existen y qué columnas tiene cada una.
  2. Funciones CRUD: crear, leer, actualizar y borrar datos sin escribir
     SQL a mano cada vez.

Python trae SQLite de fábrica (módulo `sqlite3`), no hay que instalar nada.
"""

import sqlite3
import json
from pathlib import Path


# ------------------------------------------------------------------
# 1. SCHEMA — La estructura de las tablas
# ------------------------------------------------------------------
# Esto es SQL (el "idioma" de las bases de datos). Cada bloque CREATE TABLE
# define una tabla (como una hoja de Excel) y sus columnas.
# "IF NOT EXISTS" = créala solo si no existe ya (así no da error al repetir).

SCHEMA = """
-- Medicamentos (fusión de datos FDA + EMA)
CREATE TABLE IF NOT EXISTS drugs (
    id INTEGER PRIMARY KEY,           -- número único automático para cada fila
    generic_name TEXT,                -- nombre genérico (ej. "pembrolizumab")
    brand_names TEXT,                 -- nombres comerciales (lista en formato JSON)
    active_substance TEXT,            -- sustancia activa
    atc_code TEXT,                    -- código ATC de clasificación
    fda_application_number TEXT,      -- nº de expediente FDA (NDA/BLA)
    ema_product_number TEXT,          -- nº de producto EMA
    therapeutic_area TEXT,            -- área terapéutica (ej. "oncology")
    first_approval_date DATE,         -- fecha de primera aprobación
    company TEXT,                     -- titular/empresa
    source TEXT                       -- de dónde viene: 'fda', 'ema' o 'both'
);

-- Eventos regulatorios (aprobaciones, alertas, recalls, cambios, guidances)
CREATE TABLE IF NOT EXISTS regulatory_events (
    id INTEGER PRIMARY KEY,
    drug_id INTEGER REFERENCES drugs(id),  -- enlaza con un fármaco de la tabla drugs
    event_type TEXT,                  -- 'approval', 'safety_alert', 'recall', 'label_change', 'guidance'
    event_date DATE,
    title TEXT,
    summary TEXT,                     -- resumen (lo generará el LLM en la Sesión 4)
    source_url TEXT,                  -- enlace a la fuente original
    source TEXT,                      -- 'openfda', 'rss_medwatch', 'ema'...
    raw_data TEXT,                    -- el dato original completo, en JSON
    created_at TIMESTAMP,             -- cuándo lo guardamos nosotros
    UNIQUE(event_type, title, event_date)  -- evita guardar el mismo evento dos veces
);

-- Señales de seguridad (calculadas a partir de FAERS en la Sesión 3)
CREATE TABLE IF NOT EXISTS safety_signals (
    id INTEGER PRIMARY KEY,
    drug_id INTEGER REFERENCES drugs(id),
    adverse_event TEXT,               -- término MedDRA del evento adverso
    report_count INTEGER,             -- nº de notificaciones
    serious_count INTEGER,            -- nº de notificaciones graves
    prr REAL,                         -- Proportional Reporting Ratio
    ror REAL,                         -- Reporting Odds Ratio
    period_start DATE,
    period_end DATE
);

-- Cambios en fichas técnicas (detectados en la Sesión 3)
CREATE TABLE IF NOT EXISTS label_changes (
    id INTEGER PRIMARY KEY,
    drug_id INTEGER REFERENCES drugs(id),
    section TEXT,                     -- 'indications', 'warnings', 'dosage'...
    change_date DATE,
    old_text TEXT,                    -- texto anterior
    new_text TEXT,                    -- texto nuevo
    diff_summary TEXT                 -- explicación del cambio (LLM, Sesión 4)
);
"""


# ------------------------------------------------------------------
# 2. CONEXIÓN — Abrir el archivo de base de datos
# ------------------------------------------------------------------

def get_connection(db_path="data/regulatory_radar.db", check_same_thread=True):
    """
    Abre (o crea) el archivo de base de datos y devuelve una "conexión".

    Una conexión es como abrir el archivo Excel: a través de ella leemos
    y escribimos. Hay que cerrarla al terminar (lo hacemos más abajo).

    check_same_thread=False permite reutilizar la conexión entre los reruns
    de Streamlit (que pueden ocurrir en hilos distintos). El dashboard lo usa.
    """
    # Nos aseguramos de que la carpeta 'data/' existe antes de crear el archivo
    Path(db_path).parent.mkdir(parents=True, exist_ok=True)

    conn = sqlite3.connect(db_path, check_same_thread=check_same_thread)
    # Esto hace que al leer una fila podamos referirnos a las columnas por su
    # nombre (fila["generic_name"]) en vez de por su posición (fila[1]).
    conn.row_factory = sqlite3.Row
    return conn


def ensure_constraints(conn):
    """
    Garantiza las reglas anti-duplicado (índices únicos). Se pueden crear
    sobre una tabla que YA existe, al contrario que cambiar el CREATE TABLE.
    Es idempotente (IF NOT EXISTS): llamarla muchas veces no hace daño.

      - drugs: no puede haber dos fármacos con el mismo nombre genérico.
      - safety_signals: no puede haber dos señales del mismo (fármaco, evento).

    Gracias a esto, INSERT OR IGNORE / OR REPLACE saben cuándo hay choque.
    """
    conn.execute(
        "CREATE UNIQUE INDEX IF NOT EXISTS idx_drugs_generic "
        "ON drugs(generic_name)"
    )
    conn.execute(
        "CREATE UNIQUE INDEX IF NOT EXISTS idx_signals_drug_event "
        "ON safety_signals(drug_id, adverse_event)"
    )
    # Columna chi2 (criterio de Evans completo). La añadimos solo si falta,
    # para no perder los datos que ya tengas (migración suave).
    columnas = {fila[1] for fila in
                conn.execute("PRAGMA table_info(safety_signals)").fetchall()}
    if "chi2" not in columnas:
        conn.execute("ALTER TABLE safety_signals ADD COLUMN chi2 REAL")
    conn.commit()


def init_db(db_path="data/regulatory_radar.db"):
    """
    Crea todas las tablas si aún no existen. Hay que llamarla una vez
    al principio, antes de guardar nada.
    """
    conn = get_connection(db_path)
    # executescript ejecuta TODO el SQL del schema de una vez
    conn.executescript(SCHEMA)
    ensure_constraints(conn)   # añade las reglas anti-duplicado
    conn.commit()   # 'commit' = guardar los cambios de verdad en el disco
    conn.close()


# ------------------------------------------------------------------
# 3. CREATE — Insertar datos
# ------------------------------------------------------------------

def insert_drug(conn, drug):
    """
    Inserta un medicamento. 'drug' es un diccionario de Python
    (pares clave: valor), p.ej. {"generic_name": "pembrolizumab", ...}.
    Devuelve el id que SQLite le ha asignado.
    """
    # Si brand_names viene como lista, la convertimos a texto JSON para guardarla
    brand_names = drug.get("brand_names")
    if isinstance(brand_names, list):
        brand_names = json.dumps(brand_names)

    # OR IGNORE: si ya existe un fármaco con ese generic_name (regla única),
    # no inserta nada en vez de crear un duplicado.
    cursor = conn.execute(
        """
        INSERT OR IGNORE INTO drugs (
            generic_name, brand_names, active_substance, atc_code,
            fda_application_number, ema_product_number, therapeutic_area,
            first_approval_date, company, source
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            drug.get("generic_name"),
            brand_names,
            drug.get("active_substance"),
            drug.get("atc_code"),
            drug.get("fda_application_number"),
            drug.get("ema_product_number"),
            drug.get("therapeutic_area"),
            drug.get("first_approval_date"),
            drug.get("company"),
            drug.get("source"),
        ),
    )
    conn.commit()
    if cursor.rowcount > 0:
        return cursor.lastrowid   # el id de la fila recién creada
    # Ya existía: devolvemos el id del fármaco que ya estaba (no duplicamos).
    fila = conn.execute(
        "SELECT id FROM drugs WHERE generic_name = ?",
        (drug.get("generic_name"),),
    ).fetchone()
    return fila[0] if fila else None


def insert_event(conn, event):
    """
    Inserta un evento regulatorio. Si ya existe uno idéntico
    (mismo tipo + título + fecha), lo ignora en vez de duplicarlo.
    Devuelve el id, o None si era un duplicado.
    """
    raw_data = event.get("raw_data")
    if isinstance(raw_data, (dict, list)):
        raw_data = json.dumps(raw_data)

    cursor = conn.execute(
        """
        INSERT OR IGNORE INTO regulatory_events (
            drug_id, event_type, event_date, title, summary,
            source_url, source, raw_data, created_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            event.get("drug_id"),
            event.get("event_type"),
            event.get("event_date"),
            event.get("title"),
            event.get("summary"),
            event.get("source_url"),
            event.get("source"),
            raw_data,
            event.get("created_at"),
        ),
    )
    conn.commit()
    # rowcount == 0 significa que "INSERT OR IGNORE" lo ignoró (era duplicado)
    return cursor.lastrowid if cursor.rowcount > 0 else None


def insert_signal(conn, signal):
    """
    Inserta una señal de seguridad (resultado de PRR/ROR de la Sesión 3).
    'signal' es un diccionario, p.ej.:
        {"drug_id": 1, "adverse_event": "RHABDOMYOLYSIS",
         "report_count": 1200, "prr": 10.96, ...}
    Devuelve el id de la fila recién creada.
    """
    # OR REPLACE: si ya existe una señal para ese (drug_id, adverse_event),
    # la reemplaza con los valores nuevos en vez de añadir un duplicado.
    cursor = conn.execute(
        """
        INSERT OR REPLACE INTO safety_signals (
            drug_id, adverse_event, report_count, serious_count,
            prr, ror, chi2, period_start, period_end
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            signal.get("drug_id"),
            signal.get("adverse_event"),
            signal.get("report_count"),
            signal.get("serious_count"),
            signal.get("prr"),
            signal.get("ror"),
            signal.get("chi2"),
            signal.get("period_start"),
            signal.get("period_end"),
        ),
    )
    conn.commit()
    return cursor.lastrowid


def insert_label_change(conn, change):
    """
    Inserta un cambio de ficha técnica (diff de la Sesión 3).
    'change' es un diccionario, p.ej.:
        {"drug_id": 1, "section": "warnings", "change_date": "2026-06-01",
         "old_text": "...", "new_text": "...", "diff_summary": "..."}
    Devuelve el id de la fila recién creada.
    """
    cursor = conn.execute(
        """
        INSERT INTO label_changes (
            drug_id, section, change_date, old_text, new_text, diff_summary
        ) VALUES (?, ?, ?, ?, ?, ?)
        """,
        (
            change.get("drug_id"),
            change.get("section"),
            change.get("change_date"),
            change.get("old_text"),
            change.get("new_text"),
            change.get("diff_summary"),
        ),
    )
    conn.commit()
    return cursor.lastrowid


# ------------------------------------------------------------------
# 4. READ — Leer datos
# ------------------------------------------------------------------

def get_all_drugs(conn):
    """Devuelve todos los medicamentos como una lista de diccionarios."""
    rows = conn.execute("SELECT * FROM drugs ORDER BY generic_name").fetchall()
    return [dict(row) for row in rows]


def get_events(conn, event_type=None, limit=100):
    """
    Devuelve eventos regulatorios, del más reciente al más antiguo.
    Si pasas 'event_type', filtra solo ese tipo (ej. solo 'approval').
    """
    if event_type:
        rows = conn.execute(
            "SELECT * FROM regulatory_events WHERE event_type = ? "
            "ORDER BY event_date DESC LIMIT ?",
            (event_type, limit),
        ).fetchall()
    else:
        rows = conn.execute(
            "SELECT * FROM regulatory_events ORDER BY event_date DESC LIMIT ?",
            (limit,),
        ).fetchall()
    return [dict(row) for row in rows]


def count_rows(conn, table):
    """Cuenta cuántas filas hay en una tabla. Útil para comprobar el estado."""
    # Validamos el nombre de la tabla contra una lista permitida (seguridad)
    allowed = {"drugs", "regulatory_events", "safety_signals", "label_changes"}
    if table not in allowed:
        raise ValueError(f"Tabla no permitida: {table}")
    return conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]


# ------------------------------------------------------------------
# Permite ejecutar "python -m src.processing.database" para crear la BD
# ------------------------------------------------------------------
if __name__ == "__main__":
    init_db()
    print("✅ Base de datos creada en data/regulatory_radar.db")
    conn = get_connection()
    for table in ("drugs", "regulatory_events", "safety_signals", "label_changes"):
        print(f"   - Tabla '{table}': {count_rows(conn, table)} filas")
    conn.close()
