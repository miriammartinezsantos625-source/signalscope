"""
llm_client.py — Cliente para hablar con Ollama (IA local) desde Python.

Esta es la pieza base de la Sesión 4: el "teléfono" para llamar al modelo
Llama que corre en tu propio Mac. Las demás piezas (summarizer, classifier,
etc.) NO hablan con Ollama directamente: todas pasan por aquí.

Conceptos clave:
  - Servidor local: Ollama escucha en http://localhost:11434 (tu máquina, NO internet).
  - API HTTP: le mandamos un JSON con {model, prompt} y nos devuelve un JSON con {response}.
    Es EL MISMO patrón que openfda_client.py, pero apuntando a localhost.
  - Fallback graceful: si Ollama está apagado, no reventamos el programa;
    avisamos con una excepción clara que las capas de arriba pueden capturar.
"""

import requests


class LLMUnavailableError(Exception):
    """
    Se lanza cuando Ollama no responde (servidor apagado, modelo no descargado,
    o tardó demasiado). Las piezas de arriba la capturan para degradar con
    elegancia en vez de romperse.
    """
    pass


class LLMClient:
    """
    Envoltorio ("wrapper") alrededor de la API local de Ollama.

    Crear el cliente:
        llm = LLMClient()

    Y luego pedirle texto:
        respuesta = llm.generate("Resume esto en una frase: ...")
    """

    def __init__(self, base_url="http://localhost:11434", model="llama3.1:8b",
                 timeout=120, temperature=0.2):
        # Quitamos una posible "/" final para no acabar con dobles barras en la URL
        self.base_url = base_url.rstrip("/")
        self.model = model
        self.timeout = timeout
        self.temperature = temperature

    # ------------------------------------------------------------------
    # ¿Está Ollama encendido y con el modelo listo?
    # ------------------------------------------------------------------
    def is_available(self):
        """
        Devuelve True si el servidor de Ollama responde, False si no.
        Útil para comprobar ANTES de lanzar trabajo pesado (informe semanal).
        No lanza excepción: solo informa con un sí/no.
        """
        try:
            response = requests.get(f"{self.base_url}/api/tags", timeout=5)
            return response.status_code == 200
        except requests.exceptions.RequestException:
            return False

    # ------------------------------------------------------------------
    # Motor: manda UN prompt al modelo y devuelve su texto
    # ------------------------------------------------------------------
    def generate(self, prompt, system=None, fmt=None):
        """
        Manda 'prompt' al modelo y devuelve SOLO el texto de respuesta (str).

        - prompt: la instrucción/pregunta para el modelo.
        - system: (opcional) instrucción de "rol", ej. "Eres un experto regulatorio".
                  Orienta el comportamiento del modelo sin mezclarse con el prompt.
        - fmt: (opcional) si vale "json", Ollama OBLIGA a que la salida sea
               JSON válido. Útil para el clasificador (salida estructurada).

        Si Ollama no responde, lanza LLMUnavailableError (fallback graceful).
        """
        # 1. Construir el JSON del pedido, igual que vimos a mano con curl.
        payload = {
            "model": self.model,
            "prompt": prompt,
            "stream": False,                       # respuesta de golpe, no letra a letra
            "options": {"temperature": self.temperature},
        }
        if system:
            payload["system"] = system
        if fmt:
            payload["format"] = fmt                # ej. "json" => salida JSON válida garantizada

        # 2. Mandar la petición y capturar los fallos de conexión con elegancia.
        try:
            response = requests.post(
                f"{self.base_url}/api/generate",
                json=payload,                      # requests convierte el dict a JSON solo
                timeout=self.timeout,
            )
            response.raise_for_status()
        except requests.exceptions.RequestException as e:
            # Servidor apagado, timeout, modelo inexistente... todo cae aquí.
            raise LLMUnavailableError(
                f"No se pudo contactar con Ollama en {self.base_url}. "
                f"¿Está corriendo y el modelo '{self.model}' descargado? "
                f"Detalle: {e}"
            )

        # 3. Sacar SOLO el campo 'response' del JSON que vuelve. Si Ollama
        #    devolviera algo que no es un JSON-objeto, lo tratamos como fallo
        #    (LLMUnavailableError) para que las capas de arriba degraden bien.
        try:
            data = response.json()
        except ValueError:
            raise LLMUnavailableError(
                f"Ollama devolvió una respuesta no-JSON desde {self.base_url}."
            )
        if not isinstance(data, dict):
            raise LLMUnavailableError(
                "Ollama devolvió un JSON inesperado (no era un objeto)."
            )
        return data.get("response", "").strip()


# ------------------------------------------------------------------
# Prueba real contra Ollama: "python -m src.intelligence.llm_client"
# ------------------------------------------------------------------
if __name__ == "__main__":
    llm = LLMClient()

    print(f"¿Ollama disponible? {'SÍ ✅' if llm.is_available() else 'NO ❌'}\n")

    pregunta = "Responde en una sola frase: ¿qué es la farmacovigilancia?"
    print(f"Pregunta: {pregunta}")
    try:
        print(f"Respuesta: {llm.generate(pregunta)}")
    except LLMUnavailableError as e:
        print(f"[Fallback] {e}")
