"""El guardia: tiene la ultima palabra. Ni la IA ni los videos pueden cambiar sus limites."""
import time


def dia_local(t=None):
    return time.strftime("%Y-%m-%d", time.localtime(t))


def revisar_frenos(mem, cfg, total):
    """Actualiza los frenos con el valor actual. Devuelve (puede_comprar, razon)."""
    g = cfg["guardia"]
    pico = max(total, mem.dame("pico") or total)
    mem.pon("pico", pico)
    dia = mem.dame("dia") or {}
    if dia.get("fecha") != dia_local():
        dia = {"fecha": dia_local(), "valor": total}
        mem.pon("dia", dia)
    if total < pico * (1 - g["caida_maxima"]) and not mem.dame("freno"):
        mem.pon("freno", "Bajó más de %d%% desde su punto más alto." % round(g["caida_maxima"] * 100))
        mem.anota("freno", "FRENO DE EMERGENCIA: " + mem.dame("freno") + " No compra nada hasta que tú lo reanudes.")
    if mem.dame("freno"):
        return False, "freno de emergencia: " + mem.dame("freno")
    if mem.dame("pausa"):
        return False, "en pausa por ti"
    if total < dia["valor"] * (1 - g["perdida_diaria_maxima"]):
        return False, "hoy ya perdió %d%%: sigue mañana" % round(g["perdida_diaria_maxima"] * 100)
    return True, ""


def tamano(cfg, nota, factor, valor_ritmo, efectivo, precio, stop, costo, abiertas, clase):
    """Cuanto comprar. Devuelve (dolares, razon_si_es_cero)."""
    g = cfg["guardia"]
    if len(abiertas) >= g["maximo_posiciones_por_ritmo"]:
        return 0, "ya hay %d posiciones abiertas" % len(abiertas)
    dist = (precio - stop) / precio + 2 * costo
    if dist <= 0:
        return 0, "stop invalido"
    riesgo = g["riesgo_aprobada"] if nota == "aprobada" else g["riesgo_a_prueba"]
    d = valor_ritmo * riesgo * min(1.0, max(0.0, factor)) / dist
    d = min(d, valor_ritmo * g["maximo_por_posicion"], efectivo / (1 + costo))
    en_clase = sum(p["cant"] * p["precio"] for p in abiertas if p["clase"] == clase)
    d = min(d, valor_ritmo * g["maximo_por_clase"] - en_clase)
    if d < g["compra_minima"]:
        return 0, "la compra saldría muy pequeña o ya hay demasiado en %s" % clase
    return round(d, 2), ""
