"""TraderMente. Uso:  python bot.py            (panel + trabajo continuo)
                   python bot.py una-vez    (una revision y termina; para GitHub)"""
import sys
import threading
import time
import traceback
import webbrowser

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

import json
import os

from mente.base import DATOS, RAIZ, llaves
from mente.ecosistema import Ecosistema


def primera_clase(eco):
    """Una sola vez: pone en la fila las clases elegidas y las ve por tandas."""
    if not eco.mem.dame("clase_1"):
        with open(os.path.join(RAIZ, "mente", "lista_videos.json"), encoding="utf-8") as f:
            for v in json.load(f):
                try:
                    eco.agregar_video("https://youtu.be/" + v)
                except ValueError:
                    pass
        eco.mem.pon("clase_1", True)
    if llaves().get("GEMINI_API_KEY") and eco.mem.q("SELECT 1 FROM videos WHERE estado='pendiente'"):
        with eco.turno:
            try:
                eco.escuela()
            finally:
                eco.haciendo = ""


def fallo_gemini(eco):
    """Si Gemini aviso hace poco que esta lleno, no insistir cada minuto."""
    return bool(eco.mem.q("SELECT 1 FROM diario WHERE tipo='aviso' AND texto LIKE 'Gemini%' AND t>?", time.time() - 600))


def trabajar(eco, despertar):
    while True:
        try:
            eco.paso()
            primera_clase(eco)
            print(time.strftime("%H:%M"), "revisión lista. Vale $%.2f" % sum(eco.valores().values()), flush=True)
        except Exception as e:
            traceback.print_exc()
            eco.mem.anota("aviso", "Tropecé y sigo: %s: %s" % (type(e).__name__, str(e)[:200]))
        ya = len(eco.mem.q("SELECT 1 FROM videos WHERE estado IN ('visto','fallo') AND t>?", time.time() - 20 * 3600))
        quedan = llaves().get("GEMINI_API_KEY") and ya < eco.cfg["videos_por_dia"] and \
            eco.mem.q("SELECT 1 FROM videos WHERE estado='pendiente'")
        despertar.wait(90 if quedan and not fallo_gemini(eco) else eco.cfg["minutos_entre_revisiones"] * 60)
        despertar.clear()


if __name__ == "__main__":
    nube = os.path.join(DATOS, "nube.txt")
    if os.path.exists(nube) and "local" not in sys.argv:
        # Ya trabaja en GitHub. Si tambien corriera aqui, habria dos con cuentas distintas.
        with open(nube, encoding="utf-8") as f:
            url = f.read().strip()
        print("TraderMente trabaja en la nube. Abriendo", url, flush=True)
        webbrowser.open(url)
        sys.exit(0)
    eco = Ecosistema()
    if "una-vez" in sys.argv:
        eco.paso()
        sys.exit(0)
    from mente.panel import abrir_panel
    despertar = threading.Event()
    url = abrir_panel(eco, despertar)
    print("Panel:", url, "\nDeja esta ventana abierta. Para apagarlo, ciérrala.", flush=True)
    threading.Thread(target=trabajar, args=(eco, despertar), daemon=True).start()
    if "sin-navegador" not in sys.argv:
        webbrowser.open(url)
    try:
        while True:
            time.sleep(3600)
    except KeyboardInterrupt:
        pass
