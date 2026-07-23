"""
test_session3.py — Pruebas rápidas (sin internet) de los módulos de análisis:
signal_detector, label_differ, trend_analyzer y competitive_mapper.

Ejecutar:  pytest tests/test_session3.py -v
"""

from src.analysis import signal_detector, label_differ, trend_analyzer, competitive_mapper


# ==================================================================
# signal_detector — estadística de farmacovigilancia
# ==================================================================

def test_prr_se_calcula_correctamente():
    # a/(a+b)=50/250=0.2 ; c/(c+d)=100/50100≈0.001996 ; PRR≈100.2
    prr = signal_detector.calculate_prr(50, 200, 100, 50000)
    assert round(prr, 1) == 100.2


def test_ror_se_calcula_correctamente():
    # ROR = (a*d)/(b*c) = (50*50000)/(200*100) = 125
    assert signal_detector.calculate_ror(50, 200, 100, 50000) == 125.0


def test_division_por_cero_devuelve_none():
    # Si no hay casos en "otros fármacos" no se puede calcular -> None
    assert signal_detector.calculate_prr(10, 5, 0, 100) is None
    assert signal_detector.calculate_ror(10, 0, 5, 100) is None


def test_evaluate_signal_detecta_senal_clara():
    res = signal_detector.evaluate_signal(50, 200, 100, 50000)
    assert res["is_signal"] is True            # cumple los 3 criterios de Evans


def test_evaluate_signal_no_senal_con_pocos_casos():
    # PRR alto pero solo a=2 casos (< 3) -> NO es señal (criterio de Evans)
    res = signal_detector.evaluate_signal(2, 1, 1, 50000)
    assert res["is_signal"] is False


# ------------------------------------------------------------------
# Rigor estadístico: intervalos de confianza, IC y criterio del ROR
# ------------------------------------------------------------------

def test_prr_ci_contiene_al_prr_y_supera_1():
    prr = signal_detector.calculate_prr(50, 200, 100, 50000)
    low, high = signal_detector.calculate_prr_ci(50, 200, 100, 50000)
    assert low < prr < high      # el intervalo rodea al valor puntual
    assert low > 1               # con estos datos, la señal es robusta


def test_ror_ci_contiene_al_ror_y_supera_1():
    ror = signal_detector.calculate_ror(50, 200, 100, 50000)  # = 125
    low, high = signal_detector.calculate_ror_ci(50, 200, 100, 50000)
    assert low < ror < high
    assert low > 1


def test_intervalo_mas_ancho_con_pocos_casos():
    # Mismo patrón, pero con MUCHAS menos notificaciones (a=3 vs a=300).
    # Con pocos casos la incertidumbre (anchura del intervalo) debe ser MAYOR.
    low_f, high_f = signal_detector.calculate_ror_ci(3, 100, 50, 50000)
    low_m, high_m = signal_detector.calculate_ror_ci(300, 100, 50, 50000)
    anchura_pocos = high_f / low_f
    anchura_muchos = high_m / low_m
    assert anchura_pocos > anchura_muchos


def test_ic_e_ic025_positivos_en_senal_clara():
    ic = signal_detector.calculate_ic(50, 200, 100, 50000)
    ic025 = signal_detector.calculate_ic025(50, 200, 100, 50000)
    assert ic > 0           # se notifica MÁS de lo esperado
    assert ic025 > 0        # incluso el límite inferior; señal robusta
    assert ic025 < ic       # el límite inferior siempre es menor que el IC


def test_ci_devuelve_none_si_alguna_celda_es_cero():
    assert signal_detector.calculate_prr_ci(10, 5, 0, 100) is None   # c = 0
    assert signal_detector.calculate_ror_ci(10, 0, 5, 100) is None   # b = 0


def test_evaluate_signal_incluye_metricas_nuevas():
    res = signal_detector.evaluate_signal(50, 200, 100, 50000)
    for clave in ("prr_ci_low", "prr_ci_high", "ror_ci_low", "ror_ci_high",
                  "ic", "ic025", "ror_signal"):
        assert clave in res
    assert res["ror_signal"] is True   # límite inferior del ROR > 1


# ==================================================================
# label_differ — cambios entre versiones de ficha
# ==================================================================

def test_diff_text_detecta_frase_anadida():
    old = "El fármaco está indicado para el melanoma."
    new = "El fármaco está indicado para el melanoma. También para cáncer de pulmón."
    res = label_differ.diff_text(old, new)
    assert res["changed"] is True
    assert len(res["added"]) == 1
    assert "pulmón" in res["added"][0]
    assert res["removed"] == []


def test_diff_text_sin_cambios():
    texto = "Texto idéntico en ambas versiones."
    res = label_differ.diff_text(texto, texto)
    assert res["changed"] is False


def test_diff_sections_marca_seccion_nueva():
    antigua = {"indications": "Indicado para melanoma."}
    nueva = {"indications": "Indicado para melanoma.",
             "warnings": "Riesgo de miocarditis."}
    cambios = label_differ.diff_label_sections(antigua, nueva)
    assert "warnings" in cambios
    assert cambios["warnings"]["status"] == "nueva"


# ==================================================================
# trend_analyzer — tendencias
# ==================================================================

EVENTOS = [
    {"event_type": "safety_alert", "therapeutic_area": "oncology", "event_date": "2026-06-18"},
    {"event_type": "safety_alert", "therapeutic_area": "oncology", "event_date": "2026-06-16"},
    {"event_type": "approval", "therapeutic_area": "cardiology", "event_date": "2026-05-10"},
]


def test_count_by_field_ordena_por_frecuencia():
    resultado = trend_analyzer.count_by_field(EVENTOS, "event_type")
    assert resultado[0] == ("safety_alert", 2)   # el más frecuente primero


def test_count_by_month_ordena_cronologicamente():
    resultado = trend_analyzer.count_by_month(EVENTOS)
    assert resultado == [("2026-05", 1), ("2026-06", 2)]


def test_rising_categories_detecta_subida():
    mayo = [e for e in EVENTOS if e["event_date"].startswith("2026-05")]
    junio = [e for e in EVENTOS if e["event_date"].startswith("2026-06")]
    cambios = dict(trend_analyzer.rising_categories(mayo, junio))
    assert cambios["safety_alert"] == 2          # subió +2 de mayo a junio
    assert cambios["approval"] == -1             # bajó -1


# ==================================================================
# competitive_mapper — mapa competitivo
# ==================================================================

DRUGS = [
    {"generic_name": "ipilimumab", "atc_code": "L01FF04",
     "first_approval_date": "2011-07-13", "source": "ema"},
    {"generic_name": "pembrolizumab", "atc_code": "L01FF02",
     "first_approval_date": "2014-09-04", "source": "both"},
    {"generic_name": "nivolumab", "atc_code": "L01FF01",
     "first_approval_date": "2014-12-22", "source": "both"},
]


def test_group_by_atc_class_agrupa_la_clase():
    grupos = competitive_mapper.group_by_atc_class(DRUGS)
    assert "L01FF" in grupos
    assert len(grupos["L01FF"]) == 3             # los 3 son de la misma clase


def test_landscape_identifica_first_to_market():
    landscape = competitive_mapper.build_landscape(DRUGS)
    info = landscape["L01FF"]
    assert info["first_to_market"] == "ipilimumab"   # el de 2011
    assert info["n_en_ambos_mercados"] == 2          # pembro y nivo
    assert info["timeline"][0]["generic_name"] == "ipilimumab"  # primero en el tiempo
