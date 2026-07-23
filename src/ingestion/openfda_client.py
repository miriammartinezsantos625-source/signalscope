"""
openfda_client.py — Cliente para la API pública de openFDA.

Esta es la pieza que se conecta de verdad por internet a la FDA y descarga
datos: aprobaciones, eventos adversos, fichas técnicas, recalls y catálogo.

Conceptos clave:
  - API: pedimos datos a la FDA mandando una URL con nuestro "pedido".
  - JSON: el formato en que la FDA nos devuelve los datos.
  - Rate limiting: nos autolimitamos para no saturar la API y que no nos bloqueen.
  - API key: opcional. Sin ella: 1.000 peticiones/día. Con ella: 120.000/día.
"""

import os
import time
import requests
from dotenv import load_dotenv

# Cargamos las variables del archivo .env a las variables de entorno del
# sistema. Esto es lo que hace que os.environ.get("OPENFDA_API_KEY") de más
# abajo SÍ encuentre la clave que hayas pegado en .env. Sin esta línea, .env
# sería solo un archivo de texto que nadie lee. Si no existe .env, no pasa
# nada: simplemente no se carga ninguna clave y seguimos en modo gratuito.
load_dotenv()


class OpenFDAClient:
    """
    Envoltorio ("wrapper") alrededor de la API de openFDA.

    Crear el cliente:
        client = OpenFDAClient()

    Y luego pedir datos, por ejemplo:
        aprobaciones = client.get_recent_approvals(days=7)
    """

    def __init__(self, base_url="https://api.fda.gov", api_key=None,
                 requests_per_minute=40, timeout=30, max_retries=3):
        self.base_url = base_url
        self.max_retries = max_retries
        # Si no nos pasan la clave, la buscamos en la variable de entorno
        # (que viene del archivo .env). Si tampoco está, queda None y
        # funcionamos en modo gratuito de 1.000 peticiones/día.
        self.api_key = api_key or os.environ.get("OPENFDA_API_KEY") or None
        self.timeout = timeout

        # --- Rate limiting (autocontrol de velocidad) ---
        # Calculamos cuántos segundos esperar entre peticiones para no
        # superar el límite que nos hemos puesto.
        self.min_interval = 60.0 / requests_per_minute  # seg. entre peticiones
        self._last_request_time = 0.0

    # ------------------------------------------------------------------
    # Motor interno: hace UNA petición a un endpoint
    # ------------------------------------------------------------------
    def _get(self, endpoint, params):
        """
        Hace una petición GET a un endpoint y devuelve la respuesta en JSON.
        Es interno (el "_" al principio es la convención de Python para
        decir "esto es de uso interno, no lo llames desde fuera").
        """
        # Añadir la API key al pedido si la tenemos
        if self.api_key:
            params = {**params, "api_key": self.api_key}
        url = f"{self.base_url}/{endpoint}.json"

        # Reintentamos ante fallos transitorios (429 = demasiadas peticiones,
        # 5xx = error del servidor, timeout/conexión) con espera creciente.
        intento = 0
        while True:
            # 1. Respetar el rate limit: si pedimos algo hace muy poco, esperamos
            elapsed = time.time() - self._last_request_time
            if elapsed < self.min_interval:
                time.sleep(self.min_interval - elapsed)

            # 2. Lanzar la petición; un timeout/conexión caída se reintenta
            try:
                response = requests.get(url, params=params, timeout=self.timeout)
                self._last_request_time = time.time()
            except (requests.exceptions.Timeout,
                    requests.exceptions.ConnectionError):
                if intento >= self.max_retries:
                    raise
                intento += 1
                time.sleep(2 ** intento)   # 2s, 4s, 8s...
                continue

            # 3. openFDA devuelve 404 cuando una búsqueda no tiene resultados.
            #    Eso NO es un error nuestro: devolvemos una lista vacía.
            if response.status_code == 404:
                return {"results": []}

            # 4. 429 o 5xx: esperar y reintentar (respetando Retry-After si viene)
            if response.status_code == 429 or response.status_code >= 500:
                if intento >= self.max_retries:
                    response.raise_for_status()   # nos rendimos: que suba el error
                intento += 1
                retry_after = response.headers.get("Retry-After")
                espera = (int(retry_after) if retry_after and retry_after.isdigit()
                          else 2 ** intento)
                time.sleep(espera)
                continue

            # 5. Cualquier otro error (4xx) lo avisamos sin reintentar
            response.raise_for_status()
            return response.json()

    def _get_results(self, endpoint, params):
        """Igual que _get pero devuelve solo la lista de 'results' (lo útil)."""
        data = self._get(endpoint, params)
        return data.get("results", [])

    # ==================================================================
    # LOS 5 ENDPOINTS DE openFDA
    # ==================================================================

    def search_drug_approvals(self, search=None, limit=10):
        """Endpoint /drug/drugsfda — Aprobaciones de fármacos (NDA/BLA/ANDA)."""
        params = {"limit": limit}
        if search:
            params["search"] = search
        return self._get_results("drug/drugsfda", params)

    def search_adverse_events(self, search=None, limit=10):
        """Endpoint /drug/event — Eventos adversos notificados (FAERS)."""
        params = {"limit": limit}
        if search:
            params["search"] = search
        return self._get_results("drug/event", params)

    def search_drug_labels(self, search=None, limit=10):
        """Endpoint /drug/label — Fichas técnicas / etiquetado (USPI)."""
        params = {"limit": limit}
        if search:
            params["search"] = search
        return self._get_results("drug/label", params)

    def search_enforcement(self, search=None, limit=10):
        """Endpoint /drug/enforcement — Recalls y retiradas de mercado."""
        params = {"limit": limit}
        if search:
            params["search"] = search
        return self._get_results("drug/enforcement", params)

    def search_ndc(self, search=None, limit=10):
        """Endpoint /drug/ndc — Catálogo National Drug Code."""
        params = {"limit": limit}
        if search:
            params["search"] = search
        return self._get_results("drug/ndc", params)

    # ==================================================================
    # ATAJOS DE ALTO NIVEL (más cómodos de usar)
    # ==================================================================

    def get_recent_approvals(self, days=7, limit=50):
        """
        Aprobaciones de fármacos en los últimos N días.
        Construye el filtro de fechas en el formato que entiende openFDA:
        un rango [fecha_inicio TO fecha_fin] sobre la fecha de la decisión.
        """
        end = time.strftime("%Y%m%d")  # hoy, formato 20260622
        start = time.strftime("%Y%m%d",
                              time.gmtime(time.time() - days * 86400))
        # Nota: el rango de openFDA usa espacios alrededor de TO ([inicio TO fin]).
        # 'requests' ya codifica los espacios solo; NO hay que poner '+' a mano.
        search = f"submissions.submission_status_date:[{start} TO {end}]"
        return self.search_drug_approvals(search=search, limit=limit)

    def get_recent_recalls(self, days=30, limit=50):
        """Recalls (retiradas) iniciadas en los últimos N días."""
        end = time.strftime("%Y%m%d")
        start = time.strftime("%Y%m%d",
                              time.gmtime(time.time() - days * 86400))
        search = f"report_date:[{start} TO {end}]"
        return self.search_enforcement(search=search, limit=limit)

    def get_events_for_drug(self, drug_name, limit=20):
        """Eventos adversos notificados para un fármaco concreto."""
        # Quitamos comillas/barras que romperían la query (ver _sanitizar_nombre)
        drug_name = (drug_name or "").replace('"', "").replace("\\", "").strip()
        search = f'patient.drug.medicinalproduct:"{drug_name}"'
        return self.search_adverse_events(search=search, limit=limit)


# ------------------------------------------------------------------
# Prueba real contra la FDA: "python -m src.ingestion.openfda_client"
# ------------------------------------------------------------------
if __name__ == "__main__":
    client = OpenFDAClient()
    modo = "con API key" if client.api_key else "sin API key (1.000/día)"
    print(f"Conectando a openFDA ({modo})...\n")

    print("Últimas retiradas de mercado (recalls):")
    recalls = client.get_recent_recalls(days=30, limit=3)
    if not recalls:
        print("  (sin resultados en el periodo)")
    for r in recalls:
        print(f"  - {r.get('recalling_firm')}: {r.get('reason_for_recall', '')[:70]}...")
