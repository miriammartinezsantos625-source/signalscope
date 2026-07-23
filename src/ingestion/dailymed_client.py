"""
dailymed_client.py — Cliente para la API de DailyMed (NIH/NLM).

DailyMed publica las fichas técnicas completas de los medicamentos de EE.UU.
en formato SPL (un tipo de XML). No necesita clave ni autenticación.

Este módulo SOLO se encarga de DESCARGAR:
  1. Buscar qué fichas existen para un fármaco -> obtenemos sus "setid"
     (el identificador único de cada ficha).
  2. Descargar el XML completo de una ficha por su setid.

La EXTRACCIÓN de secciones del XML la hace spl_parser.py (otra responsabilidad).
"""

import requests


class DailyMedClient:
    """Envoltorio para la API pública de DailyMed (versión v2)."""

    def __init__(self, base_url="https://dailymed.nlm.nih.gov/dailymed/services/v2",
                 timeout=30):
        self.base_url = base_url
        self.timeout = timeout

    def find_spls_by_drug(self, drug_name, limit=5):
        """
        Busca fichas técnicas de un fármaco por su nombre.
        Devuelve una lista de diccionarios con, entre otros, el 'setid'
        (identificador único de cada ficha) y el título.
        """
        url = f"{self.base_url}/spls.json"
        params = {"drug_name": drug_name, "pagesize": limit}
        response = requests.get(url, params=params, timeout=self.timeout)
        response.raise_for_status()
        # La respuesta trae los resultados dentro de la clave "data"
        return response.json().get("data", [])

    def download_spl_xml(self, setid):
        """
        Descarga el XML completo de una ficha por su setid.
        Devuelve los bytes del XML (sin parsear todavía).
        """
        url = f"{self.base_url}/spls/{setid}.xml"
        response = requests.get(url, timeout=self.timeout)
        response.raise_for_status()
        return response.content   # bytes crudos del XML

    def get_first_spl_xml(self, drug_name):
        """
        Atajo: busca un fármaco, coge la primera ficha y descarga su XML.
        Devuelve (setid, xml_bytes), o (None, None) si no hay fichas, si la
        ficha no trae 'setid', o si la red/DailyMed falla (degradación elegante).
        """
        try:
            fichas = self.find_spls_by_drug(drug_name, limit=1)
            if not fichas:
                return None, None
            setid = fichas[0].get("setid")   # .get: None si falta, no KeyError
            if not setid:
                return None, None
            return setid, self.download_spl_xml(setid)
        except requests.exceptions.RequestException:
            return None, None


# ------------------------------------------------------------------
# Prueba real: "python -m src.ingestion.dailymed_client"
# ------------------------------------------------------------------
if __name__ == "__main__":
    client = DailyMedClient()
    print("Buscando fichas técnicas de 'pembrolizumab' en DailyMed...\n")
    fichas = client.find_spls_by_drug("pembrolizumab", limit=3)
    print(f"Encontradas {len(fichas)} fichas:")
    for f in fichas:
        print(f"  - {f.get('title', '')[:75]}")
        print(f"    setid: {f.get('setid')}")
