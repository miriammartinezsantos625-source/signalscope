"""
reporting.py — Generación de informes regulatorios descargables (Word y PDF).

Lección central: SEPARAR EL CONTENIDO DEL FORMATO.
  1. recopilar_contenido(conn)  -> reúne y prepara los datos UNA vez.
  2. a_word(contenido, ruta)    -> "pinta" ese contenido como .docx.
  3. a_pdf(contenido, ruta)     -> "pinta" el MISMO contenido como .pdf.

El informe está pensado para un Medical Advisor: empieza por el mensaje
(resumen ejecutivo), prioriza e interpreta las señales, separa la seguridad
(recalls) de la inteligencia competitiva (aprobaciones), y cierra con la
metodología y el descargo de causalidad (obligatorio en regulatorio).
"""

from datetime import date

from src.output import dashboard_data as data


# Umbral para marcar una señal como prioridad ALTA (PRR muy elevado)
PRR_PRIORIDAD_ALTA = 10.0


# ==================================================================
# 1. CONTENIDO — reunir y preparar los datos (sin saber del formato)
# ==================================================================

def _preparar_senales(conn):
    """Añade a cada señal su prioridad e interpretación clínica en lenguaje claro."""
    senales = data.get_signals_df(conn).to_dict("records")
    for s in senales:
        prr = s.get("PRR") or 0
        s["prioridad"] = "High" if prr >= PRR_PRIORIDAD_ALTA else "Medium"
        # Traducción del PRR a lenguaje llano
        s["interpretacion"] = f"~{round(prr)}× more reports than expected"
    return senales


def _resumen_simple(kpis, senales, n_aprob, n_recalls):
    """Resumen ejecutivo generado con reglas fijas (no necesita IA)."""
    if senales:
        top = senales[0]
        destacado = (f"the most notable being {top['farmaco']}–{top['evento_adverso']} "
                     f"(PRR {top['PRR']})")
    else:
        destacado = "with no notable signals"
    return (
        f"During the analysed period, {kpis['n_senales_total']} safety signals "
        f"were identified, {destacado}. {n_aprob} new approvals and "
        f"{n_recalls} market recalls were recorded."
    )


def _resumen_ejecutivo(kpis, senales, n_aprob, n_recalls, llm=None):
    """
    Intenta redactar el resumen con la IA local (Ollama). Si no está
    disponible o falla, usa automáticamente el resumen simple (fallback).
    """
    simple = _resumen_simple(kpis, senales, n_aprob, n_recalls)
    try:
        from src.intelligence.llm_client import LLMClient
        cliente = llm or LLMClient()
        if not cliente.is_available():
            return simple

        # Le damos a la IA SOLO datos verificados, y le pedimos que no invente.
        top3 = "; ".join(
            f"{s['farmaco']}–{s['evento_adverso']} (PRR {s['PRR']})"
            for s in senales[:3]
        )
        system = ("You are a pharmaceutical regulatory intelligence analyst. "
                  "Write in clear, professional English for a Medical Advisor.")
        prompt = (
            "Write a 2-3 sentence executive summary from this data. "
            "Do NOT invent anything not listed here. Do NOT add an introduction.\n"
            f"- Safety signals detected: {kpis['n_senales_total']}.\n"
            f"- Strongest signals: {top3}.\n"
            f"- New approvals: {n_aprob}.\n"
            f"- Market recalls: {n_recalls}."
        )
        texto = cliente.generate(prompt, system=system)
        return texto.strip() or simple
    except Exception:
        # Cualquier problema con la IA -> degradamos al resumen simple
        return simple


def recopilar_contenido(conn, max_items=15, llm=None):
    """
    Reúne todo lo que irá en el informe y lo devuelve como un diccionario
    'neutro' (listas y dicts), que cualquier pintor (Word/PDF) puede usar.
    """
    kpis = data.get_kpis(conn)
    periodo = data.get_event_period(conn)
    senales = _preparar_senales(conn)
    recalls = data.get_recalls(conn, limit=max_items).to_dict("records")
    aprobaciones = data.get_approvals(conn, limit=max_items).to_dict("records")

    resumen = _resumen_ejecutivo(
        kpis, senales, len(aprobaciones), len(recalls), llm=llm
    )

    return {
        "titulo": "Regulatory Intelligence Report",
        "subtitulo": "SignalScope — FDA/FAERS Surveillance",
        "fecha": date.today().isoformat(),
        "periodo": periodo,
        "fuente": "openFDA (U.S. Food and Drug Administration) · FAERS",
        "kpis": kpis,
        "resumen_ejecutivo": resumen,
        "senales": senales,
        "recalls": recalls,
        "aprobaciones": aprobaciones,
    }


def recopilar_contenido_busqueda(drug, results, llm=None):
    """
    Igual que recopilar_contenido() pero a partir de una BÚSQUEDA EN VIVO de un
    único fármaco (la lista que devuelve analyze_drug), no de la base de datos.

    Devuelve el MISMO diccionario 'neutro', así que a_word / a_pdf /
    a_pdf_excelia lo pintan sin ningún cambio. Como una búsqueda en vivo no trae
    recalls ni aprobaciones, esas listas van vacías.
    """
    senales = []
    for r in results or []:
        prr = r.get("prr")
        if prr is None:
            continue  # reacciones sin PRR calculable no entran en la tabla
        senales.append({
            "prioridad": "High" if prr >= PRR_PRIORIDAD_ALTA else "Medium",
            "farmaco": drug,
            "evento_adverso": r.get("reaction", ""),
            "notificaciones": r.get("a", ""),
            "PRR": prr,
            "interpretacion": f"~{round(prr)}× more reports than expected",
        })
    senales.sort(key=lambda s: s["PRR"], reverse=True)

    # KPIs mínimos que necesita el resumen ejecutivo.
    kpis = {"n_senales_total": sum(1 for r in (results or []) if r.get("is_signal"))}
    resumen = _resumen_ejecutivo(kpis, senales, 0, 0, llm=llm)
    hoy = date.today().isoformat()

    return {
        "titulo": "Regulatory Intelligence Report",
        "subtitulo": f"SignalScope — Live analysis of {drug}",
        "fecha": hoy,
        "periodo": {"inicio": hoy, "fin": hoy},
        "fuente": "openFDA (U.S. Food and Drug Administration) · FAERS",
        "kpis": kpis,
        "resumen_ejecutivo": resumen,
        "senales": senales,
        "recalls": [],
        "aprobaciones": [],
    }


# Texto de metodología y descargo (igual para Word y PDF)
METODOLOGIA = (
    "Safety signals are calculated from FAERS spontaneous reports using the "
    "Proportional Reporting Ratio (PRR) and the Reporting Odds Ratio (ROR). "
    "A signal is flagged when PRR ≥ 2, Chi² ≥ 4 and the number of cases ≥ 3 "
    "(Evans criterion, 2001). "
)
DESCARGO = (
    "NOTICE: a pharmacovigilance signal is a statistical indication of "
    "disproportionate reporting; it does NOT prove causality nor quantify the "
    "actual risk. The data come from spontaneous reports, subject to reporting "
    "biases. This report is indicative and does not replace clinical judgement "
    "or formal regulatory assessment."
)


def _pdf_safe(t):
    """
    Deja el texto seguro para las fuentes PDF estándar (juego CP1252).
    1) Normaliza símbolos típicos a ASCII (≥, comillas tipográficas, guiones...).
    2) Como red de seguridad, sustituye cualquier carácter que CP1252 no pueda
       representar por '?', para que el PDF nunca se rompa ni salgan cuadrados.
    """
    t = str(t)
    reemplazos = {
        "≥": ">=", "≤": "<=", "—": "-", "–": "-", "•": "-", "…": "...",
        "“": '"', "”": '"', "‘": "'", "’": "'",
    }
    for original, ascii_ in reemplazos.items():
        t = t.replace(original, ascii_)
    # Lo que no quepa en CP1252 -> '?' (no rompe el PDF)
    return t.encode("cp1252", errors="replace").decode("cp1252")


# Paleta de marca de Miriam (skill "excelia-editorial-style")
EXCELIA = {
    "cream": "#F7F5F1",   # fondo de página (nunca blanco puro)
    "navy": "#0B1929",    # títulos, alto contraste, bloques oscuros
    "teal": "#2DDAAC",    # acento principal (itálicas de título, labels)
    "coral": "#C47A5C",   # acento secundario
    "azul": "#8AAFC8",    # texto secundario, metadata, footer
    "texto": "#3A5068",   # cuerpo de texto (legible sobre cream)
    "beige": "#F0ECE3",   # fondo de cajas destacadas (callouts)
    "navy_card": "#0E2438",  # cabeceras de tabla / cards
    "linea": "#E0DCD4",   # líneas separadoras finas
}


def _espaciado(texto):
    """
    Convierte 'RESUMEN EJECUTIVO' en 'R E S U M E N   E J E C U T I V O'
    (labels de sección de la marca). Usa espacios duros (nbsp) para que ni se
    colapsen ni se parta una palabra a mitad: dentro de cada palabra 1 nbsp
    entre letras, y 3 nbsp entre palabras.
    """
    return "   ".join(
        " ".join(palabra) for palabra in texto.upper().split()
    )


# ==================================================================
# 2. PINTOR WORD (.docx) — usando python-docx
# ==================================================================

def _tabla_word(doc, columnas, filas):
    """Crea una tabla con una fila de cabecera y las filas de datos."""
    tabla = doc.add_table(rows=1, cols=len(columnas))
    tabla.style = "Light Grid Accent 1"
    cab = tabla.rows[0].cells
    for i, nombre in enumerate(columnas):
        cab[i].text = nombre
    for fila in filas:
        celdas = tabla.add_row().cells
        for i, valor in enumerate(fila):
            celdas[i].text = str(valor)
    return tabla


def a_word(contenido, ruta="informe_regulatorio.docx"):
    """Pinta el contenido como documento Word y lo guarda en 'ruta'."""
    from docx import Document

    doc = Document()

    # --- Cabecera ---
    doc.add_heading(contenido["titulo"], level=0)
    p = doc.add_paragraph()
    p.add_run(contenido["subtitulo"]).italic = True
    per = contenido["periodo"]
    doc.add_paragraph(
        f"Analysis period: {per['inicio']} to {per['fin']}  |  "
        f"Generated: {contenido['fecha']}  |  Source: {contenido['fuente']}"
    )
    doc.add_paragraph("CONFIDENTIAL — internal use").italic = True

    # --- 1. Resumen ejecutivo ---
    doc.add_heading("1. Executive summary", level=1)
    doc.add_paragraph(contenido["resumen_ejecutivo"])

    # --- 2. Señales de seguridad prioritarias ---
    doc.add_heading("2. Priority safety signals", level=1)
    if contenido["senales"]:
        filas = [
            (s["prioridad"], s["farmaco"], s["evento_adverso"],
             s["notificaciones"], s["PRR"], s["interpretacion"])
            for s in contenido["senales"]
        ]
        _tabla_word(
            doc,
            ["Priority", "Drug", "Adverse event", "Reports", "PRR",
             "Interpretation"],
            filas,
        )
        desc = doc.add_paragraph()
        desc.add_run(DESCARGO).italic = True
    else:
        doc.add_paragraph("No signals recorded in this period.")

    # --- 3. Retiradas de mercado (recalls) ---
    doc.add_heading("3. Market recalls", level=1)
    if contenido["recalls"]:
        filas = [
            (r["fecha"], r["empresa"], r["producto"], r["motivo"])
            for r in contenido["recalls"]
        ]
        _tabla_word(doc, ["Date", "Company", "Product", "Reason"], filas)
    else:
        doc.add_paragraph("No recalls recorded in this period.")

    # --- 4. Nuevas aprobaciones ---
    doc.add_heading("4. New approvals", level=1)
    if contenido["aprobaciones"]:
        filas = [
            (a["fecha"], a["producto"], a["empresa"])
            for a in contenido["aprobaciones"]
        ]
        _tabla_word(doc, ["Date", "Product", "Company"], filas)
    else:
        doc.add_paragraph("No approvals recorded in this period.")

    # --- 5. Metodología y fuentes ---
    doc.add_heading("5. Methodology and sources", level=1)
    doc.add_paragraph(METODOLOGIA)

    doc.save(ruta)
    return ruta


# ==================================================================
# 3. PINTOR PDF (.pdf) — usando reportlab
# ==================================================================

def a_pdf(contenido, ruta="informe_regulatorio.pdf"):
    """
    Pinta el MISMO contenido como PDF. 'ruta' puede ser una ruta de archivo
    o un buffer en memoria (para el botón de descarga del dashboard).
    """
    from reportlab.lib.pagesizes import A4
    from reportlab.lib import colors
    from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
    from reportlab.lib.units import cm
    from reportlab.platypus import (
        SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle,
    )

    def _safe(t):
        """Deja el texto seguro para las fuentes PDF estándar (ver _pdf_safe)."""
        return _pdf_safe(t)

    estilos = getSampleStyleSheet()
    normal = estilos["Normal"]
    celda = ParagraphStyle("celda", parent=normal, fontSize=8, leading=10)
    celda_cab = ParagraphStyle("celda_cab", parent=celda,
                               textColor=colors.white, fontName="Helvetica-Bold")
    italica = ParagraphStyle("italica", parent=normal,
                             fontName="Helvetica-Oblique", fontSize=9)

    def _tabla_pdf(columnas, filas, anchos):
        """Construye una tabla con cabecera azul y filas alternas (texto que ajusta)."""
        datos = [[Paragraph(_safe(c), celda_cab) for c in columnas]]
        for fila in filas:
            datos.append([Paragraph(_safe(v), celda) for v in fila])
        tabla = Table(datos, colWidths=anchos, repeatRows=1)
        tabla.setStyle(TableStyle([
            ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#1f4e79")),
            ("GRID", (0, 0), (-1, -1), 0.5, colors.grey),
            ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ("ROWBACKGROUNDS", (0, 1), (-1, -1),
             [colors.white, colors.HexColor("#eaf1f8")]),
        ]))
        return tabla

    doc = SimpleDocTemplate(ruta, pagesize=A4, topMargin=2 * cm,
                            bottomMargin=2 * cm, leftMargin=2 * cm,
                            rightMargin=2 * cm)
    story = []  # la "story" = lista de elementos que reportlab irá colocando

    # --- Cabecera ---
    story.append(Paragraph(_safe(contenido["titulo"]), estilos["Title"]))
    story.append(Paragraph(_safe(contenido["subtitulo"]), italica))
    per = contenido["periodo"]
    story.append(Paragraph(_safe(
        f"Analysis period: {per['inicio']} to {per['fin']} | "
        f"Generated: {contenido['fecha']} | Source: {contenido['fuente']}"
    ), normal))
    story.append(Paragraph("CONFIDENTIAL — internal use", italica))
    story.append(Spacer(1, 0.5 * cm))

    # --- 1. Resumen ejecutivo ---
    story.append(Paragraph("1. Executive summary", estilos["Heading1"]))
    story.append(Paragraph(_safe(contenido["resumen_ejecutivo"]), normal))
    story.append(Spacer(1, 0.3 * cm))

    # --- 2. Señales ---
    story.append(Paragraph("2. Priority safety signals",
                           estilos["Heading1"]))
    if contenido["senales"]:
        filas = [
            (s["prioridad"], s["farmaco"], s["evento_adverso"],
             str(s["notificaciones"]), str(s["PRR"]), s["interpretacion"])
            for s in contenido["senales"]
        ]
        story.append(_tabla_pdf(
            ["Priority", "Drug", "Adverse event", "Reports", "PRR",
             "Interpretation"],
            filas,
            [1.8 * cm, 2.6 * cm, 2.8 * cm, 1.5 * cm, 1.2 * cm, 6.7 * cm],
        ))
        story.append(Spacer(1, 0.2 * cm))
        story.append(Paragraph(_safe(DESCARGO), italica))
    else:
        story.append(Paragraph("No signals recorded in this period.", normal))
    story.append(Spacer(1, 0.3 * cm))

    # --- 3. Recalls ---
    story.append(Paragraph("3. Market recalls",
                           estilos["Heading1"]))
    if contenido["recalls"]:
        filas = [
            (r["fecha"], r["empresa"], r["producto"], r["motivo"])
            for r in contenido["recalls"]
        ]
        story.append(_tabla_pdf(
            ["Date", "Company", "Product", "Reason"],
            filas,
            [2 * cm, 3.5 * cm, 5 * cm, 6.5 * cm],
        ))
    else:
        story.append(Paragraph("No recalls recorded in this period.", normal))
    story.append(Spacer(1, 0.3 * cm))

    # --- 4. Aprobaciones ---
    story.append(Paragraph("4. New approvals", estilos["Heading1"]))
    if contenido["aprobaciones"]:
        filas = [
            (a["fecha"], a["producto"], a["empresa"])
            for a in contenido["aprobaciones"]
        ]
        story.append(_tabla_pdf(
            ["Date", "Product", "Company"],
            filas,
            [2.5 * cm, 7 * cm, 7.5 * cm],
        ))
    else:
        story.append(Paragraph("No approvals recorded in this period.", normal))
    story.append(Spacer(1, 0.3 * cm))

    # --- 5. Metodología ---
    story.append(Paragraph("5. Methodology and sources", estilos["Heading1"]))
    story.append(Paragraph(_safe(METODOLOGIA), normal))

    doc.build(story)   # genera el PDF de verdad
    return ruta


# ==================================================================
# 4. PINTOR PDF CON ESTILO EDITORIAL "EXCELIA" (marca de Miriam)
# ==================================================================

def a_pdf_excelia(contenido, ruta="informe_regulatorio_excelia.pdf",
                  cover_note="Confidential report · internal use"):
    """
    Pinta el MISMO contenido con el estilo editorial premium de Miriam:
    fondo cream, paleta navy/teal/coral, títulos serif con itálica teal,
    labels de sección en mayúsculas espaciadas, cajas beige y tablas
    editoriales. 'ruta' acepta una ruta o un buffer en memoria (BytesIO).

    'cover_note' es la etiqueta espaciada de la portada. Por defecto marca el
    informe como confidencial (uso interno); una muestra pública puede pasar
    otro texto, p.ej. "Sample report · portfolio demo".
    """
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.colors import HexColor, white
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.lib.units import cm
    from reportlab.platypus import (
        SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle, HRFlowable,
    )

    C = {k: HexColor(v) for k, v in EXCELIA.items()}  # colores ya convertidos
    ANCHO_UTIL = 17 * cm

    def _safe(t):
        return _pdf_safe(t)

    # --- Estilos de párrafo (serif = Times, sans = Helvetica) ---
    est_subtitulo = ParagraphStyle("subt", fontName="Helvetica-Bold", fontSize=9,
                                   textColor=C["teal"], spaceAfter=4)
    est_titulo = ParagraphStyle("tit", fontName="Times-Roman", fontSize=28,
                                textColor=C["navy"], leading=32, spaceAfter=6)
    est_descr = ParagraphStyle("descr", fontName="Times-Italic", fontSize=12,
                               textColor=C["texto"], spaceAfter=4)
    est_meta = ParagraphStyle("meta", fontName="Helvetica", fontSize=8,
                              textColor=C["azul"], spaceAfter=2)
    est_label = ParagraphStyle("label", fontName="Helvetica-Bold", fontSize=8,
                               textColor=C["teal"])
    est_num = ParagraphStyle("num", fontName="Times-Bold", fontSize=12,
                             textColor=white, alignment=1)
    est_body = ParagraphStyle("body", fontName="Helvetica", fontSize=10,
                              textColor=C["texto"], leading=14)
    est_callout = ParagraphStyle("callout", fontName="Helvetica", fontSize=10.5,
                                 textColor=C["texto"], leading=15)
    est_descargo = ParagraphStyle("desc", fontName="Helvetica-Oblique", fontSize=8,
                                  textColor=C["texto"], leading=11)
    est_th = ParagraphStyle("th", fontName="Helvetica-Bold", fontSize=7.5,
                            textColor=C["azul"])
    est_td = ParagraphStyle("td", fontName="Helvetica", fontSize=8.5,
                            textColor=C["texto"], leading=11)
    est_td1 = ParagraphStyle("td1", fontName="Times-Bold", fontSize=9,
                             textColor=C["navy"], leading=11)

    # --- Fondo cream + cabecera + footer en CADA página (se dibuja al fondo) ---
    def _decorar(canvas, doc):
        canvas.saveState()
        w, h = A4
        canvas.setFillColor(C["cream"])
        canvas.rect(0, 0, w, h, fill=1, stroke=0)
        # Cabecera: nombre + línea teal
        canvas.setFont("Times-Roman", 9)
        canvas.setFillColor(C["navy"])
        canvas.drawString(2 * cm, h - 1.4 * cm, "SignalScope")
        canvas.setFont("Helvetica", 8)
        canvas.setFillColor(C["azul"])
        canvas.drawRightString(w - 2 * cm, h - 1.4 * cm, "FDA / FAERS Surveillance")
        canvas.setStrokeColor(C["teal"])
        canvas.setLineWidth(1)
        canvas.line(2 * cm, h - 1.55 * cm, w - 2 * cm, h - 1.55 * cm)
        # Footer: branding de Miriam
        canvas.setFont("Helvetica", 8)
        canvas.setFillColor(C["azul"])
        canvas.drawString(2 * cm, 1.2 * cm, "Miriam Martínez Santos | AI + Health")
        canvas.drawRightString(w - 2 * cm, 1.2 * cm,
                               f"SignalScope · {contenido['fecha'][:4]}")
        canvas.restoreState()

    # --- Helpers de componentes ---
    def _seccion(num, etiqueta):
        """Número en cuadrado navy + label espaciado teal + línea teal corta."""
        numbox = Table([[Paragraph(str(num), est_num)]],
                       colWidths=[0.6 * cm], rowHeights=[0.6 * cm])
        numbox.setStyle(TableStyle([
            ("BACKGROUND", (0, 0), (-1, -1), C["navy"]),
            ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
            ("ALIGN", (0, 0), (-1, -1), "CENTER"),
            ("TOPPADDING", (0, 0), (-1, -1), 0),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 0),
        ]))
        fila = Table([[numbox, Paragraph(_espaciado(etiqueta), est_label)]],
                     colWidths=[0.9 * cm, ANCHO_UTIL - 0.9 * cm])
        fila.setStyle(TableStyle([
            ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
            ("LEFTPADDING", (0, 0), (0, 0), 0),
        ]))
        return [
            Spacer(1, 0.35 * cm), fila,
            HRFlowable(width=42, thickness=1.5, color=C["teal"],
                       spaceBefore=3, spaceAfter=8),
        ]

    def _callout(texto, estilo, color_borde):
        """Caja beige con borde lateral de acento (teal o coral)."""
        t = Table([[Paragraph(_safe(texto), estilo)]], colWidths=[ANCHO_UTIL])
        t.setStyle(TableStyle([
            ("BACKGROUND", (0, 0), (-1, -1), C["beige"]),
            ("LINEBEFORE", (0, 0), (0, -1), 3, color_borde),
            ("TOPPADDING", (0, 0), (-1, -1), 12),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 12),
            ("LEFTPADDING", (0, 0), (-1, -1), 14),
            ("RIGHTPADDING", (0, 0), (-1, -1), 14),
        ]))
        return t

    def _tabla_editorial(columnas, filas, anchos, cols_derecha=()):
        """Tabla estilo marca: cabecera navy, filas alternas, barra de acento."""
        # Cabeceras en mayúsculas (sin letter-spacing: evita desbordes en
        # columnas estrechas), en azul claro sobre navy = estilo de marca.
        datos = [[Paragraph(c.upper(), est_th) for c in columnas]]
        for fila in filas:
            datos.append([
                Paragraph(_safe(v), est_td1 if i == 0 else est_td)
                for i, v in enumerate(fila)
            ])
        tabla = Table(datos, colWidths=anchos, repeatRows=1)
        estilo = [
            ("BACKGROUND", (0, 0), (-1, 0), C["navy_card"]),
            ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ("TOPPADDING", (0, 0), (-1, -1), 7),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 7),
            ("LEFTPADDING", (0, 0), (-1, -1), 8),
            ("LINEBELOW", (0, 1), (-1, -1), 0.5, C["linea"]),
        ]
        # Filas alternas beige/cream + barra de acento teal/coral
        for r in range(1, len(datos)):
            fondo = C["beige"] if r % 2 == 0 else C["cream"]
            acento = C["teal"] if r % 2 else C["coral"]
            estilo.append(("BACKGROUND", (0, r), (-1, r), fondo))
            estilo.append(("LINEBEFORE", (0, r), (0, r), 3, acento))
        for c in cols_derecha:
            estilo.append(("ALIGN", (c, 1), (c, -1), "RIGHT"))
        tabla.setStyle(TableStyle(estilo))
        return tabla

    # --- Documento ---
    doc = SimpleDocTemplate(ruta, pagesize=A4, topMargin=2.4 * cm,
                            bottomMargin=2 * cm, leftMargin=2 * cm,
                            rightMargin=2 * cm)
    s = []  # la "story"

    # Portada compacta: subtítulo espaciado + título serif con itálica teal
    s.append(Paragraph(_espaciado(cover_note), est_subtitulo))
    s.append(Paragraph(
        'Regulatory '
        f'<i><font color="{EXCELIA["teal"]}">Intelligence</font></i> Report',
        est_titulo))
    s.append(Paragraph(_safe(contenido["subtitulo"]), est_descr))
    per = contenido["periodo"]
    s.append(Paragraph(_safe(
        f"Analysis period: {per['inicio']} to {per['fin']}  ·  "
        f"Generated: {contenido['fecha']}  ·  Source: {contenido['fuente']}"
    ), est_meta))

    # 1. Resumen ejecutivo (en card beige con borde teal)
    s += _seccion(1, "Executive summary")
    s.append(_callout(contenido["resumen_ejecutivo"], est_callout, C["teal"]))

    # 2. Señales prioritarias
    s += _seccion(2, "Priority safety signals")
    if contenido["senales"]:
        filas = [
            (s_["prioridad"], s_["farmaco"], s_["evento_adverso"],
             str(s_["notificaciones"]), str(s_["PRR"]), s_["interpretacion"])
            for s_ in contenido["senales"]
        ]
        s.append(_tabla_editorial(
            ["Priority", "Drug", "Adverse event", "Reports", "PRR",
             "Interpretation"],
            filas,
            [2.0 * cm, 2.8 * cm, 2.6 * cm, 1.4 * cm, 1.4 * cm, 6.8 * cm],
            cols_derecha=(3, 4),
        ))
        s.append(Spacer(1, 0.25 * cm))
        s.append(_callout(DESCARGO, est_descargo, C["coral"]))
    else:
        s.append(Paragraph("No signals recorded in this period.", est_body))

    # 3. Recalls
    s += _seccion(3, "Market recalls")
    if contenido["recalls"]:
        filas = [(r["fecha"], r["empresa"], r["producto"], r["motivo"])
                 for r in contenido["recalls"]]
        s.append(_tabla_editorial(
            ["Date", "Company", "Product", "Reason"],
            filas, [2 * cm, 3.3 * cm, 4.7 * cm, 7 * cm],
        ))
    else:
        s.append(Paragraph("No recalls recorded in this period.", est_body))

    # 4. Aprobaciones
    s += _seccion(4, "New approvals")
    if contenido["aprobaciones"]:
        filas = [(a["fecha"], a["producto"], a["empresa"])
                 for a in contenido["aprobaciones"]]
        s.append(_tabla_editorial(
            ["Date", "Product", "Company"],
            filas, [2.5 * cm, 7 * cm, 7.5 * cm],
        ))
    else:
        s.append(Paragraph("No approvals recorded in this period.", est_body))

    # 5. Metodología
    s += _seccion(5, "Methodology and sources")
    s.append(Paragraph(_safe(METODOLOGIA), est_body))

    doc.build(s, onFirstPage=_decorar, onLaterPages=_decorar)
    return ruta


# ==================================================================
# Prueba rápida: "python -m src.output.reporting"
# ==================================================================
if __name__ == "__main__":
    conn = data.abrir_conexion()
    contenido = recopilar_contenido(conn)
    ruta_word = a_word(contenido)
    ruta_pdf = a_pdf(contenido)
    ruta_excelia = a_pdf_excelia(contenido)
    print(f"✅ PDF estilo Excelia: {ruta_excelia}")
    conn.close()
    print(f"✅ Informe Word generado: {ruta_word}")
    print(f"✅ Informe PDF generado:  {ruta_pdf}")
    print(f"   Resumen ejecutivo: {contenido['resumen_ejecutivo'][:120]}...")
    print(f"   Señales: {len(contenido['senales'])} | "
          f"Recalls: {len(contenido['recalls'])} | "
          f"Aprobaciones: {len(contenido['aprobaciones'])}")
