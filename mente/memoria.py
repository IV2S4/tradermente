"""La memoria: todo lo que vive el ecosistema queda en data/mente.db."""
import json
import os
import sqlite3
import threading
import time

from .base import DATOS

ESQUEMA = """
CREATE TABLE IF NOT EXISTS estado(k TEXT PRIMARY KEY, v TEXT);
CREATE TABLE IF NOT EXISTS estrategias(id TEXT PRIMARY KEY, json TEXT, origen TEXT, padre TEXT, creada REAL, activa INT DEFAULT 1);
CREATE TABLE IF NOT EXISTS notas(estrategia TEXT, clase TEXT, nota TEXT, json TEXT, t REAL, PRIMARY KEY(estrategia, clase));
CREATE TABLE IF NOT EXISTS operaciones(id INTEGER PRIMARY KEY AUTOINCREMENT, ritmo TEXT, activo TEXT, clase TEXT,
  estrategia TEXT, fantasma INT, t_ent REAL, t_senal REAL, ent REAL, cant REAL, stop REAL, stop_ini REAL, t_stop REAL,
  alto REAL, bajo REAL, ctx TEXT, porque TEXT, t_sal REAL, sal REAL, ret REAL, dinero REAL, motivo TEXT, autopsia TEXT,
  revisada INT DEFAULT 0, leccion TEXT);
CREATE TABLE IF NOT EXISTS lecciones(clave TEXT PRIMARY KEY, tipo TEXT, texto TEXT, casos INT, acierto REAL, media REAL,
  origen TEXT, activa INT, creada REAL, cambiada REAL);
CREATE TABLE IF NOT EXISTS diario(id INTEGER PRIMARY KEY AUTOINCREMENT, t REAL, tipo TEXT, texto TEXT);
CREATE TABLE IF NOT EXISTS videos(id TEXT PRIMARY KEY, url TEXT, titulo TEXT, canal TEXT, estado TEXT, json TEXT, t REAL);
CREATE TABLE IF NOT EXISTS valor(t REAL PRIMARY KEY, total REAL, swing REAL, rapido REAL, spy REAL, btc REAL);
CREATE TABLE IF NOT EXISTS noticias(activo TEXT PRIMARY KEY, json TEXT, t REAL);
"""


class Memoria:
    def __init__(self, ruta=None):
        self.cerrojo = threading.RLock()
        self.db = sqlite3.connect(ruta or os.path.join(DATOS, "mente.db"), check_same_thread=False)
        self.db.row_factory = sqlite3.Row
        self.db.executescript(ESQUEMA)
        self.db.commit()

    def q(self, sql, *a):
        with self.cerrojo:
            return [dict(r) for r in self.db.execute(sql, a).fetchall()]

    def x(self, sql, *a):
        with self.cerrojo:
            c = self.db.execute(sql, a)
            self.db.commit()
            return c.lastrowid

    def junto(self):
        """Varias escrituras como una sola: o se guardan todas o ninguna."""
        return _Junto(self)

    def dame(self, k, defecto=None):
        r = self.q("SELECT v FROM estado WHERE k=?", k)
        return json.loads(r[0]["v"]) if r else defecto

    def pon(self, k, v):
        self.x("INSERT INTO estado VALUES(?,?) ON CONFLICT(k) DO UPDATE SET v=excluded.v", k, json.dumps(v))

    def anota(self, tipo, texto):
        self.x("INSERT INTO diario(t,tipo,texto) VALUES(?,?,?)", time.time(), tipo, texto)

    def estrategias(self):
        r = self.q("SELECT * FROM estrategias WHERE activa=1 ORDER BY creada, id")
        return [dict(json.loads(x["json"]), origen=x["origen"], padre=x["padre"]) for x in r]

    def guarda_estrategia(self, e, origen, padre=None):
        limpia = {k: v for k, v in e.items() if k not in ("origen", "padre")}
        self.x("INSERT OR IGNORE INTO estrategias(id,json,origen,padre,creada) VALUES(?,?,?,?,?)",
               e["id"], json.dumps(limpia), origen, padre, time.time())

    def notas(self):
        r = {}
        for x in self.q("SELECT * FROM notas"):
            r[(x["estrategia"], x["clase"])] = dict(json.loads(x["json"]), nota=x["nota"])
        return r


class _Junto:
    def __init__(self, m):
        self.m = m

    def __enter__(self):
        self.m.cerrojo.acquire()
        return self.m.db

    def __exit__(self, tipo, *a):
        try:
            self.m.db.rollback() if tipo else self.m.db.commit()
        finally:
            self.m.cerrojo.release()
