"""Cosas compartidas: configuracion, llaves, hora y red."""
import json
import os
import time
import urllib.error
import urllib.request

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATOS = os.environ.get("TRADERMENTE_DATOS") or os.path.join(RAIZ, "data")
os.makedirs(DATOS, exist_ok=True)


def leer_config():
    with open(os.path.join(RAIZ, "config.json"), encoding="utf-8") as f:
        return json.load(f)


def llaves():
    """Lee el archivo .env (y las variables del sistema, para GitHub)."""
    r = {}
    ruta = os.path.join(RAIZ, ".env")
    if os.path.exists(ruta):
        with open(ruta, encoding="utf-8-sig") as f:
            for linea in f:
                linea = linea.strip()
                if linea and not linea.startswith("#") and "=" in linea:
                    k, v = linea.split("=", 1)
                    r[k.strip()] = v.strip().strip('"').strip("'")
    for k in ("GEMINI_API_KEY", "TELEGRAM_TOKEN", "TELEGRAM_CHAT_ID", "YOUTUBE_API_KEY"):
        if not r.get(k) and os.environ.get(k):
            r[k] = os.environ[k]
    return r


def guardar_llave(nombre, valor):
    """Escribe una llave en .env sin tocar las demas."""
    valor = "".join(valor.split())
    if nombre not in ("GEMINI_API_KEY", "YOUTUBE_API_KEY", "TELEGRAM_TOKEN", "TELEGRAM_CHAT_ID"):
        raise ValueError("llave desconocida")
    if not 5 <= len(valor) <= 300 or not valor.isascii() or not valor.isprintable() or "#" in valor or '"' in valor:
        raise ValueError("Eso no parece una llave. Cópiala completa y pégala otra vez.")
    ruta = os.path.join(RAIZ, ".env")
    lineas = []
    if os.path.exists(ruta):
        with open(ruta, encoding="utf-8-sig") as f:
            lineas = f.read().splitlines()
    puesta = False
    for i, l in enumerate(lineas):
        if l.split("=", 1)[0].strip() == nombre:
            lineas[i], puesta = nombre + "=" + valor, True
    if not puesta:
        lineas.append(nombre + "=" + valor)
    with open(ruta + ".tmp", "w", encoding="utf-8") as f:
        f.write("\n".join(lineas) + "\n")
    os.replace(ruta + ".tmp", ruta)


def clase_de(activo, cfg):
    for clase, lista in cfg["activos"].items():
        if activo in lista:
            return clase
    return "cripto" if activo.endswith("-USD") else "accion"


def pedir(url, datos=None, cabeceras=None, espera=25, intentos=3):
    """Descarga con reintentos. Nunca mete la llave en el mensaje de error."""
    cab = {"User-Agent": "Mozilla/5.0 (TraderMente)"}
    cab.update(cabeceras or {})
    cuerpo = None
    if datos is not None:
        cuerpo = json.dumps(datos).encode("utf-8")
        cab["Content-Type"] = "application/json"
    ultimo = None
    for i in range(intentos):
        try:
            req = urllib.request.Request(url, data=cuerpo, headers=cab)
            with urllib.request.urlopen(req, timeout=espera) as r:
                return r.read()
        except urllib.error.HTTPError as e:
            detalle = ""
            try:
                detalle = e.read().decode("utf-8", "replace")[:300]
            except Exception:
                pass
            ultimo = "HTTP %s %s" % (e.code, detalle)
            if e.code not in (429, 500, 502, 503, 504):
                break
        except Exception as e:  # red caída, tiempo agotado...
            ultimo = type(e).__name__ + ": " + str(e)
        if i < intentos - 1:
            time.sleep(2 * (i + 1))
    raise RuntimeError(ultimo or "sin respuesta")
