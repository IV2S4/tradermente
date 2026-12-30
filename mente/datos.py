"""El vigia: trae precios reales y los revisa antes de que nadie los use.

Una vela es una tupla (t, abre, alto, bajo, cierra, volumen).
"""
import json
import os
import time
import urllib.parse

from .base import DATOS, pedir

CACHE = os.path.join(DATOS, "cache")
os.makedirs(CACHE, exist_ok=True)
VENCE = {"1d": 30 * 60, "1h": 9 * 60}
DURACION = {"1d": 86400, "1h": 3600}


def limpiar(bruto, intervalo, ahora=None):
    """Convierte la respuesta de Yahoo en velas TERMINADAS + precio actual."""
    ahora = ahora or time.time()
    res = bruto["chart"]["result"][0]
    meta = res["meta"]
    q = res["indicators"]["quote"][0]
    aj = (res["indicators"].get("adjclose") or [{}])[0].get("adjclose")
    es_cripto = meta.get("instrumentType") == "CRYPTOCURRENCY"
    velas = []
    for i, t in enumerate(res.get("timestamp") or []):
        o, h, l, c, v = (q[k][i] for k in ("open", "high", "low", "close", "volume"))
        if None in (o, h, l, c) or min(o, h, l, c) <= 0:
            continue
        # Los dividendos se descuentan del pasado para no inventar caidas
        f = (aj[i] / c) if (aj and aj[i]) else 1.0
        o, h, l, c = o * f, h * f, l * f, c * f
        h, l = max(o, h, l, c), min(o, h, l, c)
        if velas and t <= velas[-1][0]:
            continue
        velas.append((int(t), o, h, l, c, v or 0))
    reg = (meta.get("currentTradingPeriod") or {}).get("regular") or {}
    if velas:
        t = velas[-1][0]
        if intervalo == "1d":
            if es_cripto:
                sin_terminar = t // 86400 == int(ahora) // 86400
            else:
                sin_terminar = t >= reg.get("start", 0) and ahora < reg.get("end", 0) + 300
        else:
            fin = t + 3600
            if not es_cripto and reg.get("end") and t < reg["end"]:
                fin = min(fin, reg["end"])
            sin_terminar = ahora < fin
        if sin_terminar:
            velas.pop()
    abierto = es_cripto or (reg.get("start", 0) <= ahora < reg.get("end", 0))
    return {
        "velas": velas,
        "precio": meta.get("regularMarketPrice"),
        "hora_precio": meta.get("regularMarketTime", 0),
        "abierto": abierto,
        "nombre": meta.get("shortName") or meta.get("symbol"),
        "bajado": ahora,
    }


def _ruta(activo, intervalo, rango):
    return os.path.join(CACHE, "%s_%s_%s.json" % (activo.replace("^", "_"), intervalo, rango))


def traer(activo, intervalo="1d", rango="10y", fresco=False):
    """Devuelve velas; usa lo guardado si es reciente o si no hay internet."""
    ruta = _ruta(activo, intervalo, rango)
    guardado = None
    if os.path.exists(ruta):
        try:
            with open(ruta, encoding="utf-8") as f:
                guardado = json.load(f)
        except Exception:
            guardado = None
    if guardado and not fresco and time.time() - guardado["bajado"] < VENCE[intervalo]:
        return guardado
    url = "https://query1.finance.yahoo.com/v8/finance/chart/%s?range=%s&interval=%s" % (
        urllib.parse.quote(activo), rango, intervalo)
    try:
        d = limpiar(json.loads(pedir(url)), intervalo)
        if not d["velas"]:
            raise RuntimeError("sin velas")
        tmp = ruta + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(d, f)
        os.replace(tmp, ruta)
        time.sleep(0.25)
        return d
    except Exception as e:
        if guardado:
            guardado["viejo"] = True
            guardado["aviso"] = str(e)
            return guardado
        raise


def precio_confiable(activo, d, ahora=None):
    """Antes de operar: el precio debe ser fresco y, en cripto, coincidir con Coinbase."""
    ahora = ahora or time.time()
    if d.get("viejo") or not d.get("precio"):
        return False, "precio viejo"
    if ahora - d["hora_precio"] > 25 * 60:
        return False, "el último precio tiene más de 25 minutos"
    if activo.endswith("-USD"):
        try:
            otro = float(json.loads(pedir(
                "https://api.exchange.coinbase.com/products/%s/ticker" % activo, espera=10, intentos=1))["price"])
        except Exception:
            return True, "sin segunda fuente"
        if abs(otro / d["precio"] - 1) > 0.02:
            return False, "dos fuentes no coinciden en el precio"
    return True, "ok"
