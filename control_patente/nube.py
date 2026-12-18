# SPDX-License-Identifier: GPL-3.0-only
"""Sube a Firebase (Realtime Database) los totales diarios del conteo, por tipo de vehículo.

Solo se suben números: cuántos autos, motos, buses y camiones entraron y salieron cada día.
Nada de patentes, capturas ni video. La base local (SQLite) sigue siendo la fuente: cada día se
recalcula entero y se escribe con PUT, así que repetir un envío no duplica nada y, si se corta
internet, al volver se sube el total correcto.

Estructura en Firebase:
    conteos/<equipo>/<AAAA-MM-DD> = {
        "auto": {"entra": 12, "sale": 9}, "moto": {...}, "bus": {...}, "camion": {...},
        "total": {"entra": 15, "sale": 10}, "actualizado": "2026-12-18T16:05:00"}

Configuración (variables de entorno, p. ej. ~/.config/control_patente/firebase.env, fuera del repo):
    FIREBASE_API_KEY    clave web del proyecto (Configuración del proyecto → General)
    FIREBASE_DB_URL     https://<proyecto>-default-rtdb.firebaseio.com
    FIREBASE_EMAIL      usuario de la Orange Pi en Authentication (correo/contraseña)
    FIREBASE_PASSWORD
    CONTEO_EQUIPO       nombre de este punto de conteo (p. ej. camara1)
    CONTEO_DESDE        solo subir conteos desde esta fecha/hora (AAAA-MM-DD o AAAA-MM-DDTHH:MM)

Uso:
    python -m control_patente.nube --db pruebas/conteo.db            # sigue subiendo cada 60 s
    python -m control_patente.nube --db pruebas/conteo.db --una-vez  # un envío y termina
    python -m control_patente.nube --db pruebas/conteo.db --ver      # muestra lo que subiría
"""
import argparse
import datetime as dt
import json
import logging
import os
import sqlite3
import time
import urllib.error
import urllib.parse
import urllib.request

log = logging.getLogger("nube")
TIPOS = ("auto", "moto", "bus", "camion")
AUTH_URL = "https://identitytoolkit.googleapis.com/v1/accounts:signInWithPassword?key="


def cortes_locales(borrados):
    """Marcas de borrado de la página web ({fecha: instante ISO en UTC}) → {fecha: hora local 'AAAA-MM-DDTHH:MM:SS'}.

    Lo contado ese día antes de la marca ya no se sube (el administrador lo borró)."""
    cortes = {}
    for fecha, cuando in (borrados or {}).items():
        try:
            t = dt.datetime.fromisoformat(str(cuando).replace("Z", "+00:00"))
        except ValueError:
            continue
        local = (t.astimezone() if t.tzinfo else t).replace(tzinfo=None)
        cortes[fecha] = local.isoformat(timespec="seconds")
    return cortes


def totales_por_dia(db, desde="", dias=None, cortes=None):
    """{fecha: {tipo: {"entra", "sale"}, "total": {...}}} a partir de la tabla conteos."""
    cortes = cortes or {}
    sql = ("SELECT substr(ts, 1, 10), clase, direccion, COUNT(*) FROM conteos WHERE ts >= ?"
           + (" AND substr(ts, 1, 10) IN (%s)" % ",".join("?" * len(dias)) if dias else "")
           + " AND NOT (substr(ts, 1, 10) = ? AND ts < ?)" * len(cortes)
           + " GROUP BY 1, 2, 3")
    args = (desde, *(dias or ()), *(x for par in cortes.items() for x in par))
    salida = {}
    for fecha, clase, direccion, n in db.execute(sql, args):
        d = salida.setdefault(fecha, {t: {"entra": 0, "sale": 0} for t in (*TIPOS, "total")})
        sentido = "entra" if direccion == "ENTRA" else "sale"
        d.setdefault(clase if clase in TIPOS else "otro", {"entra": 0, "sale": 0})[sentido] += n
        d["total"][sentido] += n
    return salida


class Firebase:
    def __init__(self, api_key, db_url, email, password, timeout=20):
        self.api_key, self.db_url = api_key, db_url.rstrip("/")
        self.email, self.password, self.timeout = email, password, timeout
        self.token, self.vence = None, 0.0

    def _pedir(self, metodo, url, cuerpo):
        req = urllib.request.Request(url, data=json.dumps(cuerpo).encode(), method=metodo,
                                     headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=self.timeout) as r:
            return json.loads(r.read() or b"null")

    def _entrar(self):
        r = self._pedir("POST", AUTH_URL + urllib.parse.quote(self.api_key),
                        {"email": self.email, "password": self.password, "returnSecureToken": True})
        self.token = r["idToken"]
        self.vence = time.time() + int(r.get("expiresIn", 3600)) - 300  # renovar 5 min antes
        log.info("Sesión iniciada en Firebase como %s", self.email)

    def leer(self, ruta):
        return self.poner(ruta, None, metodo="GET")

    def poner(self, ruta, valor, metodo="PUT"):
        if not self.token or time.time() >= self.vence:
            self._entrar()
        url = f"{self.db_url}/{ruta}.json?auth={urllib.parse.quote(self.token)}"
        try:
            if metodo == "GET":
                with urllib.request.urlopen(url, timeout=self.timeout) as r:
                    return json.loads(r.read() or b"null")
            return self._pedir(metodo, url, valor)
        except urllib.error.HTTPError as e:
            if e.code == 401:  # token vencido o revocado: entrar de nuevo una vez
                self.token = None
            raise


def sincronizar(db, nube, equipo, desde, enviado, dias=None):
    """Sube los días cuyo total cambió respecto de `enviado` (que se actualiza). Devuelve cuántos subió."""
    n = 0
    cortes = cortes_locales(nube.leer(f"borrados/{equipo}"))
    totales = totales_por_dia(db, desde, dias, cortes)
    for fecha in cortes:  # borrado sin conteos nuevos: no queda nada que subir ese día
        if fecha not in totales:
            enviado.pop(fecha, None)
    for fecha, datos in sorted(totales.items()):
        if enviado.get(fecha) == datos:
            continue
        nube.poner(f"conteos/{equipo}/{fecha}",
                   dict(datos, actualizado=dt.datetime.now().isoformat(timespec="seconds")))
        enviado[fecha] = datos
        n += 1
        log.info("Subido %s: %d entran, %d salen", fecha, datos["total"]["entra"], datos["total"]["sale"])
    return n


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--db", default="pruebas/conteo.db")
    ap.add_argument("--cada", type=float, default=60, help="segundos entre revisiones")
    ap.add_argument("--una-vez", action="store_true", help="subir una vez y terminar")
    ap.add_argument("--ver", action="store_true", help="solo mostrar lo que se subiría")
    a = ap.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s", datefmt="%H:%M:%S")

    desde = os.environ.get("CONTEO_DESDE", "")
    equipo = os.environ.get("CONTEO_EQUIPO", "camara1")
    if not all(c.isalnum() or c in "-_" for c in equipo):
        raise SystemExit("CONTEO_EQUIPO solo puede tener letras, números, '-' y '_'")
    db = sqlite3.connect(f"file:{a.db}?mode=ro", uri=True, timeout=10)
    if a.ver:
        print(json.dumps(totales_por_dia(db, desde), indent=1, ensure_ascii=False))
        return
    faltan = [v for v in ("FIREBASE_API_KEY", "FIREBASE_DB_URL", "FIREBASE_EMAIL", "FIREBASE_PASSWORD")
              if not os.environ.get(v)]
    if faltan:
        raise SystemExit("Faltan variables: " + ", ".join(faltan))
    nube = Firebase(os.environ["FIREBASE_API_KEY"], os.environ["FIREBASE_DB_URL"],
                    os.environ["FIREBASE_EMAIL"], os.environ["FIREBASE_PASSWORD"])
    enviado, espera, completo = {}, a.cada, True
    while True:
        try:
            # La primera vez (y tras un error) se revisan todos los días; después solo hoy y ayer.
            hoy = dt.date.today()
            dias = None if completo else [hoy.isoformat(), (hoy - dt.timedelta(days=1)).isoformat()]
            sincronizar(db, nube, equipo, desde, enviado, dias)
            completo, espera = False, a.cada
        except (urllib.error.URLError, OSError, KeyError, ValueError, sqlite3.Error) as e:
            detalle = e.read().decode(errors="replace")[:200] if isinstance(e, urllib.error.HTTPError) else ""
            log.warning("No se pudo subir (%s %s); reintento en %d s", e, detalle, min(espera * 2, 900))
            completo, espera = True, min(espera * 2, 900)  # sin internet: espaciar los intentos
            if a.una_vez:
                raise SystemExit(1)
        if a.una_vez:
            return
        time.sleep(espera)


if __name__ == "__main__":
    main()
