"""La mente: saca lecciones, hace autopsias y recuerda antes de volver a comprar.

Regla de oro: UN error puede ser mala suerte. Por eso reacciona en escalones:
  1a perdida en la misma situación  -> la proxima vez entra con la mitad
  2a seguida                        -> con la cuarta parte
  3a seguida                        -> descansa 30 días
Y solo prohíbe del todo una situación cuando los numeros lo demuestran.
"""
import json
import time

from .simulador import _t_por_mes, calificar, resumen

DICE = {
    "tendencia": {"a favor": "a favor de la tendencia larga", "en contra": "en contra de la tendencia larga"},
    "movimiento": {"agitado": "con el precio muy agitado", "dormido": "con el mercado dormido", "normal": "con movimiento normal"},
    "estirado": {"muy arriba": "cuando ya había subido demasiado", "muy abajo": "después de una caída fuerte", "normal": "con el precio cerca de su media"},
    "rsi": {"sobrecomprado": "con el RSI sobrecomprado", "sobrevendido": "con el RSI sobrevendido", "medio": "con el RSI en zona media"},
    "mercado": {"sube": "con el mercado general subiendo", "baja": "con el mercado general bajando"},
}
CLASE = {"cripto": "cripto", "accion": "acciones", "etf": "ETF"}


def lecciones_del_pasado(mem, estrategia, ops):
    """Busca situaciones que perdieron en el estudio Y TAMBIEN en el examen."""
    grupos = {}
    for o in ops:
        for k, v in o["ctx"].items():
            if v not in ("normal", "medio"):
                grupos.setdefault((o["clase"], k, v), []).append(o)
    ahora = time.time()
    vivas = set()
    clases = {}
    for o in ops:
        clases.setdefault((o["clase"], o["examen"]), []).append(o)
    malas = {}
    for c in {o["clase"] for o in ops}:
        g = [o for o in ops if o["clase"] == c]
        if calificar(g)["nota"] == "reprobada":  # si falla en todo, basta con una leccion
            malas[c] = g
            t = resumen(g)
            clave = "h|%s|%s|todo|todo" % (estrategia["id"], c)
            vivas.add(clave)
            x = resumen([o for o in g if o["examen"]])
            texto = "%s en %s: no usarla. En su examen, con %d casos recientes y ya con comisiones, acertó %d%% y el resultado medio fue %.2f%% por operación." % (
                estrategia["nombre"], CLASE[c], x["n"], round(x["acierto"] * 100), x["media"] * 100)
            mem.x("""INSERT INTO lecciones VALUES(?,?,?,?,?,?,?,1,?,?) ON CONFLICT(clave) DO UPDATE SET texto=excluded.texto,
                  casos=excluded.casos,acierto=excluded.acierto,media=excluded.media,cambiada=excluded.cambiada""",
                  clave, "evitar", texto, t["n"], t["acierto"], t["media"], "historia", ahora, ahora)
    for (clase, k, v), g in grupos.items():
        if clase in malas:
            continue
        est, exa = [o for o in g if not o["examen"]], [o for o in g if o["examen"]]
        if len(est) < 20 or len(exa) < 8:
            continue
        a, b, t = resumen(est), resumen(exa), resumen(g)
        tipo = None
        if a["media"] < 0 and b["media"] < 0 and _t_por_mes(est, "ret") < -1.3:
            tipo = "evitar"
        elif (a["ventaja"] > 0 and b["ventaja"] > 0 and _t_por_mes(est, "ventaja") > 1.3
              and a["ventaja"] > resumen(clases[(clase, False)])["ventaja"] and b["ventaja"] > resumen(clases[(clase, True)])["ventaja"]):
            # "Funciona mejor" = le gana a tener el activo quieto Y al resto de sus propias compras
            tipo = "funciona"
        if not tipo:
            continue
        clave = "h|%s|%s|%s|%s" % (estrategia["id"], clase, k, v)
        vivas.add(clave)
        texto = "%s en %s: %s %s. En %d casos del pasado acertó %d%% y %s %.2f%% por operación." % (
            estrategia["nombre"], CLASE[clase], "evitar comprar" if tipo == "evitar" else "funciona mejor",
            DICE[k][v], t["n"], round(t["acierto"] * 100), "perdió" if t["media"] < 0 else "ganó", abs(t["media"] * 100))
        mem.x("""INSERT INTO lecciones VALUES(?,?,?,?,?,?,?,1,?,?) ON CONFLICT(clave) DO UPDATE SET
              tipo=excluded.tipo,texto=excluded.texto,casos=excluded.casos,acierto=excluded.acierto,
              media=excluded.media,cambiada=excluded.cambiada""",
              clave, tipo, texto, t["n"], t["acierto"], t["media"], "historia", ahora, ahora)
    for x in mem.q("SELECT clave FROM lecciones WHERE clave LIKE ?", "h|%s|%%" % estrategia["id"]):
        if x["clave"] not in vivas:
            mem.x("DELETE FROM lecciones WHERE clave=?", x["clave"])


def opinion(mem, e, clase, activo, ctx, ahora=None):
    """Antes de comprar: que recuerdo de esto? Devuelve (multiplicador, razones, claves)."""
    ahora = ahora or time.time()
    factor, razones, claves = 1.0, [], []
    for x in mem.q("SELECT * FROM lecciones WHERE tipo='evitar' AND activa=1"):
        p = x["clave"].split("|")
        if p[1] == e["id"] and p[2] == clase and ctx.get(p[3]) == p[4]:
            factor = 0.0
            razones.append(x["texto"])
            claves.append(x["clave"])
    seguidas, ultima = 0, None
    for o in mem.q("""SELECT ret,t_sal FROM operaciones WHERE estrategia=? AND activo=? AND t_sal IS NOT NULL
                      ORDER BY t_sal DESC LIMIT 6""", e["id"], activo):
        if o["ret"] >= 0:
            break
        seguidas += 1
        ultima = ultima or o["t_sal"]
    if seguidas >= 3:
        if ahora - ultima < 30 * 86400:
            factor = 0.0
            razones.append("Ya falló %d veces seguidas con %s: descansa 30 días." % (seguidas, activo))
        else:
            factor = min(factor, 0.25)
            razones.append("Vuelve de su descanso con %s: entra con la cuarta parte." % activo)
    elif seguidas:
        factor = min(factor, 0.5 if seguidas == 1 else 0.25)
        razones.append("La última vez con %s perdió: esta vez entra con %s." % (
            activo, "la mitad" if seguidas == 1 else "la cuarta parte"))
    return factor, razones, claves


def autopsia(op, e):
    """Que paso de verdad en una operación cerrada."""
    ctx = json.loads(op["ctx"])
    riesgo = max(1e-9, 1 - op["stop_ini"] / op["ent"])
    mejor = op["alto"] / op["ent"] - 1
    causas = []
    if op["ret"] >= 0:
        if mejor > 0 and op["ret"] < mejor * 0.4 and mejor > riesgo:
            causas.append("Ganó, pero devolvió más de la mitad de lo que llegó a tener (%.1f%%)." % (mejor * 100))
        else:
            causas.append("Hizo lo que esperaba la regla.")
        return " ".join(causas)
    if ctx.get("tendencia") == "en contra":
        causas.append("Compró en contra de la tendencia larga.")
    if ctx.get("mercado") == "baja":
        causas.append("El mercado general venía bajando.")
    if ctx.get("estirado") == "muy arriba":
        causas.append("Entró tarde: el precio ya había subido mucho.")
    if ctx.get("movimiento") == "agitado":
        causas.append("El precio estaba muy agitado.")
    if mejor > riesgo:
        causas.append("Llegó a ganar %.1f%% y se le escapó." % (mejor * 100))
    if op["motivo"] == "stop" and op["sal"] < op["stop"] * 0.995:
        causas.append("El precio saltó por debajo del stop (hueco).")
    return " ".join(causas) or "No hay un error claro: parece una perdida normal del juego."


def revisar_despues(mem, op, serie_velas):
    """Dias después mira si el stop estaba muy pegado (el precio volvió a subir)."""
    despues = [v for v in serie_velas if v[0] > op["t_sal"]][:10]
    if len(despues) < 10:
        return False
    extra = ""
    if op["motivo"] == "stop" and op["ret"] < 0 and max(v[2] for v in despues) > op["ent"]:
        extra = " Revisión: después del stop el precio volvió a subir; el stop pudo estar muy pegado."
    mem.x("UPDATE operaciones SET revisada=1, autopsia=autopsia||? WHERE id=?", extra, op["id"])
    return True


def aprender_de_vivo(mem, estrategias):
    """Lecciones de lo vivido (incluye 'fantasmas': lo que NO compro, para saber si hizo bien)."""
    nombres = {e["id"]: e["nombre"] for e in estrategias}
    grupos, fant = {}, {}
    for o in mem.q("SELECT * FROM operaciones WHERE t_sal IS NOT NULL"):
        if o["fantasma"]:
            for c in json.loads(o["leccion"] or "[]"):
                fant.setdefault(c, []).append(o["ret"])
        for k, v in json.loads(o["ctx"]).items():
            if v not in ("normal", "medio"):
                grupos.setdefault((o["estrategia"], o["clase"], k, v), []).append(o["ret"])
    ahora, nuevas = time.time(), []
    for (est, clase, k, v), r in grupos.items():
        clave = "v|%s|%s|%s|%s" % (est, clase, k, v)
        antes = mem.q("SELECT activa FROM lecciones WHERE clave=?", clave)
        media = sum(r) / len(r)
        malas = sum(x < 0 for x in r)
        if len(r) >= 6 and media < 0 and malas / len(r) >= 0.65:
            texto = "%s en %s: evitar comprar %s. Lo viví %d veces y perdí %d." % (
                nombres.get(est, est), CLASE.get(clase, clase), DICE[k][v], len(r), malas)
            mem.x("""INSERT INTO lecciones VALUES(?,?,?,?,?,?,?,1,?,?) ON CONFLICT(clave) DO UPDATE SET texto=excluded.texto,
                  casos=excluded.casos,acierto=excluded.acierto,media=excluded.media,activa=1,cambiada=excluded.cambiada""",
                  clave, "evitar", texto, len(r), 1 - malas / len(r), media, "vivido", ahora, ahora)
            if not antes or not antes[0]["activa"]:
                nuevas.append(texto)
        elif antes and antes[0]["activa"]:
            mem.x("UPDATE lecciones SET activa=0, cambiada=? WHERE clave=?", ahora, clave)
            nuevas.append("Cambié de opinión sobre %s en %s: ya no la evito %s." % (nombres.get(est, est), CLASE.get(clase, clase), DICE[k][v]))
    for clave, r in fant.items():
        if clave.startswith("h|") and len(r) >= 8 and sum(r) / len(r) > 0.003 and sum(x > 0 for x in r) / len(r) > 0.6:
            if mem.q("SELECT 1 FROM lecciones WHERE clave=? AND activa=1", clave):
                mem.x("UPDATE lecciones SET activa=0, cambiada=? WHERE clave=?", ahora, clave)
                nuevas.append("Me equivoqué al evitar una situación: de %d que no compré, la mayoría ganó. Quito esa lección." % len(r))
    for t in nuevas:
        mem.anota("leccion", t)
    return nuevas
