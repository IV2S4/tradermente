"""Pruebas del motor. Uso: python pruebas.py  (no toca tu memoria real ni usa internet)"""
import json
import math
import os
import random
import sys
import tempfile
import time

os.environ["TRADERMENTE_DATOS"] = tempfile.mkdtemp()
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
from mente import aprendizaje, cerebro, datos, guardia, reglas, simulador
from mente.base import leer_config
from mente.ecosistema import Ecosistema
from mente.memoria import Memoria

OK = 0


def ver(nombre, cond):
    global OK
    if not cond:
        print("FALLA:", nombre)
        sys.exit(1)
    OK += 1
    print("bien:", nombre)


def velas(n, semilla=1, deriva=0.0005, vol=0.02, paso=86400, fin=None):
    r = random.Random(semilla)
    fin = fin or int(time.time() // paso * paso) - paso
    p, v = 100.0, []
    for i in range(n):
        o = p * math.exp(r.gauss(0, vol / 4))
        c = o * math.exp(r.gauss(deriva, vol))
        v.append((fin - (n - 1 - i) * paso, o, max(o, c) * (1 + abs(r.gauss(0, vol / 2))), min(o, c) * (1 - abs(r.gauss(0, vol / 2))), c, 1000 + r.random() * 500))
        p = c
    return v


# 1. Indicadores con cuentas a mano
s = reglas.Serie([(i, x, x, x, x, 1) for i, x in enumerate([1, 2, 3, 4, 5, 4, 3])])
ver("media simple", s.ind("sma", 3)[2:] == [2, 3, 4, 13 / 3, 4])
ver("media exponencial", s.ind("ema", 3)[2:5] == [2, 3, 4])
ver("maximo no mira la vela actual", s.ind("max", 3)[3] == 3 and s.ind("max", 3)[2] is None)
ver("RSI en subida pura es 100", s.ind("rsi", 3)[4] == 100)

# 2. El simulador no ve el futuro
v = velas(1500)
for e in reglas.BASE:
    a = simulador.recorrer(reglas.Serie(v), e, 0.001)
    b = simulador.recorrer(reglas.Serie(v[:900]), e, 0.001)
    corte = v[880][0]
    fa = [(o["t"], round(o["ret"], 12)) for o in a if o["t_sal"] < corte]
    fb = [(o["t"], round(o["ret"], 12)) for o in b if o["t_sal"] < corte]
    ver("sin trampa con el futuro: " + e["nombre"], fa == fb)

# 3. Un caso contado a mano: stop, hueco y comisiones
base = [(i * 86400, 100, 101, 99, 100, 1) for i in range(80)]
e = reglas.validar({"id": "x", "nombre": "x", "ritmo": "swing", "stop_atr": 2, "max_velas": 50,
                    "entrada": [reglas.cond("precio", ">", "max:20"), reglas.cond("precio", ">", "precio_antes:1")], "salida": []})
v2 = base + [(80 * 86400, 100, 106, 100, 105, 1), (81 * 86400, 106, 107, 105.5, 106, 1), (82 * 86400, 90, 91, 89, 90, 1)] + \
    [(i * 86400, 90, 91, 89, 90, 1) for i in range(83, 90)]
o = simulador.recorrer(reglas.Serie(v2), e, 0.01)[0]
ver("compra en la apertura siguiente", o["ent"] == 106)
ver("un hueco por debajo del stop se cobra al precio malo", o["sal"] == 90 and o["motivo"] == "stop")
ver("cobra comisión al entrar y al salir", abs(o["ret"] - (90 * 0.99 / (106 * 1.01) - 1)) < 1e-12)

# 4. En un mercado de puro azar no debe aprobar (casi) nada
apro = tot = 0
for sem in range(12):
    ops = []
    for k in range(6):
        ops += simulador.recorrer(reglas.Serie(velas(1500, sem * 10 + k + 100, 0.0)), reglas.BASE[sem % 5], 0.0005)
    tot += 1
    apro += simulador.calificar(ops)["nota"] == "aprobada"
ver("en puro azar casi nada aprueba (%d de %d)" % (apro, tot), apro <= 2)

# 5. Lo que viene de un video se valida
r = cerebro.convertir({"nombre": "n", "ritmo": "swing", "entrada": [{"izq": "rsi:14", "op": "<", "der": "30"}], "salida": []}, "abc", 1)
ver("regla de video convertida", r["entrada"][0]["der"] == {"ind": "numero", "v": 30.0} and r["max_velas"] == 20)
for mala in ({"izq": "__import__", "op": ">", "der": "1"}, {"izq": "sma:9999", "op": ">", "der": "1"}, {"izq": "precio", "op": "exec", "der": "1"}):
    try:
        cerebro.convertir({"nombre": "n", "ritmo": "swing", "entrada": [mala]}, "abc", 1)
        ver("rechaza regla rara", False)
    except (ValueError, KeyError):
        ver("rechaza regla rara " + mala["izq"][:10], True)
for mala in (["precio", "<", "precio"], ["rsi:2", "<", -90], ["precio", ">", "rsi:14"], ["precio", ">", 50]):
    try:
        reglas.validar({"id": "x", "nombre": "x", "ritmo": "swing", "entrada": [reglas.cond(*mala)]})
        ver("rechaza regla imposible", False)
    except ValueError:
        ver("rechaza regla imposible %s" % mala, True)
w = reglas.Serie([(i, 5, 10, 0, x, 1) for i, x in enumerate([0, 10, 5])])
ver("Williams %R", w.ind("williams", 2) == [None, 0, -50] and w.ind("precio_antes", 1) == [None, 0, 10])
ver("reconoce enlaces de YouTube", cerebro.id_video("https://youtu.be/dQw4w9WgXcQ?t=3") == cerebro.id_video("https://www.youtube.com/watch?v=dQw4w9WgXcQ&x=1") == "dQw4w9WgXcQ"
    and cerebro.id_video("https://ejemplo.com") is None)

# 6. Velas sin terminar se descartan
ahora = 1798668342
crudo = {"chart": {"result": [{"meta": {"instrumentType": "CRYPTOCURRENCY", "regularMarketPrice": 3, "regularMarketTime": ahora},
         "timestamp": [1798502400, 1798588800], "indicators": {"quote": [{k: [1, 2] for k in ("open", "high", "low", "close", "volume")}]}}]}}
ver("no usa la vela de hoy sin cerrar", len(datos.limpiar(crudo, "1d", ahora)["velas"]) == 1)

# 7. El guardia
cfg = leer_config()
g = lambda **k: guardia.tamano(cfg, **{**dict(nota="aprobada", factor=1, valor_ritmo=250, efectivo=250, precio=100, stop=95, costo=0.0005, abiertas=[], clase="etf"), **k})
ver("arriesga como mucho 1%", abs(g()[0] * (0.05 + 0.001) - 2.5) < 0.01)
ver("nunca más de 25% en una sola cosa", g(stop=99.9)[0] == 62.5)
ver("no compra sin efectivo", g(efectivo=3)[0] == 0)
ver("factor 0 no compra", g(factor=0)[0] == 0)

# 8. El ecosistema entero con un mercado inventado
PRECIOS, RELOJ = {}, [time.time()]


def falso(activo, intervalo="1d", rango="10y", fresco=False):
    return PRECIOS[(activo, "1h" if intervalo == "1h" else "1d")]


datos.traer = falso
datos.precio_confiable = lambda *a, **k: (True, "ok")
cfg["activos"] = {"cripto": ["BTC-USD", "ETH-USD"], "accion": ["AAPL"], "etf": ["SPY"]}
cfg["activos_rapidos"] = ["BTC-USD", "SPY"]


def poner(a, k, v, precio=None):
    PRECIOS[(a, k)] = {"velas": v, "precio": precio or v[-1][4], "hora_precio": time.time(), "abierto": True, "nombre": a}


for i, a in enumerate(["BTC-USD", "ETH-USD", "AAPL", "SPY"]):
    poner(a, "1d", velas(1200, i + 1))
    poner(a, "1h", velas(1500, i + 50, 0.0001, 0.005, 3600), PRECIOS[(a, "1d")]["precio"])
eco = Ecosistema(Memoria(":memory:"), cfg)
enviados = []
eco.avisar = lambda t: enviados.append(t)
eco.estudiar(con_videos=False, evolucion=True)
ver("estudia y pone notas", len(eco.mem.notas()) > 10)
cer, n = eco.cercania()
ver("mide que tan cerca esta de comprar", n > 20 and all(0 <= x["falta"] <= 3 and (x["lista"] or x["que"]) for x in cer))
ver("las reglas leidas pasan por el mismo examen", any(k[0] == "leida_media_200" for k in eco.mem.notas()))
ver("la vara sube con los intentos", simulador.exigencia(10) < simulador.exigencia(100) and simulador.exigencia(1) == 2)
# Forzamos una regla aprobada que compra ya
e = reglas.validar({"id": "fija", "nombre": "Fija", "ritmo": "swing", "stop_atr": 2, "max_velas": 100, "entrada": [reglas.cond("rsi:14", ">", 0.001)], "salida": []})
eco.mem.guarda_estrategia(e, "base")
n = simulador.calificar([])
n["total"].update(n=50, acierto=0.6, t_ventaja=9)
eco.mem.x("DELETE FROM notas")
eco.mem.x("INSERT INTO notas VALUES('fija','etf','aprobada',?,0)", json.dumps(n))
ctx = simulador.contexto(eco.serie("SPY", "swing")[0], 1199, eco.termometros()["etf"])
cfg["reglas_apagadas"] = {"fija": "prueba"}
eco.buscar()
ver("una regla apagada no compra, pero sigue ahí para vender", not eco.abiertas() and any(x["id"] == "fija" for x in eco.mem.estrategias())
    and eco.apagada({"id": "fija_v2", "padre": "fija"}))
cfg["reglas_apagadas"] = {}
eco.vuelta()
ab = eco.abiertas()
ver("compra cuando hay senal", len(ab) == 1 and ab[0]["activo"] == "SPY" and any("COMPRÉ" in t for t in enviados))
tot = sum(eco.valores().values())
ver("la cuenta cuadra tras comprar (solo falta la comisión)", 499.5 < tot < 500)
eco.vuelta()
ver("cada revision deja latido", eco.mem.dame("latido")["revisiones"] == 2)
ver("no compra dos veces lo mismo", len(eco.abiertas()) == 1)


def dia_malo():
    """Llega un dia nuevo y el precio cae por debajo del stop."""
    o = eco.abiertas()[0]
    p = o["stop"] * 0.99
    v = PRECIOS[("SPY", "1d")]["velas"]
    v = v + [(v[-1][0] + 1, v[-1][4], v[-1][4], p, p, 1000)]
    poner("SPY", "1d", v, p)
    poner("SPY", "1h", PRECIOS[("SPY", "1h")]["velas"], p)


dia_malo()
antes = eco.mem.dame("efectivo_swing")
o = eco.abiertas()[0]
eco.vigilar()
c = eco.mem.q("SELECT * FROM operaciones WHERE id=?", o["id"])[0]
ver("vende en el stop", c["t_sal"] and c["motivo"] == "stop" and c["ret"] < 0)
ver("el efectivo cuadra al centavo", abs(eco.mem.dame("efectivo_swing") - 250 - c["dinero"]) < 1e-9)
ver("hace la autopsia", len(c["autopsia"]) > 10)
f = aprendizaje.opinion(eco.mem, e, "etf", "SPY", ctx)
ver("tras 1 error entra con la mitad", f[0] == 0.5)
for k in range(2):
    eco.mem.x("""INSERT INTO operaciones(ritmo,activo,clase,estrategia,fantasma,t_sal,ret,ctx) VALUES('swing','SPY','etf','fija',0,?,-0.02,'{}')""", time.time() + k)
ver("tras 3 errores seguidos descansa", aprendizaje.opinion(eco.mem, e, "etf", "SPY", ctx)[0] == 0)
ver("a los 31 días vuelve con cuidado", aprendizaje.opinion(eco.mem, e, "etf", "SPY", ctx, time.time() + 31 * 86400)[0] == 0.25)
for k in range(6):
    eco.mem.x("""INSERT INTO operaciones(ritmo,activo,clase,estrategia,fantasma,t_sal,ret,ctx) VALUES('swing','AAPL','accion','fija',0,?,-0.03,?)""", time.time(), json.dumps({"tendencia": "en contra"}))
aprendizaje.aprender_de_vivo(eco.mem, eco.mem.estrategias())
f = aprendizaje.opinion(eco.mem, e, "accion", "MSFT", {"tendencia": "en contra"})
ver("aprende a evitar lo que siempre pierde, tambien en otro activo", f[0] == 0 and "evitar" in f[1][0])
ver("pero no prohíbe la situación contraria", aprendizaje.opinion(eco.mem, e, "accion", "MSFT", {"tendencia": "a favor"})[0] == 1)

# Freno de emergencia
eco.mem.pon("pico", 1000)
ver("el freno se activa y no deja comprar", guardia.revisar_frenos(eco.mem, cfg, 500)[0] is False and eco.mem.dame("freno"))
eco.mem.pon("freno", None)
eco.mem.pon("pico", 500)
eco.mem.pon("dia", {"fecha": guardia.dia_local(), "valor": 500})
ver("limite de perdida diaria", guardia.revisar_frenos(eco.mem, cfg, 480)[0] is False)
eco.reporte()
ver("arma el reporte", "TraderMente" in enviados[-1])

# 9. Guardar una llave no toca las demas
from mente import base
base.RAIZ = tempfile.mkdtemp()
with open(os.path.join(base.RAIZ, ".env"), "w") as f:
    f.write("# nota\nGEMINI_API_KEY=\nTELEGRAM_TOKEN=abc:1\n")
base.guardar_llave("GEMINI_API_KEY", "  llave-de-mentira.123 \n")
ver("guarda la llave limpia y respeta las otras", base.llaves()["GEMINI_API_KEY"] == "llave-de-mentira.123" and base.llaves()["TELEGRAM_TOKEN"] == "abc:1")
try:
    base.guardar_llave("GEMINI_API_KEY", "a")
    ver("rechaza una llave incompleta", False)
except ValueError:
    ver("rechaza una llave incompleta", True)
print("\n%d pruebas pasaron." % OK)
