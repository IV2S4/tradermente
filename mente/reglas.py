"""El analista: indicadores y reglas.

Una estrategia es solo datos (no codigo), así que lo que se aprende de un video
nunca puede ejecutar nada raro: o encaja en estas piezas, o se rechaza.
"""
import math

INDICADORES = {"precio", "abre", "alto", "bajo", "sma", "ema", "rsi", "atr", "max", "min",
               "macd", "macd_senal", "banda_alta", "banda_baja", "volumen", "volumen_medio", "cambio", "williams", "precio_antes", "numero"}
OPERADORES = {">", "<", "cruza_arriba", "cruza_abajo"}
ESCALA = {"rsi": (0, 100), "williams": (-100, 0)}
PRECIOS = {"precio", "abre", "alto", "bajo", "sma", "ema", "max", "min", "banda_alta", "banda_baja", "precio_antes"}
SIN_PERIODO = {"precio", "abre", "alto", "bajo", "macd", "macd_senal", "volumen", "numero"}


class Serie:
    """Velas de un activo con indicadores calculados una sola vez."""

    def __init__(self, velas):
        self.v = velas
        self.t = [x[0] for x in velas]
        self.o = [x[1] for x in velas]
        self.h = [x[2] for x in velas]
        self.l = [x[3] for x in velas]
        self.c = [x[4] for x in velas]
        self.vol = [x[5] for x in velas]
        self._m = {}

    def __len__(self):
        return len(self.v)

    def ind(self, nombre, n=0):
        k = (nombre, n)
        if k not in self._m:
            self._m[k] = self._calc(nombre, n)
        return self._m[k]

    def _calc(self, nombre, n):
        c = self.c
        if nombre == "precio":
            return c
        if nombre in ("abre", "alto", "bajo"):
            return {"abre": self.o, "alto": self.h, "bajo": self.l}[nombre]
        if nombre == "volumen":
            return self.vol
        if nombre == "sma":
            return _sma(c, n)
        if nombre == "volumen_medio":
            return _sma(self.vol, n)
        if nombre == "ema":
            return _ema(c, n)
        if nombre == "rsi":
            return _rsi(c, n)
        if nombre == "atr":
            return _atr(self.h, self.l, c, n)
        if nombre == "max":  # máximo de las n velas ANTERIORES (no incluye la actual)
            return _extremo(self.h, n, max)
        if nombre == "min":
            return _extremo(self.l, n, min)
        if nombre == "cambio":  # % de cambio en n velas
            return [None if i < n else (c[i] / c[i - n] - 1) * 100 for i in range(len(c))]
        if nombre == "precio_antes":  # el cierre de hace n velas
            return [None if i < n else c[i - n] for i in range(len(c))]
        if nombre == "williams":  # Williams %R: de -100 (muy vendido) a 0 (muy comprado)
            r = [None] * len(c)
            for i in range(n - 1, len(c)):
                a, b = max(self.h[i - n + 1:i + 1]), min(self.l[i - n + 1:i + 1])
                r[i] = -100 * (a - c[i]) / (a - b) if a > b else -50.0
            return r
        if nombre == "macd":
            a, b = self.ind("ema", 12), self.ind("ema", 26)
            return [None if x is None or y is None else x - y for x, y in zip(a, b)]
        if nombre == "macd_senal":
            m = self.ind("macd")
            k = next((i for i, x in enumerate(m) if x is not None), len(m))
            return [None] * k + _ema(m[k:], 9)
        if nombre in ("banda_alta", "banda_baja"):
            s = self.ind("sma", n)
            d = _desv(c, n)
            g = 2 if nombre == "banda_alta" else -2
            return [None if x is None else x + g * y for x, y in zip(s, d)]
        raise ValueError("indicador desconocido: " + nombre)


def _sma(x, n):
    r, s = [None] * len(x), 0.0
    for i, v in enumerate(x):
        s += v
        if i >= n:
            s -= x[i - n]
        if i >= n - 1:
            r[i] = s / n
    return r


def _desv(x, n):
    r, s, s2 = [0.0] * len(x), 0.0, 0.0
    for i, v in enumerate(x):
        s += v
        s2 += v * v
        if i >= n:
            s -= x[i - n]
            s2 -= x[i - n] ** 2
        if i >= n - 1:
            r[i] = math.sqrt(max(0.0, s2 / n - (s / n) ** 2))
    return r


def _ema(x, n):
    r = [None] * len(x)
    if len(x) < n:
        return r
    e = sum(x[:n]) / n
    r[n - 1] = e
    k = 2 / (n + 1)
    for i in range(n, len(x)):
        e += (x[i] - e) * k
        r[i] = e
    return r


def _rsi(c, n):
    r = [None] * len(c)
    if len(c) <= n:
        return r
    g = p = 0.0
    for i in range(1, n + 1):
        d = c[i] - c[i - 1]
        g += max(d, 0)
        p += max(-d, 0)
    g, p = g / n, p / n
    r[n] = 100.0 if p == 0 else 100 - 100 / (1 + g / p)
    for i in range(n + 1, len(c)):
        d = c[i] - c[i - 1]
        g = (g * (n - 1) + max(d, 0)) / n
        p = (p * (n - 1) + max(-d, 0)) / n
        r[i] = 100.0 if p == 0 else 100 - 100 / (1 + g / p)
    return r


def _atr(h, l, c, n):
    r = [None] * len(c)
    if len(c) <= n:
        return r
    tr = [h[0] - l[0]] + [max(h[i] - l[i], abs(h[i] - c[i - 1]), abs(l[i] - c[i - 1])) for i in range(1, len(c))]
    a = sum(tr[1:n + 1]) / n
    r[n] = a
    for i in range(n + 1, len(c)):
        a = (a * (n - 1) + tr[i]) / n
        r[i] = a
    return r


def _extremo(x, n, f):
    return [None if i < n else f(x[i - n:i]) for i in range(len(x))]


def falta(s, c, i):
    """Cuanto le falta a una condicion: 0 = ya se cumple, 1 = mas o menos un dia normal de movimiento."""
    if cumple(s, c, i):
        return 0.0
    a, b = _val(s, c["izq"], i), _val(s, c["der"], i)
    atr = s.ind("atr", 14)[i]
    if a is None or b is None or not atr:
        return 99.0
    if (c["op"] == "cruza_arriba" and a > b) or (c["op"] == "cruza_abajo" and a < b):
        return 6.0  # ya cruzo antes: tiene que volver y cruzar otra vez
    que = {c["izq"]["ind"], c["der"]["ind"]}
    if que & {"rsi", "williams"}:
        return abs(a - b) / 12
    if que & {"volumen", "volumen_medio"}:
        return abs(a / b - 1) if b else 99.0
    if "cambio" in que:
        return abs(a - b) / (100 * atr / s.c[i])
    return abs(a - b) / atr


# ---------------------------------------------------------------- estrategias

def _op(txt):
    """'sma:20' -> {'ind':'sma','n':20}   '30' -> numero"""
    if isinstance(txt, (int, float)):
        return {"ind": "numero", "v": float(txt)}
    a, _, b = txt.partition(":")
    return {"ind": a, "n": int(b)} if b else {"ind": a}


def cond(izq, op, der):
    return {"izq": _op(izq), "op": op, "der": _op(der)}


def _validar_operando(o):
    if not isinstance(o, dict) or o.get("ind") not in INDICADORES:
        raise ValueError("pieza desconocida: %r" % (o,))
    if o["ind"] == "numero":
        v = float(o["v"])
        if not math.isfinite(v) or abs(v) > 1e7:
            raise ValueError("numero fuera de rango")
        return {"ind": "numero", "v": v}
    if o["ind"] in SIN_PERIODO:
        return {"ind": o["ind"]}
    n = int(o.get("n") or 0)
    if not (1 if o["ind"] == "precio_antes" else 2) <= n <= 250:
        raise ValueError("periodo fuera de rango: %s" % n)
    return {"ind": o["ind"], "n": n}


def _validar_cond(c):
    if c.get("op") not in OPERADORES:
        raise ValueError("comparacion desconocida: %r" % c.get("op"))
    a, b = _validar_operando(c["izq"]), _validar_operando(c["der"])
    if a == b:
        raise ValueError("compara una cosa consigo misma")
    for x, y in ((a, b), (b, a)):
        if x["ind"] in ESCALA:
            bajo, alto = ESCALA[x["ind"]]
            if y["ind"] not in ("numero", x["ind"]) or (y["ind"] == "numero" and not bajo < y["v"] < alto):
                raise ValueError("un valor imposible para %s" % x["ind"])
        if x["ind"] in PRECIOS and y["ind"] not in PRECIOS:
            raise ValueError("compara un precio con algo que no es un precio")
    return {"izq": a, "op": c["op"], "der": b}


def validar(e):
    """Devuelve una copia limpia de la estrategia o lanza ValueError."""
    ent = [_validar_cond(c) for c in (e.get("entrada") or [])]
    sal = [_validar_cond(c) for c in (e.get("salida") or [])]
    if not 1 <= len(ent) <= 5 or len(sal) > 4:
        raise ValueError("debe tener de 1 a 5 condiciones de entrada y hasta 4 de salida")
    stop = float(e.get("stop_atr") or 2.5)
    velas = int(e.get("max_velas") or 0)
    if not 0.5 <= stop <= 8 or not 0 <= velas <= 400:
        raise ValueError("stop o duracion fuera de rango")
    if not sal and not velas:
        velas = 20
    if e.get("ritmo") not in ("swing", "rapido"):
        raise ValueError("ritmo desconocido")
    return {"id": str(e["id"])[:60], "nombre": str(e["nombre"])[:80], "ritmo": e["ritmo"],
            "idea": str(e.get("idea") or "")[:300], "entrada": ent, "salida": sal,
            "stop_atr": stop, "stop_sigue": bool(e.get("stop_sigue")), "max_velas": velas}


def _val(s, o, i):
    if o["ind"] == "numero":
        return o["v"]
    return s.ind(o["ind"], o.get("n", 0))[i]


def cumple(s, c, i):
    a, b = _val(s, c["izq"], i), _val(s, c["der"], i)
    if a is None or b is None:
        return False
    if c["op"] == ">":
        return a > b
    if c["op"] == "<":
        return a < b
    if i == 0:
        return False
    a0, b0 = _val(s, c["izq"], i - 1), _val(s, c["der"], i - 1)
    if a0 is None or b0 is None:
        return False
    return (a0 <= b0 and a > b) if c["op"] == "cruza_arriba" else (a0 >= b0 and a < b)


def quiere_entrar(s, e, i):
    return all(cumple(s, c, i) for c in e["entrada"])


def quiere_salir(s, e, i):
    return any(cumple(s, c, i) for c in e["salida"])


def _frase_op(o):
    n = o.get("n")
    return {
        "precio": "el precio", "abre": "la apertura", "alto": "el alto", "bajo": "el bajo",
        "sma": "la media de %s velas" % n, "ema": "la media rápida de %s velas" % n,
        "rsi": "el RSI de %s" % n, "atr": "el ATR de %s" % n,
        "max": "el máximo de las últimas %s velas" % n, "min": "el mínimo de las últimas %s velas" % n,
        "macd": "el MACD", "macd_senal": "la línea de señal del MACD",
        "banda_alta": "la banda alta de %s" % n, "banda_baja": "la banda baja de %s" % n,
        "volumen": "el volumen", "volumen_medio": "el volumen medio de %s velas" % n,
        "cambio": "el cambio en %s velas (%%)" % n, "williams": "el Williams %%R de %s" % n,
        "precio_antes": "el cierre anterior" if n == 1 else "el cierre de hace %s velas" % n,
    }.get(o["ind"]) or ("%g" % o["v"])


def explicar(c):
    v = {">": "está por encima de", "<": "está por debajo de",
         "cruza_arriba": "cruza hacia arriba", "cruza_abajo": "cruza hacia abajo"}[c["op"]]
    return "%s %s %s" % (_frase_op(c["izq"]), v, _frase_op(c["der"]))


BASE = [validar(x) for x in [
    {"id": "cruce_20_50", "nombre": "Cruce 20/50", "ritmo": "swing", "stop_atr": 3,
     "idea": "Subirse cuando la tendencia corta le gana a la larga.",
     "entrada": [cond("sma:20", "cruza_arriba", "sma:50")], "salida": [cond("sma:20", "cruza_abajo", "sma:50")]},
    {"id": "donchian_20", "nombre": "Donchian 20/10", "ritmo": "swing", "stop_atr": 2.5,
     "idea": "Comprar cuando rompe el máximo de 20 días; salir si pierde el mínimo de 10.",
     "entrada": [cond("precio", ">", "max:20")], "salida": [cond("precio", "<", "min:10")]},
    {"id": "rebote_rsi", "nombre": "Rebote en tendencia", "ritmo": "swing", "stop_atr": 3, "max_velas": 10,
     "idea": "Comprar una caída brusca y corta dentro de una subida larga.",
     "entrada": [cond("precio", ">", "sma:200"), cond("rsi:2", "<", 10)], "salida": [cond("precio", ">", "sma:5")]},
    {"id": "momentum_100", "nombre": "Momentum 100 días", "ritmo": "swing", "stop_atr": 4, "stop_sigue": True,
     "idea": "Comprar los más fuertes en máximos de 100 días y dejarlos correr con un stop que sube.",
     "entrada": [cond("precio", ">", "max:100"), cond("precio", ">", "sma:200")],
     "salida": [cond("precio", "<", "sma:50")]},
    {"id": "macd_tendencia", "nombre": "MACD con tendencia", "ritmo": "swing", "stop_atr": 2.5,
     "idea": "Cruce del MACD, pero solo a favor de la tendencia larga.",
     "entrada": [cond("macd", "cruza_arriba", "macd_senal"), cond("precio", ">", "sma:200")],
     "salida": [cond("macd", "cruza_abajo", "macd_senal")]},
    {"id": "ema_9_21_h", "nombre": "Medias 9/21 por hora", "ritmo": "rapido", "stop_atr": 2,
     "idea": "Cruce rápido a favor de la tendencia de 200 horas.",
     "entrada": [cond("ema:9", "cruza_arriba", "ema:21"), cond("precio", ">", "ema:200")],
     "salida": [cond("ema:9", "cruza_abajo", "ema:21")]},
    {"id": "ruptura_24_h", "nombre": "Ruptura de 24 horas", "ritmo": "rapido", "stop_atr": 2.5,
     "idea": "Comprar cuando rompe el máximo de 24 velas con volumen.",
     "entrada": [cond("precio", ">", "max:24"), cond("volumen", ">", "volumen_medio:24"), cond("precio", ">", "ema:200")],
     "salida": [cond("precio", "<", "min:12")]},
    {"id": "rebote_rsi_h", "nombre": "Rebote por hora", "ritmo": "rapido", "stop_atr": 3, "max_velas": 24,
     "idea": "Comprar un susto corto dentro de una subida.",
     "entrada": [cond("precio", ">", "sma:200"), cond("rsi:2", "<", 5)], "salida": [cond("precio", ">", "sma:10")]},
]]
