"""
spl_parser.py — Extrae secciones de una ficha técnica SPL (XML).

El XML de SPL organiza la ficha en <section>. Cada sección lleva un código
LOINC (un número internacional) que dice QUÉ es: indicaciones, warnings, etc.
Buscamos por ese código (no por el título, que puede variar).

Detalle técnico: el XML usa un "namespace" (urn:hl7-org:v3) que hay que
indicarle a lxml para poder encontrar las etiquetas.
"""

from lxml import etree

from src.processing import normalizer


# El "apellido" que llevan todas las etiquetas del XML de SPL.
NS = {"v3": "urn:hl7-org:v3"}

# Códigos LOINC de las secciones que nos interesan -> nombre legible.
# (Cada número identifica universalmente un tipo de sección de ficha técnica.)
SECCIONES_LOINC = {
    "34066-1": "boxed_warning",       # Recuadro de advertencia (lo más grave)
    "34067-9": "indications",         # Indicaciones y uso
    "34070-3": "contraindications",   # Contraindicaciones
    "43685-7": "warnings",            # Advertencias y precauciones
    "34068-7": "dosage",              # Posología y administración
    "34084-4": "adverse_reactions",   # Reacciones adversas
}


def _texto_de_seccion(section):
    """
    Saca todo el texto de una sección, juntando lo que haya en sus
    sub-etiquetas, y lo limpia con el normalizador (quita espacios sobrantes).
    """
    # itertext() recorre TODO el texto dentro de la etiqueta, sin importar
    # cuántos niveles de sub-etiquetas haya.
    texto_crudo = " ".join(section.itertext())
    return normalizer.normalize_text(texto_crudo)


def parse_spl_sections(xml_bytes):
    """
    Recibe los bytes del XML de una ficha SPL y devuelve un diccionario
    {nombre_seccion: texto}, solo con las secciones que nos interesan.

      {"indications": "KEYTRUDA is indicated for...",
       "warnings": "...", ...}
    """
    if not xml_bytes:
        return {}

    # Si el XML viene corrupto, no reventamos: devolvemos "sin secciones".
    try:
        root = etree.fromstring(xml_bytes)
    except etree.XMLSyntaxError:
        return {}

    resultado = {}
    # Buscamos TODAS las etiquetas <section> del documento (a cualquier nivel).
    for section in root.findall(".//v3:section", NS):
        # Dentro de cada sección, su <code> nos dice qué tipo es (atributo "code").
        code_el = section.find("v3:code", NS)
        if code_el is None:
            continue
        loinc = code_el.get("code")

        # ¿Es una de las secciones que nos interesan?
        if loinc in SECCIONES_LOINC:
            nombre = SECCIONES_LOINC[loinc]
            texto = _texto_de_seccion(section)
            if texto:
                resultado[nombre] = texto

    return resultado


# ------------------------------------------------------------------
# Prueba real (descarga + parseo): "python -m src.processing.spl_parser"
# ------------------------------------------------------------------
if __name__ == "__main__":
    from src.ingestion.dailymed_client import DailyMedClient

    client = DailyMedClient()
    print("Descargando la ficha de pembrolizumab y extrayendo secciones...\n")
    setid, xml = client.get_first_spl_xml("pembrolizumab")

    if not xml:
        print("No se encontró ninguna ficha.")
    else:
        secciones = parse_spl_sections(xml)
        print(f"Secciones extraídas: {list(secciones.keys())}\n")
        for nombre, texto in secciones.items():
            print(f"--- {nombre.upper()} ---")
            print(f"{texto[:200]}...\n")
