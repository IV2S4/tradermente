"""El panel: una página que solo se abre en tu propia PC."""
import json
import os
import secrets
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from . import cerebro, reglas
from .base import RAIZ, guardar_llave, llaves

LLAVE = secrets.token_urlsafe(24)


def todo(eco):
    m, cfg = eco.mem, eco.cfg
    k = llaves()
    v = eco.valores()
    ab = []
    nombres = {e["id"]: e["nombre"] for e in m.estrategias()}
    for o in eco.abiertas():
        try:
            p = eco.precio(o["activo"], o["ritmo"])
        except Exception:
            p = o["ent"]
        c = eco.costo(o["clase"])
        ab.append(dict(o, precio=p, regla=nombres.get(o["estrategia"], o["estrategia"]), porque=json.loads(o["porque"]),
                       ahora=o["cant"] * (p * (1 - c) - o["ent"] * (1 + c)), vale=o["cant"] * p))
    cerr = m.q("SELECT * FROM operaciones WHERE t_sal IS NOT NULL AND fantasma=0 ORDER BY t_sal DESC LIMIT 100")
    for o in cerr:
        o["regla"] = nombres.get(o["estrategia"], o["estrategia"])
        o["porque"] = json.loads(o["porque"] or "[]")
    valor = m.q("SELECT * FROM valor ORDER BY t")
    if len(valor) > 600:
        paso = len(valor) / 600
        valor = [valor[int(i * paso)] for i in range(600)] + [valor[-1]]
    notas = m.notas()
    ests = []
    for e in m.estrategias():
        ests.append({"id": e["id"], "nombre": e["nombre"], "ritmo": e["ritmo"], "idea": e["idea"], "origen": e["origen"], "apagada": eco.apagada(e), "fuente": eco.lecturas.get(e["id"]),
                     "entrada": [reglas.explicar(c) for c in e["entrada"]], "salida": [reglas.explicar(c) for c in e["salida"]],
                     "stop": e["stop_atr"], "max_velas": e["max_velas"], "sigue": e["stop_sigue"],
                     "notas": {c: notas[(e["id"], c)] for c in cfg["activos"] if (e["id"], c) in notas}})
    vids = m.q("SELECT * FROM videos ORDER BY t DESC LIMIT 60")
    for x in vids:
        x["json"] = json.loads(x["json"] or "{}")
    total = sum(v.values())
    n = m.q("SELECT COUNT(*) n, SUM(ret>0) g, SUM(dinero) d FROM operaciones WHERE t_sal IS NOT NULL AND fantasma=0")[0]
    return {"total": total, "capital": m.dame("capital"), "partes": v, "inicio": m.dame("inicio"),
            "haciendo": eco.haciendo, "latido": m.dame("latido"), "cerca": m.dame("cerca") or [], "cada": cfg["minutos_entre_revisiones"] * 60, "ahora": time.time(), "ultima": m.dame("ultima_vuelta"), "estudio": m.dame("ultimo_estudio"),
            "pausa": m.dame("pausa"), "freno": m.dame("freno"), "dia": m.dame("dia"), "pico": m.dame("pico"),
            "abiertas": ab, "cerradas": cerr, "cuenta": n, "valor": valor, "estrategias": ests, "videos": vids,
            "lecciones": m.q("SELECT * FROM lecciones ORDER BY activa DESC, origen DESC, ABS(media)*casos DESC LIMIT 200"),
            "fantasmas": m.q("SELECT COUNT(*) n, SUM(t_sal IS NOT NULL) c, SUM(ret<0) bien FROM operaciones WHERE fantasma=1")[0],
            "diario": m.q("SELECT * FROM diario ORDER BY id DESC LIMIT 120"), "radar": m.dame("radar"),
            "guardia": cfg["guardia"], "ritmos": cfg["ritmos"], "canales": cfg.get("canales_youtube", []),
            "rapidos": cfg["activos_rapidos"], "activos": cfg["activos"],
            "tiene": {"gemini": bool(k.get("GEMINI_API_KEY")), "telegram": bool(k.get("TELEGRAM_TOKEN") and k.get("TELEGRAM_CHAT_ID")),
                      "youtube": bool(k.get("YOUTUBE_API_KEY"))}}


def velas(eco, activo, ritmo):
    if activo not in eco.universo(ritmo) or ritmo not in eco.cfg["ritmos"]:
        raise ValueError("activo desconocido")
    s, d = eco.serie(activo, ritmo)
    n = 160
    return {"activo": activo, "nombre": d["nombre"], "precio": d["precio"], "abierto": d["abierto"], "viejo": bool(d.get("viejo")),
            "v": s.v[-n:], "m50": s.ind("sma", 50)[-n:], "m200": s.ind("sma", 200)[-n:],
            "ops": eco.mem.q("SELECT t_ent,ent,t_sal,sal,stop,ret,estrategia FROM operaciones WHERE activo=? AND ritmo=? AND fantasma=0", activo, ritmo)}


def accion(eco, despertar, d):
    q = d.get("que")
    if q == "pausa":
        eco.mem.pon("pausa", bool(d.get("valor")))
        eco.mem.anota("tu", "Me pusiste en pausa." if d.get("valor") else "Me quitaste la pausa.")
        return "En pausa: no compra nada nuevo, pero sigue cuidando lo abierto." if d.get("valor") else "Trabajando otra vez."
    if q == "quitar_freno":
        eco.mem.pon("freno", None)
        eco.mem.pon("pico", sum(eco.valores().values()))
        eco.mem.anota("tu", "Quitaste el freno de emergencia.")
        return "Freno quitado."
    if q == "video":
        t = eco.agregar_video(str(d.get("url", "")))
        if not llaves().get("GEMINI_API_KEY"):
            return "Guardado: %s. Lo verá cuando pongas tu llave de Gemini." % t
        _aparte(eco, eco_ver)
        return "Guardado: %s. Lo está viendo; tarda unos minutos." % t
    if q == "llave":
        guardar_llave("GEMINI_API_KEY", str(d.get("valor", "")))
        try:
            cerebro.probar(eco.cfg)
        except Exception as e:
            t = str(e)
            if "429" in t:
                return "Guardada. Google dice que por ahora llegaste al límite gratis; volverá a intentarlo."
            malo = any(x in t for x in ("API key", "API_KEY", "HTTP 401", "HTTP 403", "HTTP 400"))
            raise ValueError("La guardé, pero Google no la acepta. Revisa que esté completa o crea otra." if malo
                             else "La guardé, pero no pude probarla: " + t[:140])
        eco.mem.anota("tu", "Me conectaste el cerebro de IA. Ya puedo ver videos y leer noticias.")
        if eco.mem.q("SELECT 1 FROM videos WHERE estado='pendiente'"):
            _aparte(eco, eco_ver)
        return "¡Funciona! Ya puede ver videos y leer noticias."
    if q == "estudiar":
        if eco.haciendo:
            return "Ya está ocupado: " + eco.haciendo
        _aparte(eco, lambda e: e.estudiar(evolucion=bool(d.get("evolucion"))))
        return "Estudiando. Tarda un minuto o dos."
    if q == "revisar":
        despertar.set()
        return "Revisando el mercado."
    if q == "telegram":
        return "Mensaje enviado." if eco.avisar("👋 Hola, soy TraderMente. Por aquí te aviso de cada compra y venta simulada.") else \
            "No se pudo. Revisa TELEGRAM_TOKEN y TELEGRAM_CHAT_ID en el archivo .env."
    raise ValueError("no sé qué hacer con eso")


def eco_ver(eco):
    with eco.turno:
        try:
            eco.escuela()
        finally:
            eco.haciendo = ""


def _aparte(eco, f):
    def correr():
        try:
            f(eco)
        except Exception as e:
            eco.mem.anota("aviso", "Tropecé: %s" % str(e)[:200])
    threading.Thread(target=correr, daemon=True).start()


def abrir_panel(eco, despertar, puerto=None):
    puerto = puerto or eco.cfg["puerto_panel"]

    class Manejador(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def _manda(self, cod, cuerpo, tipo="application/json"):
            b = cuerpo.encode("utf-8") if isinstance(cuerpo, str) else json.dumps(cuerpo).encode("utf-8")
            self.send_response(cod)
            self.send_header("Content-Type", tipo + "; charset=utf-8")
            self.send_header("Content-Length", str(len(b)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Frame-Options", "SAMEORIGIN")
            self.end_headers()
            self.wfile.write(b)

        def _mio(self, llave=True):
            """Solo tu PC, y solo esta página: otra web abierta en el navegador no puede mandar órdenes."""
            if self.headers.get("Host", "") not in ("127.0.0.1:%d" % puerto, "localhost:%d" % puerto):
                return False
            return not llave or secrets.compare_digest(self.headers.get("X-Llave", ""), LLAVE)

        def do_GET(self):
            try:
                if self.path in ("/", "/panel", "/espectaculo"):
                    if not self._mio(False):
                        return self._manda(403, {"error": "no"})
                    with open(os.path.join(RAIZ, "mente", "panel.html" if self.path == "/panel" else "espectaculo.html"), encoding="utf-8") as f:
                        return self._manda(200, f.read().replace("__LLAVE__", LLAVE), "text/html")
                if not self._mio():
                    return self._manda(403, {"error": "no"})
                if self.path == "/api/todo":
                    return self._manda(200, todo(eco))
                if self.path.startswith("/api/velas/"):
                    _, _, _, ritmo, activo = self.path.split("/", 4)
                    return self._manda(200, velas(eco, activo, ritmo))
                self._manda(404, {"error": "no existe"})
            except (BrokenPipeError, ConnectionError):
                pass
            except Exception as e:
                self._manda(500, {"error": str(e)[:200]})

        def do_POST(self):
            if not self._mio() or self.path != "/api/accion":
                return self._manda(403, {"error": "no"})
            try:
                n = min(int(self.headers.get("Content-Length", 0)), 10000)
                self._manda(200, {"ok": accion(eco, despertar, json.loads(self.rfile.read(n)))})
            except Exception as e:
                self._manda(400, {"error": str(e)[:200]})

    srv = None
    for p in range(puerto, puerto + 10):
        try:
            srv = ThreadingHTTPServer(("127.0.0.1", p), Manejador)
            puerto = p
            break
        except OSError:
            continue
    if not srv:
        raise RuntimeError("no hay un puerto libre para el panel")
    srv.daemon_threads = True
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return "http://127.0.0.1:%d/" % puerto
