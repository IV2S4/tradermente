"""TraderMente en la nube: hace UNA revision completa y deja lista la pagina para el telefono.

GitHub lo llama cada pocos minutos (.github/workflows/tradermente.yml). La memoria llega en
data/mente.db y se guarda otra vez al terminar.
"""
import json
import os
import shutil
import sqlite3
import sys
import time
import traceback

from mente import cerebro, panel
from mente.base import DATOS, RAIZ, llaves
from mente.ecosistema import Ecosistema

SITIO = os.path.join(RAIZ, "sitio")
REPO = os.environ.get("GITHUB_REPOSITORY", "")
CADA = 15 * 60  # cada cuanto lo llama GitHub


class _Nada:
    def set(self):
        pass


def obedecer(eco, orden, video):
    """Ordenes que tu mandas desde el telefono con el boton de GitHub."""
    try:
        if orden == "pausar":
            panel.accion(eco, _Nada(), {"que": "pausa", "valor": True})
        elif orden == "seguir":
            panel.accion(eco, _Nada(), {"que": "pausa", "valor": False})
        elif orden == "quitar el freno":
            panel.accion(eco, _Nada(), {"que": "quitar_freno"})
        elif orden == "estudiar":
            eco.estudiar()
        if video.strip():
            eco.agregar_video(video.strip())
    except Exception as e:
        eco.mem.anota("aviso", "No pude cumplir tu orden: %s" % str(e)[:150])


def probar_llave(eco):
    """Avisa en el diario cuando la llave de Gemini empieza a servir o deja de servir."""
    if not llaves().get("GEMINI_API_KEY"):
        eco.mem.pon("gemini_ok", None)
        return
    if eco.mem.dame("gemini_ok") is True:
        return
    try:
        cerebro.probar(eco.cfg)
        eco.mem.pon("gemini_ok", True)
        eco.mem.anota("tu", "Me conectaste el cerebro de IA en la nube. Ya puedo ver videos y leer noticias.")
        print("Gemini: funciona")
    except Exception as e:
        t = str(e)
        print("Gemini: fallo", t[:200])
        if any(x in t for x in ("API key", "API_KEY", "HTTP 400", "HTTP 401", "HTTP 403")):
            if eco.mem.dame("gemini_ok") is not False:
                eco.mem.anota("aviso", "Google no acepta la llave de Gemini que está en GitHub. Hay que revisarla.")
            eco.mem.pon("gemini_ok", False)


def trabajar(eco):
    eco.paso()
    pendientes = eco.mem.q("SELECT 1 FROM videos WHERE estado='pendiente'")
    if pendientes and llaves().get("GEMINI_API_KEY"):
        with eco.turno:
            try:
                eco.escuela()
            finally:
                eco.haciendo = ""
        eco.latir()


def _json(ruta, d):
    ruta = os.path.join(SITIO, ruta)
    os.makedirs(os.path.dirname(ruta), exist_ok=True)
    with open(ruta, "w", encoding="utf-8") as f:
        json.dump(d, f, ensure_ascii=False, separators=(",", ":"))


def publicar(eco):
    """Escribe la pagina: las mismas pantallas de la PC, pero leyendo archivos."""
    shutil.rmtree(SITIO, ignore_errors=True)
    os.makedirs(SITIO)
    for viejo, nuevo in (("espectaculo.html", "index.html"), ("panel.html", "panel.html")):
        with open(os.path.join(RAIZ, "mente", viejo), encoding="utf-8") as f:
            t = f.read().replace("__LLAVE__", "NUBE")
        t = t.replace("<title>", '<meta name="robots" content="noindex"><meta name="theme-color" content="#07080d">'
                      '<link rel="manifest" href="manifest.json"><link rel="icon" href="icono-192.png">'
                      '<link rel="apple-touch-icon" href="icono-192.png"><title>', 1)
        with open(os.path.join(SITIO, nuevo), "w", encoding="utf-8") as f:
            f.write(t)
    for n in ("icono-192.png", "icono-512.png"):
        shutil.copy(os.path.join(RAIZ, "iconos", n), SITIO)
    _json("manifest.json", {"name": "TraderMente", "short_name": "TraderMente", "lang": "es", "start_url": "./", "scope": "./",
                            "display": "standalone", "background_color": "#07080d", "theme_color": "#07080d",
                            "icons": [{"src": "icono-%d.png" % n, "sizes": "%dx%d" % (n, n), "type": "image/png",
                                       "purpose": "any"} for n in (192, 512)]})
    d = panel.todo(eco)
    d.update(cada=CADA, haciendo="", repo=REPO)
    _json("datos/todo.json", d)
    n = 0
    for ritmo in eco.cfg["ritmos"]:
        for a in eco.universo(ritmo):
            try:
                _json("datos/velas/%s/%s.json" % (ritmo, a), panel.velas(eco, a, ritmo))
                n += 1
            except Exception:
                pass
    return n


def guardar(eco, destino):
    """Copia sana de la memoria; si algo salio mal, no reemplaza la buena."""
    if os.path.exists(destino):
        os.remove(destino)
    copia = sqlite3.connect(destino)
    with eco.mem.cerrojo:
        eco.mem.db.backup(copia)
    if copia.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
        raise RuntimeError("la copia de la memoria salio mal")
    copia.close()


def main():
    if not os.path.exists(os.path.join(DATOS, "mente.db")) and not os.environ.get("EMPEZAR_DE_CERO"):
        sys.exit("No encontre la memoria (data/mente.db). Paro aqui para no empezar de cero por accidente.")
    eco, mal = Ecosistema(), False
    probar_llave(eco)
    obedecer(eco, os.environ.get("ORDEN", ""), os.environ.get("VIDEO", ""))
    try:
        trabajar(eco)
    except Exception as e:
        traceback.print_exc()
        mal = True
        eco.haciendo = ""
        eco.mem.anota("aviso", "Tropecé y sigo: %s: %s" % (type(e).__name__, str(e)[:200]))
    n = publicar(eco)
    guardar(eco, os.path.join(RAIZ, "memoria-nueva.db"))
    total = sum(len(eco.universo(r)) for r in eco.cfg["ritmos"])
    print("%s revisión lista. Vale $%.2f. Gráficas: %d de %d." % (time.strftime("%H:%M"), sum(eco.valores().values()), n, total))
    if mal or n < total / 2:
        print("::warning::Revisión incompleta: revisa el diario.")


if __name__ == "__main__":
    main()
