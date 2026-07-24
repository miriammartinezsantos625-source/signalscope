"""
make_sample_report.py — Genera el PDF de muestra para el portfolio.

Toma las señales reales ya guardadas en la base de datos local (data/
regulatory_radar.db) y las pinta con el estilo editorial "Excelia" en
docs/sample_report.pdf, pero con la portada marcada como MUESTRA (no
"Confidential"), para poder publicarla en el repo público.

Ejecutar desde la raíz del proyecto:
    python3 scripts/make_sample_report.py
"""

import os
import sys

# Permite importar 'src' aunque el script viva en scripts/
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from src.output import dashboard_data as data
from src.output import reporting

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DB_PATH = os.path.join(RAIZ, "data", "regulatory_radar.db")
SALIDA = os.path.join(RAIZ, "docs", "sample_report.pdf")


def main():
    conn = data.abrir_conexion(DB_PATH)
    # Forzamos el resumen ejecutivo por REGLAS (no IA): un modelo local de 8B
    # da texto distinto cada vez y a veces filtra la instrucción ("Here is a
    # summary:"). Para una muestra que se versiona en el repo queremos algo
    # REPRODUCIBLE y limpio, así que pasamos un LLM "no disponible" para que
    # _resumen_ejecutivo caiga en su fallback determinista.
    class _SinLLM:
        def is_available(self):
            return False

    contenido = reporting.recopilar_contenido(conn, llm=_SinLLM())
    conn.close()

    # Para la MUESTRA de portfolio nos quedamos solo con las señales reales
    # (PRR >= 2, umbral de Evans): así la tabla enseña las asociaciones fuertes
    # y no las reacciones de fondo (PRR ~1) que no son señal. Esto NO cambia la
    # app ni la base de datos: solo recorta lo que entra en este PDF.
    contenido["senales"] = [
        s for s in contenido["senales"] if (s.get("PRR") or 0) >= 2
    ]

    reporting.a_pdf_excelia(
        contenido,
        SALIDA,
        cover_note="Sample report · portfolio demo",
    )
    print(f"OK -> {SALIDA}")


if __name__ == "__main__":
    main()
