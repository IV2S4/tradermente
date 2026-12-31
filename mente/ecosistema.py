"""El director: junta a todo el equipo y decide que se hace en cada vuelta."""
import copy
import json
import os
import threading
import time

from . import aprendizaje, cerebro, datos, guardia, reglas, simulador
from .base import RAIZ, clase_de, leer_config, llaves, pedir

from .memoria import Memoria

FRESCA = {("cripto", "1d"): 36 * 3600, ("cripto", "1h"): 3 * 3600}


def dinero(x):
    return ("-$%.2f" if x < 0 else "$%.2f") % abs(x)


class Ecosistema:
    def __init__(self, mem=None, cfg=None):
        self.cfg = cfg or leer_config()
        self.mem = mem or Memoria()
        self.turno = threading.Lock()  # solo un trabajo grande a la vez
        self.haciendo = ""
        self.series = {}
        for e in reglas.BASE:
            self.mem.guarda_estrategia(e, "base")
        for e in self.mem.estrategias():  # lo que no tenga sentido no se usa mas
            try:
                reglas.validar(e)
            except ValueError as x:
                self.mem.x("UPDATE estrategias SET activa=0 WHERE id=?", e["id"])
                self.mem.x("DELETE FROM notas WHERE estrategia=?", e["id"])
                self.mem.anota("video", "Descarté la regla \"%s\": %s." % (e["nombre"], x))
                if e["origen"] == "video":  # que lo vea otra vez, ahora con el examen mas estricto
                    self.mem.x("UPDATE videos SET estado='pendiente' WHERE id=?", e["padre"])
        self.lecturas = {}
        with open(os.path.join(RAIZ, "mente", "lecturas.json"), encoding="utf-8") as f:
            for x in json.load(f):
                e = dict(x, entrada=[reglas.cond(*c) for c in x["entrada"]], salida=[reglas.cond(*c) for c in x["salida"]])
                self.mem.guarda_estrategia(reglas.validar(e), "lectura")
                self.lecturas[x["id"]] = {"fuente": x["fuente"], "url": x["url"]}
        if self.mem.dame("inicio") is None:
            total = float(self.cfg["dinero_simulado"])
            for r, d in self.cfg["ritmos"].items():
                self.mem.pon("efectivo_" + r, total * d["parte"])
            self.mem.pon("capital", total)
            self.mem.pon("inicio", time.time())
            self.mem.anota("inicio", "Nací con %s simulados. Todavía no he comprado nada." % dinero(total))

    # -------------------------------------------------------------- utilidades
    def universo(self, ritmo=None):
        if ritmo == "rapido":
            return list(self.cfg["activos_rapidos"])
        return [a for l in self.cfg["activos"].values() for a in l]

    def apagada(self, e):
        """Reglas que ya no compran (ni sus versiones). Siguen sabiendo vender lo que compraron."""
        ap = self.cfg.get("reglas_apagadas") or {}
        return ap.get(e["id"]) or ap.get(e.get("padre"))

    def costo(self, clase):
        return self.cfg["costo_por_lado"][clase]

    def bajar(self, activo, ritmo, fresco=False):
        r = self.cfg["ritmos"][ritmo]
        return datos.traer(activo, r["vela"], r["historia"], fresco)

    def serie(self, activo, ritmo):
        d = self.bajar(activo, ritmo)
        k = (activo, ritmo)
        v = [tuple(x) for x in d["velas"]]
        s = self.series.get(k)
        if s is None or s.t[-1] != v[-1][0] or len(s) != len(v):
            s = self.series[k] = reglas.Serie(v)
        return s, d

    def termometros(self):
        r = {}
        for clase, ref in (("cripto", "BTC-USD"), ("accion", "SPY"), ("etf", "SPY")):
            try:
                r[clase] = simulador.termometro(self.serie(ref, "swing")[0])
            except Exception:
                r[clase] = None
        return r

    def avisar(self, texto):
        k = llaves()
        if not (k.get("TELEGRAM_TOKEN") and k.get("TELEGRAM_CHAT_ID")):
            return False
        try:
            pedir("https://api.telegram.org/bot%s/sendMessage" % k["TELEGRAM_TOKEN"],
                  {"chat_id": k["TELEGRAM_CHAT_ID"], "text": texto[:4000]}, intentos=2)
            return True
        except Exception as e:
            self.mem.anota("aviso", "No pude mandar el Telegram: " + str(e).replace(k["TELEGRAM_TOKEN"], "***")[:150])
            return False

    def abiertas(self, ritmo=None, fantasma=0):
        r = self.mem.q("SELECT * FROM operaciones WHERE t_sal IS NULL AND fantasma=?", fantasma)
        return [o for o in r if ritmo in (None, o["ritmo"])]

    def precio(self, activo, ritmo="swing"):
        return self.bajar(activo, ritmo)["precio"]

    def valores(self):
        """Cuanto vale todo ahora mismo, descontando lo que costaria vender."""
        r = {k: self.mem.dame("efectivo_" + k, 0.0) for k in self.cfg["ritmos"]}
        for o in self.abiertas():
            try:
                p = self.precio(o["activo"], o["ritmo"])
            except Exception:
                p = o["ent"]
            r[o["ritmo"]] += o["cant"] * p * (1 - self.costo(o["clase"]))
        return r

    # ----------------------------------------------------------------- estudiar
    def examinar(self, e, term=None):
        """Prueba una estrategia en todos sus activos y guarda sus notas y lecciones."""
        term = term or self.termometros()
        ops = []
        for a in self.universo(e["ritmo"]):
            c = clase_de(a, self.cfg)
            try:
                s, _ = self.serie(a, e["ritmo"])
            except Exception:
                continue
            ops += simulador.recorrer(s, e, self.costo(c), a, c, term.get(c))
        notas = {}
        vara = 0
        if e.get("origen", "base") != "base":
            n = self.mem.q("SELECT COUNT(*) n FROM estrategias WHERE origen<>'base'")[0]["n"] + 1
            vara = simulador.exigencia(n * len(self.cfg["activos"]))
        for c in self.cfg["activos"]:
            g = [o for o in ops if o["clase"] == c]
            if g:
                notas[c] = simulador.calificar(g, exigente=vara)
        return ops, notas

    def guardar_notas(self, e, ops, notas):
        for c, n in notas.items():
            self.mem.x("""INSERT INTO notas VALUES(?,?,?,?,?) ON CONFLICT(estrategia,clase) DO UPDATE SET
                       nota=excluded.nota,json=excluded.json,t=excluded.t""", e["id"], c, n["nota"], json.dumps(n), time.time())
        aprendizaje.lecciones_del_pasado(self.mem, e, ops)

    def estudiar(self, con_videos=True, evolucion=False):
        with self.turno:
            try:
                self.haciendo = "bajando la historia del mercado"
                fallos = []
                for r in self.cfg["ritmos"]:
                    for a in self.universo(r):
                        try:
                            self.serie(a, r)
                        except Exception:
                            fallos.append(a)
                term, total = self.termometros(), 0
                for e in self.mem.estrategias():
                    self.haciendo = "examinando " + e["nombre"]
                    ops, notas = self.examinar(e, term)
                    self.guardar_notas(e, ops, notas)
                    total += len(ops)
                if con_videos:
                    self.escuela(term)
                if evolucion:
                    self.evolucionar(term)
                self.haciendo = "sacando lecciones"
                self.radar()
                for o in self.mem.q("SELECT * FROM operaciones WHERE t_sal IS NOT NULL AND revisada=0"):
                    try:
                        aprendizaje.revisar_despues(self.mem, o, self.serie(o["activo"], o["ritmo"])[0].v)
                    except Exception:
                        pass
                aprendizaje.aprender_de_vivo(self.mem, self.mem.estrategias())
                n = self.mem.notas()
                self.mem.pon("reglas_estudiadas", sorted(e["id"] for e in self.mem.estrategias()))
                self.mem.pon("ultimo_estudio", {"t": time.time(), "operaciones": total, "fallos": sorted(set(fallos))})
                self.mem.anota("estudio", "Repasé %d operaciones del pasado. %d combinaciones aprobadas, %d a prueba, %d reprobadas.%s" % (
                    total, sum(x["nota"] == "aprobada" for x in n.values()), sum(x["nota"] == "a prueba" for x in n.values()),
                    sum(x["nota"] == "reprobada" for x in n.values()),
                    (" Sin datos de: " + ", ".join(sorted(set(fallos)))) if fallos else ""))
            finally:
                self.haciendo = ""

    def agregar_video(self, url):
        vid = cerebro.id_video(url)
        if not vid:
            raise ValueError("Ese enlace no parece de un video de YouTube.")
        if self.mem.q("SELECT 1 FROM videos WHERE id=? AND estado='visto'", vid):
            raise ValueError("Ese video ya lo estudie.")
        t, c = cerebro.ficha_video(vid)
        self.mem.x("INSERT OR REPLACE INTO videos VALUES(?,?,?,?,?,?,?)", vid, "https://www.youtube.com/watch?v=" + vid,
                   t or "Video " + vid, c, "pendiente", "{}", time.time())
        return t or vid

    def escuela(self, term=None, tanda=3):
        """Ve videos pendientes y pone a prueba sus ideas."""
        if not llaves().get("GEMINI_API_KEY"):
            return 0
        self.haciendo = "buscando videos"
        nuevos, avisos = cerebro.buscar_videos(self.cfg)
        for a in avisos:
            self.mem.anota("aviso", "Videos: " + a)
        cupo = self.cfg["videos_por_dia"]
        ya = len(self.mem.q("SELECT 1 FROM videos WHERE estado IN ('visto','fallo') AND t>?", time.time() - 20 * 3600))
        for v in nuevos[:cupo * 3]:
            if not self.mem.q("SELECT 1 FROM videos WHERE id=?", v):
                try:
                    self.agregar_video("https://youtu.be/" + v)
                except Exception:
                    pass
        vistos = 0
        for v in self.mem.q("SELECT * FROM videos WHERE estado='pendiente' ORDER BY t LIMIT ?", max(0, min(tanda, cupo - ya))):
            self.haciendo = "viendo: " + v["titulo"]
            try:
                r = cerebro.ver_video(self.cfg, v["id"])
            except Exception as e:
                if any(x in str(e) for x in ("HTTP 429", "HTTP 503", "HTTP 500")):
                    self.mem.anota("aviso", "Gemini está ocupado o llegué al límite gratis: dejo \"%s\" para más tarde." % v["titulo"])
                    break
                self.mem.x("UPDATE videos SET estado='fallo', json=?, t=? WHERE id=?", json.dumps({"error": str(e)[:300]}), time.time(), v["id"])
                self.mem.anota("aviso", "No pude ver \"%s\": %s" % (v["titulo"], str(e)[:140]))
                continue
            for e in r["reglas"]:
                e["origen"] = "video"
                ops, notas = self.examinar(e, term)
                self.mem.guarda_estrategia(e, "video", v["id"])
                self.guardar_notas(e, ops, notas)
                e["resultado"] = {c: n["nota"] for c, n in notas.items()}
            self.mem.x("UPDATE videos SET estado='visto', json=?, t=? WHERE id=?", json.dumps(r), time.time(), v["id"])
            pasaron = sum(any(x in ("aprobada", "a prueba") for x in e["resultado"].values()) for e in r["reglas"])
            n = len(r["reglas"])
            poco = all(x == "pocos datos" for e in r["reglas"] for x in e["resultado"].values())
            if n:
                que = "saqué %d %s y %s" % (n, "regla" if n == 1 else "reglas", "faltan casos para juzgarla" if n == 1 and poco
                                            else "ninguna pasó el examen" if not pasaron
                                            else "1 pasó a prueba" if pasaron == 1 else "%d pasaron a prueba" % pasaron)
            else:
                que = "no daba reglas que se puedan medir"
            self.mem.anota("video", "Vi \"%s\": %s." % (v["titulo"], que))
            vistos += 1
            time.sleep(8)
        return vistos

    def evolucionar(self, term=None):
        """Prueba versiones distintas. Elige con el ESTUDIO y solo después mira el EXAMEN, una vez."""
        term = term or self.termometros()
        todas = self.mem.estrategias()
        con_hija = {e["padre"] for e in todas if e["origen"] == "evolucion"}
        for e in todas:
            if self.apagada(e) or e["origen"] == "evolucion" or e["id"] in con_hija or e["id"] in (self.mem.dame("intentadas") or []):
                continue
            self.haciendo = "mejorando " + e["nombre"]
            variantes = []
            for nombre, cambio in (("stop más amplio", {"stop_atr": min(8, e["stop_atr"] * 1.6)}),
                                   ("stop más corto", {"stop_atr": max(0.5, e["stop_atr"] * 0.6)}),
                                   ("stop que sigue", {"stop_sigue": not e["stop_sigue"]}),
                                   ("solo con tendencia", {"entrada": e["entrada"] + [reglas.cond("sma:50", ">", "sma:200")]})):
                n = copy.deepcopy(e)
                n.update(cambio)
                n.update(id=e["id"][:56] + "_v2", nombre=e["nombre"][:50] + " v2 (" + nombre + ")")
                try:
                    n = dict(reglas.validar(n), origen="evolucion")
                except ValueError:
                    continue
                ops, notas = self.examinar(n, term)
                variantes.append((simulador.resumen([o for o in ops if not o["examen"]])["t"], n, ops, notas))
            ops0, _ = self.examinar(e, term)
            base_est = simulador.resumen([o for o in ops0 if not o["examen"]])
            base_exa = simulador.resumen([o for o in ops0 if o["examen"]])
            self.mem.pon("intentadas", (self.mem.dame("intentadas") or []) + [e["id"]])
            if not variantes:
                continue
            t, n, ops, notas = max(variantes, key=lambda x: x[0])
            exa = simulador.resumen([o for o in ops if o["examen"]])
            if t > base_est["t"] + 0.3 and exa["n"] >= 8 and exa["pf"] > max(1.0, base_exa["pf"]):
                self.mem.guarda_estrategia(n, "evolucion", e["id"])
                self.guardar_notas(n, ops, notas)
                self.mem.anota("evolucion", "Inventé una versión mejor: %s." % n["nombre"])

    def radar(self):
        """Ordena el mercado por fuerza. Es una lista para mirar, no una orden de compra."""
        filas = []
        for a in self.universo():
            try:
                s, d = self.serie(a, "swing")
            except Exception:
                continue
            i, c = len(s) - 1, s.c
            m50, m200 = s.ind("sma", 50)[i], s.ind("sma", 200)[i]
            if i < 200 or not m200:
                continue
            filas.append({"activo": a, "nombre": d["nombre"], "clase": clase_de(a, self.cfg), "precio": d["precio"] or c[i],
                          "mes": c[i] / c[i - 21] - 1, "semestre": c[i] / c[i - 126] - 1,
                          "del_maximo": c[i] / max(s.h[-252:]) - 1, "sobre200": c[i] > m200, "ordenada": m50 > m200,
                          "atr": (s.ind("atr", 14)[i] or 0) / c[i]})
        for k in ("mes", "semestre", "del_maximo"):
            orden = sorted(f[k] for f in filas)
            for f in filas:
                f["r_" + k] = orden.index(f[k]) / max(1, len(orden) - 1)
        for f in filas:
            f["fuerza"] = round(25 * f["sobre200"] + 15 * f["ordenada"] + 30 * f.pop("r_semestre") + 15 * f.pop("r_mes") + 15 * f.pop("r_del_maximo"))
        filas.sort(key=lambda f: -f["fuerza"])
        self.mem.pon("radar", {"t": time.time(), "filas": filas})
        return filas

    # ------------------------------------------------------------------ operar
    def cerrar(self, o, precio, motivo, t=None):
        costo = self.costo(o["clase"])
        ret = precio * (1 - costo) / (o["ent"] * (1 + costo)) - 1
        ganado = o["cant"] * (precio * (1 - costo) - o["ent"] * (1 + costo))
        est = next((e for e in self.mem.estrategias() if e["id"] == o["estrategia"]), None)
        o = dict(o, sal=precio, ret=ret, motivo=motivo, t_sal=t or time.time())
        aut = aprendizaje.autopsia(o, est)
        clave = "efectivo_" + o["ritmo"]
        nuevo = self.mem.dame(clave, 0.0) + o["cant"] * precio * (1 - costo)
        with self.mem.junto() as db:
            db.execute("UPDATE operaciones SET t_sal=?,sal=?,ret=?,dinero=?,motivo=?,autopsia=?,alto=?,bajo=? WHERE id=?",
                       (o["t_sal"], precio, ret, ganado, motivo, aut, o["alto"], o["bajo"], o["id"]))
            if not o["fantasma"]:
                db.execute("UPDATE estado SET v=? WHERE k=?", (json.dumps(nuevo), clave))
        if o["fantasma"]:
            return
        self.mem.anota("venta", "Vendí %s: %s (%.2f%%). %s" % (o["activo"], dinero(ganado), ret * 100, aut))
        self.avisar("%s VENDÍ %s (simulado)\nResultado: %s (%.2f%%)\nMotivo: %s\nQué aprendí: %s" % (
            "🟢" if ganado >= 0 else "🔴", o["activo"], dinero(ganado), ret * 100, motivo, aut))

    def vigilar(self):
        """Revisa lo que ya compro: stops y señales de salida."""
        ests = {e["id"]: e for e in self.mem.estrategias()}
        for o in self.abiertas() + self.abiertas(fantasma=1):
            e = ests.get(o["estrategia"])
            try:
                s, d = self.serie(o["activo"], o["ritmo"])
                h = datos.traer(o["activo"], "1h", "5d") if o["ritmo"] == "swing" else d
            except Exception as err:
                self.mem.anota("aviso", "Sin datos de %s para vigilarlo: %s" % (o["activo"], str(err)[:80]))
                continue
            salida = None
            alto, bajo = o["alto"], o["bajo"]
            for t, ab, al, ba, ci, _ in h["velas"]:  # lo que paso mientras no miraba
                if t < max(o["t_ent"], o["t_stop"]):
                    continue
                if ba <= o["stop"]:
                    salida = (min(ab, o["stop"]), "stop", t + 3600)
                    break
                alto, bajo = max(alto, al), min(bajo, ba)
            p, fiable = h["precio"], datos.precio_confiable(o["activo"], h)[0]
            if not salida and h["abierto"] and fiable:
                alto, bajo = max(alto, p), min(bajo, p)
                if p <= o["stop"]:
                    salida = (p, "stop", None)
                else:
                    nuevas = [i for i in range(max(0, len(s) - 400), len(s)) if s.t[i] > o["t_senal"]]
                    if e and any(reglas.quiere_salir(s, e, i) for i in nuevas):
                        salida = (p, "regla", None)
                    elif e and e["max_velas"] and len(nuevas) >= e["max_velas"]:
                        salida = (p, "tiempo", None)
            o["alto"], o["bajo"] = alto, bajo
            if salida:
                self.cerrar(o, *salida)
                continue
            stop, t_stop = o["stop"], o["t_stop"]
            if e and e["stop_sigue"] and s.t[-1] > o["t_senal"]:
                n = s.c[-1] - e["stop_atr"] * (s.ind("atr", 14)[-1] or 0)
                if stop < n < p:
                    stop, t_stop = n, time.time()
            self.mem.x("UPDATE operaciones SET alto=?,bajo=?,stop=?,t_stop=? WHERE id=?", alto, bajo, stop, t_stop, o["id"])

    def noticias(self, activo, nombre):
        g = self.mem.q("SELECT * FROM noticias WHERE activo=? AND t>?", activo, time.time() - 6 * 3600)
        if g:
            return json.loads(g[0]["json"])
        if not llaves().get("GEMINI_API_KEY"):
            return None
        try:
            r = cerebro.leer_noticias(self.cfg, activo, nombre)
        except Exception as e:
            self.mem.anota("aviso", "No pude leer noticias de %s: %s" % (activo, str(e)[:100]))
            return None
        self.mem.x("INSERT OR REPLACE INTO noticias VALUES(?,?,?)", activo, json.dumps(r), time.time())
        return r

    def buscar(self):
        """Busca señales nuevas y compra si todos estan de acuerdo."""
        notas, term = self.mem.notas(), self.termometros()
        ahora, cand = time.time(), []
        for e in self.mem.estrategias():
            if self.apagada(e):
                continue
            ritmo, vela = e["ritmo"], self.cfg["ritmos"][e["ritmo"]]["vela"]
            for a in self.universo(ritmo):
                c = clase_de(a, self.cfg)
                n = notas.get((e["id"], c))
                if not n or n["nota"] not in ("aprobada", "a prueba"):
                    continue
                try:
                    s, d = self.serie(a, ritmo)
                except Exception:
                    continue
                i = len(s) - 1
                marca = "visto_%s_%s" % (e["id"], a)
                if self.mem.dame(marca, 0) >= s.t[i] or not d["abierto"]:
                    continue
                if ahora - s.t[i] > FRESCA.get((c, vela), 5 * 86400) or not reglas.quiere_entrar(s, e, i):
                    self.mem.pon(marca, s.t[i])
                    continue
                cand.append((n["nota"] == "aprobada", n["total"]["t_ventaja"], e, a, c, n, s, i, marca))
        self.senales = len(cand)
        cand.sort(key=lambda x: (x[0], x[1]), reverse=True)
        puede, freno = guardia.revisar_frenos(self.mem, self.cfg, sum(self.valores().values()))
        for _, _, e, a, c, n, s, i, marca in cand:
            ritmo = e["ritmo"]
            try:
                d = self.bajar(a, ritmo, fresco=True)
            except Exception:
                continue
            fiable, por_que = datos.precio_confiable(a, d)
            if not fiable:
                self.mem.anota("aviso", "Senal en %s, pero espero: %s." % (a, por_que))
                continue
            self.mem.pon(marca, s.t[i])
            p = d["precio"]
            atr = s.ind("atr", 14)[i]
            if not atr:
                continue
            stop = p - e["stop_atr"] * atr
            ctx = simulador.contexto(s, i, term.get(c))
            ya = [o for o in self.abiertas(ritmo) if o["activo"] == a]
            factor, razones, claves = aprendizaje.opinion(self.mem, e, c, a, ctx)
            porque = ["Senal: " + " y ".join(reglas.explicar(x) for x in e["entrada"]) + ".",
                      "Nota de la regla en %s: %s (%d casos, acierto %d%%)." % (
                          aprendizaje.CLASE[c], n["nota"], n["total"]["n"], round(n["total"]["acierto"] * 100))] + razones
            if factor == 0:
                self.mem.anota("evitada", "No compré %s con %s. %s" % (a, e["nombre"], " ".join(razones)))
                if claves and not self.mem.q("SELECT 1 FROM operaciones WHERE fantasma=1 AND t_sal IS NULL AND activo=? AND estrategia=?", a, e["id"]):
                    self._abrir(e, a, c, p, 0.0, stop, s.t[i], ctx, porque, fantasma=1, claves=claves)
                continue
            if ya:
                continue
            if not puede:
                self.mem.anota("evitada", "No compré %s: %s." % (a, freno))
                continue
            nn = self.noticias(a, d["nombre"])
            if nn and nn["riesgo"] >= 7:
                self.mem.anota("evitada", "No compré %s por las noticias: %s" % (a, nn["razon"]))
                continue
            if nn and nn["titulares"]:
                porque.append("Noticias (riesgo %d de 10): %s" % (nn["riesgo"], nn["razon"]))
            ab = [dict(o, precio=self.precio(o["activo"], ritmo)) for o in self.abiertas(ritmo)]
            usd, no = guardia.tamano(self.cfg, n["nota"], factor, self.valores()[ritmo], self.mem.dame("efectivo_" + ritmo, 0.0),
                                     p, stop, self.costo(c), ab, c)
            if not usd:
                self.mem.anota("evitada", "No compré %s: %s." % (a, no))
                continue
            self._abrir(e, a, c, p, usd / p, stop, s.t[i], ctx, porque)
            self.mem.anota("compra", "Compré %s de %s con %s. Stop en %.6g." % (dinero(usd), a, e["nombre"], stop))
            self.avisar("🔵 COMPRÉ %s (simulado)\nCantidad: %s a %.6g\nStop: %.6g\n%s" % (a, dinero(usd), p, stop, "\n".join(porque)))

    def _abrir(self, e, a, c, p, cant, stop, t_senal, ctx, porque, fantasma=0, claves=None):
        t = time.time()
        clave = "efectivo_" + e["ritmo"]
        nuevo = self.mem.dame(clave, 0.0) - cant * p * (1 + self.costo(c))
        with self.mem.junto() as db:
            db.execute("""INSERT INTO operaciones(ritmo,activo,clase,estrategia,fantasma,t_ent,t_senal,ent,cant,stop,stop_ini,
                       t_stop,alto,bajo,ctx,porque,leccion) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                       (e["ritmo"], a, c, e["id"], fantasma, t, t_senal, p, cant, stop, stop, t, p, p,
                        json.dumps(ctx), json.dumps(porque), json.dumps(claves or [])))
            if not fantasma:
                db.execute("UPDATE estado SET v=? WHERE k=?", (json.dumps(nuevo), clave))

    def cercania(self):
        """Que tan cerca esta cada regla de comprar. Es para mirar: aqui no se compra nada."""
        notas, term, filas, n = self.mem.notas(), self.termometros(), [], 0
        tengo = {(o["ritmo"], o["activo"]) for o in self.abiertas()}
        for e in self.mem.estrategias():
            if self.apagada(e):
                continue
            for a in self.universo(e["ritmo"]):
                c = clase_de(a, self.cfg)
                n += 1
                if notas.get((e["id"], c), {}).get("nota") not in ("aprobada", "a prueba") or (e["ritmo"], a) in tengo:
                    continue
                try:
                    s, d = self.serie(a, e["ritmo"])
                except Exception:
                    continue
                i = len(s) - 1
                f = [reglas.falta(s, x, i) for x in e["entrada"]]
                if max(f) > 3 or aprendizaje.opinion(self.mem, e, c, a, simulador.contexto(s, i, term.get(c)))[0] == 0:
                    continue
                lista = max(f) == 0
                if lista and (d["abierto"] or self.mem.dame("visto_%s_%s" % (e["id"], a), 0) >= s.t[i]):
                    continue  # con el mercado abierto ya se decidio en esta misma vuelta
                filas.append({"activo": a, "regla": e["nombre"], "ritmo": e["ritmo"], "falta": round(max(f), 2), "lista": lista,
                              "cumple": sum(x == 0 for x in f), "total": len(f),
                              "que": [reglas.explicar(x) for x, y in zip(e["entrada"], f) if y]})
        filas.sort(key=lambda x: (x["falta"], -x["cumple"]))
        vistos, r = set(), []
        for x in filas:
            if x["activo"] not in vistos:
                vistos.add(x["activo"])
                r.append(x)
        return r[:12], n

    def latir(self):
        """Deja constancia de cada revision, para que se vea que esta vivo."""
        cerca, n = self.cercania()
        hoy = guardia.dia_local()
        l = self.mem.dame("latido") or {}
        if l.get("dia") != hoy:
            l = {"dia": hoy, "revisiones": 0, "comprobaciones": 0, "ultimas": []}
        l["revisiones"] += 1
        l["comprobaciones"] += n
        l["bolsa"] = bool(self.bajar("SPY", "swing")["abierto"])
        l["ultimas"] = ([{"t": time.time(), "n": n, "senales": getattr(self, "senales", 0), "listas": sum(x["lista"] for x in cerca)}] + l["ultimas"])[:12]
        self.mem.pon("latido", l)
        self.mem.pon("cerca", cerca)

    def vuelta(self):
        """Una revision completa del mercado."""
        with self.turno:
            try:
                self.haciendo = "revisando el mercado"
                self.vigilar()
                self.buscar()
                v = self.valores()
                refs = []
                for a in ("SPY", "BTC-USD"):
                    try:
                        refs.append(self.precio(a))
                    except Exception:
                        refs.append(None)
                self.mem.x("INSERT OR REPLACE INTO valor VALUES(?,?,?,?,?,?)", time.time(), sum(v.values()), v["swing"], v["rapido"], *refs)
                guardia.revisar_frenos(self.mem, self.cfg, sum(v.values()))
                self.latir()
                self.mem.pon("ultima_vuelta", time.time())
            finally:
                self.haciendo = ""

    def reporte(self):
        v = self.valores()
        total, cap = sum(v.values()), self.mem.dame("capital")
        hoy = self.mem.q("SELECT * FROM operaciones WHERE fantasma=0 AND t_sal>?", time.time() - 86400)
        t = ["📊 TraderMente (dinero simulado)", "Vale %s (%+.2f%% desde el inicio)" % (dinero(total), (total / cap - 1) * 100),
             "Tranquilo: %s | Rápido: %s" % (dinero(v["swing"]), dinero(v["rapido"])),
             "Posiciones abiertas: %d | Cerradas hoy: %d (%s)" % (len(self.abiertas()), len(hoy), dinero(sum(o["dinero"] or 0 for o in hoy)))]
        t += ["💡 " + x["texto"] for x in self.mem.q("SELECT texto FROM diario WHERE tipo='leccion' AND t>? LIMIT 3", time.time() - 86400)]
        if self.mem.dame("freno"):
            t.append("🛑 Freno puesto: " + self.mem.dame("freno"))
        self.avisar("\n".join(t))

    def toca_estudiar(self):
        u = (self.mem.dame("ultimo_estudio") or {}).get("t", 0)
        ahora = time.localtime()
        ya = set(self.mem.dame("reglas_estudiadas") or [])
        if any(e["id"] not in ya and e["origen"] in ("base", "lectura") for e in self.mem.estrategias()):
            return True  # llegaron reglas nuevas: hay que examinarlas ya
        return time.time() - u > 26 * 3600 or (ahora.tm_hour >= self.cfg["hora_de_estudio"] and guardia.dia_local(u) != guardia.dia_local())

    def paso(self):
        """Lo que hace cada pocos minutos: estudia si toca y luego revisa."""
        if self.toca_estudiar():
            primera = self.mem.dame("ultimo_estudio") is None
            self.estudiar(evolucion=primera or time.localtime().tm_wday == 6)
            self.vuelta()
            self.reporte()
        else:
            self.vuelta()
