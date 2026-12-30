"""La máquina del tiempo: prueba una estrategia en el pasado, sin hacer trampa.

- La señal sale al CERRAR una vela y se compra en la apertura de la siguiente.
- Siempre se cobran comisiones.
- Si una vela toca el stop, se asume lo peor: el stop salta primero.
- Los primeros 70% de los años son para ESTUDIAR; el 30% final es el EXAMEN.
"""
import bisect
import math
import time

from .reglas import Serie, cumple, quiere_entrar, quiere_salir

CORTE = 0.70


def contexto(s, i, mercado=None):
    """La 'foto' de la situación al comprar. Es lo que la mente recuerda después."""
    c = s.c[i]
    r = {}
    m200 = s.ind("sma", 200)[i]
    if m200:
        r["tendencia"] = "a favor" if c > m200 else "en contra"
    a = s.ind("atr", 14)
    if a[i]:
        base = a[max(0, i - 100)]
        if base and i >= 100:
            x = (a[i] / c) / (base / s.c[max(0, i - 100)])
            r["movimiento"] = "agitado" if x > 1.4 else "dormido" if x < 0.7 else "normal"
        m20 = s.ind("sma", 20)[i]
        if m20:
            e = (c - m20) / a[i]
            r["estirado"] = "muy arriba" if e > 2.5 else "muy abajo" if e < -2 else "normal"
    q = s.ind("rsi", 14)[i]
    if q is not None:
        r["rsi"] = "sobrecomprado" if q > 70 else "sobrevendido" if q < 35 else "medio"
    if mercado:
        m = mercado(s.t[i])
        if m:
            r["mercado"] = m
    return r


def termometro(serie_diaria):
    """Dice si el mercado general sube o baja, usando solo días YA cerrados."""
    m = serie_diaria.ind("sma", 200)

    def f(t):
        k = bisect.bisect_left(serie_diaria.t, t - 86400 + 1) - 1
        if k < 0 or m[k] is None:
            return None
        return "sube" if serie_diaria.c[k] > m[k] else "baja"
    return f


def recorrer(s, e, costo, activo="", clase="", mercado=None):
    ops, n, i = [], len(s), 0
    if n < 60:
        return ops
    atr = s.ind("atr", 14)
    k = int(n * CORTE)
    corte_t = s.t[k]
    # Lo que daba tener el activo quieto, medido aparte en cada epoca
    quieto = (math.log(s.c[k] / s.c[0]) / k, math.log(s.c[-1] / s.c[k]) / max(1, n - 1 - k))
    while i < n - 1:
        if atr[i] is None or not quiere_entrar(s, e, i):
            i += 1
            continue
        ent = s.o[i + 1]
        stop = ent - e["stop_atr"] * atr[i]
        if stop <= 0:
            i += 1
            continue
        riesgo = (ent - stop) / ent
        j, alto, bajo, sal, motivo = i + 1, ent, ent, None, None
        while True:
            if s.o[j] <= stop and j > i + 1:
                sal, motivo = s.o[j], "stop"
            elif s.l[j] <= stop:
                sal, motivo = stop, "stop"
            if sal is not None:
                bajo = min(bajo, sal)
                break
            alto, bajo = max(alto, s.h[j]), min(bajo, s.l[j])
            if j == n - 1:
                sal, motivo = s.c[j], "sigue abierta"
                break
            if quiere_salir(s, e, j):
                j += 1
                sal, motivo = s.o[j], "regla"
                break
            if e["max_velas"] and j - i >= e["max_velas"]:
                j += 1
                sal, motivo = s.o[j], "tiempo"
                break
            if e["stop_sigue"] and atr[j]:
                stop = max(stop, s.c[j] - e["stop_atr"] * atr[j])
            j += 1
        examen = s.t[i + 1] >= corte_t
        ret = sal * (1 - costo) / (ent * (1 + costo)) - 1
        ops.append({"activo": activo, "clase": clase, "t": s.t[i + 1], "t_sal": s.t[j], "ent": ent, "sal": sal,
                    "ret": ret, "velas": j - i, "motivo": motivo, "riesgo": riesgo,
                    "mejor": alto / ent - 1, "peor": bajo / ent - 1,
                    "ventaja": math.log(max(1e-9, 1 + ret)) - quieto[examen] * (j - i),
                    "examen": examen, "ctx": contexto(s, i, mercado)})
        i = max(j, i + 1)
    return ops


def _t_por_mes(ops, campo):
    """Que tan difícil es que sea suerte. Agrupa por mes porque las operaciones del mismo mes se parecen."""
    meses = {}
    for o in ops:
        meses.setdefault(time.strftime("%Y-%m", time.gmtime(o["t"])), []).append(o[campo])
    x = [sum(v) / len(v) for v in meses.values()]
    if len(x) < 4:
        return 0.0
    m = sum(x) / len(x)
    d = math.sqrt(sum((a - m) ** 2 for a in x) / (len(x) - 1))
    return m / (d / math.sqrt(len(x))) if d > 0 else 0.0


def resumen(ops):
    if not ops:
        return {"n": 0, "acierto": 0, "media": 0, "pf": 0, "ventaja": 0, "t": 0, "t_ventaja": 0, "peor": 0}
    g = sum(o["ret"] for o in ops if o["ret"] > 0)
    p = -sum(o["ret"] for o in ops if o["ret"] <= 0)
    return {"n": len(ops), "acierto": sum(o["ret"] > 0 for o in ops) / len(ops),
            "media": sum(o["ret"] for o in ops) / len(ops), "pf": min(99.0, g / p) if p > 0 else 99.0,
            "ventaja": sum(o["ventaja"] for o in ops) / len(ops),
            "t": _t_por_mes(ops, "ret"), "t_ventaja": _t_por_mes(ops, "ventaja"), "peor": min(o["ret"] for o in ops)}


def exigencia(intentos):
    """Mientras mas ideas se prueban, mas facil es que una salga bien por pura suerte:
    este es el mejor resultado que se espera del azar tras 'intentos' pruebas."""
    return max(2.0, math.sqrt(2 * math.log(max(2, intentos))))


def calificar(ops, exigente=0):
    """Pone la nota. 'exigente' (un número) es para lo aprendido (videos, evolucion): prueban muchas ideas
    y alguna siempre sale bien por suerte, así que se les pide más."""
    est, exa = resumen([o for o in ops if not o["examen"]]), resumen([o for o in ops if o["examen"]])
    tot = resumen(ops)
    if est["n"] < 15 or exa["n"] < 8:
        nota = "pocos datos"
    elif (est["pf"] > 1.1 and exa["pf"] > 1.1 and exa["ventaja"] > 0 and est["ventaja"] > 0
          and tot["t_ventaja"] >= (exigente or 1.5)):
        nota = "aprobada"
    elif est["pf"] > 1.0 and exa["pf"] > 1.0:
        nota = "a prueba"
    else:
        nota = "reprobada"
    return {"nota": nota, "estudio": est, "examen": exa, "total": tot}
