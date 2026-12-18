# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 Centro C+ - Universidad del Desarrollo y autores (ver AUTHORS.md)
"""Chequeo liviano del contador desde una terminal (SSH/PuTTY) o un enlace de poca capacidad.

El contador (control_patente.conteo) deja cada pocos segundos en --estado (por defecto
/dev/shm/control_patente, en RAM: no gasta la tarjeta SD):
  estado.json     totales, FPS, último evento, hora
  miniatura.jpg   cuadro anotado pequeño (~160 px de ancho, 3-6 KB)

Este comando lo muestra:
  python -m control_patente.estado                  # una línea de texto (~60 bytes)
  python -m control_patente.estado --imagen         # línea + miniatura a color
  python -m control_patente.estado --imagen --modo ascii -w 50    # para enlaces lentos (~1 KB)
  python -m control_patente.estado --seguir 10      # se actualiza cada 10 s (Ctrl+C para salir)
  python -m control_patente.estado --json           # el JSON tal cual, para scripts o LoRa

La línea de texto está pensada para caber en un paquete LoRa:
  14:03:22 E12 S9 +3 7.8fps | ENTRA auto 14:02:58
"""
import argparse
import json
import os
import pathlib
import shutil
import sys
import time

import cv2

from .terminal import MODOS, a_texto

CARPETA = "/dev/shm/control_patente"


class EscritorEstado:
    """Lo usa el contador: escribe estado.json y miniatura.jpg de forma atómica."""

    def __init__(self, carpeta=CARPETA, cada=5.0, ancho_miniatura=160):
        self.dir = pathlib.Path(carpeta)
        self.dir.mkdir(parents=True, exist_ok=True)
        self.cada = cada
        self.ancho = ancho_miniatura
        self.t_ult = 0.0
        self.inicio = time.time()
        self.revisar_video = self.video_hasta = 0.0

    def toca(self):
        ahora = time.time()
        if ahora >= self.revisar_video:
            self.revisar_video = ahora + 0.5
            try:
                self.video_hasta = (self.dir / "demanda-video").stat().st_mtime + 3
            except OSError:
                self.video_hasta = 0
        intervalo = 1 / 12 if ahora < self.video_hasta else self.cada
        return ahora - self.t_ult >= intervalo

    def _atomico(self, nombre, datos):
        tmp = self.dir / (nombre + ".tmp")
        tmp.write_bytes(datos)
        os.replace(tmp, self.dir / nombre)  # el lector nunca ve un archivo a medias

    def publicar_mapa(self, marcador, fps, linea, cajas):
        mapa = dict(t=time.time(), entra=marcador["ENTRA"], sale=marcador["SALE"],
                    desde=marcador["desde"].strftime("%H:%M:%S"), fps=round(fps, 1),
                    linea=[*linea.p1, *linea.p2], vehiculos=cajas, clases=marcador.get("clases", {}))
        self._atomico("mapa.json", json.dumps(mapa).encode())

    def escribir(self, estado, cuadro=None):
        self.t_ult = time.time()
        estado = dict(estado, t=round(self.t_ult, 1), cada=self.cada, inicio=round(self.inicio))
        if cuadro is not None:
            h, w = cuadro.shape[:2]
            mini = cv2.resize(cuadro, (self.ancho, max(1, h * self.ancho // w)), interpolation=cv2.INTER_AREA)
            ok, jpg = cv2.imencode(".jpg", mini, [cv2.IMWRITE_JPEG_QUALITY, 60])
            if ok:
                self._atomico("miniatura.jpg", jpg.tobytes())
        self._atomico("estado.json", json.dumps(estado, ensure_ascii=False).encode())


def linea(e, ahora=None):
    """Resumen de una línea (~60 bytes)."""
    ahora = ahora or time.time()
    hora = time.strftime("%H:%M:%S", time.localtime(e["t"]))
    txt = f"{hora} E{e['entra']} S{e['sale']} {e['entra'] - e['sale']:+d} {e['fps']:.1f}fps"
    if e.get("clases"):  # p. ej. "a12/9 m1/0 b0/0 c2/1": inicial del tipo, entran/salen
        txt += " " + " ".join(f"{c[0]}{n[0]}/{n[1]}" for c, n in e["clases"].items())
    if e.get("ultimo"):
        u = e["ultimo"]
        txt += f" | {u['dir']} {u['clase']} {u['hora']}"
        if u.get("patente"):
            txt += f" {u['patente']}"
    atraso = ahora - e["t"]
    if atraso > 3 * e.get("cada", 5):
        txt += f"  ** SIN DATOS hace {int(atraso)} s: ¿contador detenido? **"
    return txt


def leer(carpeta):
    p = pathlib.Path(carpeta) / "estado.json"
    try:
        return json.loads(p.read_text())
    except FileNotFoundError:
        return None


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--estado", default=CARPETA, help="carpeta donde escribe el contador")
    ap.add_argument("--imagen", action="store_true", help="mostrar también la miniatura")
    ap.add_argument("--modo", choices=MODOS, default="color", help="cómo dibujar la miniatura")
    ap.add_argument("-w", "--ancho", type=int, default=0, help="columnas de la miniatura (0 = terminal)")
    ap.add_argument("--seguir", type=float, default=0, metavar="SEG",
                    help="repetir cada SEG segundos; solo redibuja si hay datos nuevos")
    ap.add_argument("--json", action="store_true", help="imprimir el JSON crudo")
    a = ap.parse_args()

    ult_t, avisado = None, False
    try:
        while True:
            e = leer(a.estado)
            if e is None:
                print(f"No hay estado en {a.estado}: ¿está corriendo el contador?", file=sys.stderr)
                if not a.seguir:
                    sys.exit(1)
            elif a.json:
                print(json.dumps(e, ensure_ascii=False))
            elif e["t"] != ult_t or not a.seguir:
                ult_t, avisado = e["t"], False
                salida = []
                if a.imagen:
                    img = cv2.imread(str(pathlib.Path(a.estado) / "miniatura.jpg"))
                    if img is not None:
                        cols, filas = shutil.get_terminal_size((80, 24))
                        salida.append(a_texto(img, a.ancho or cols, max(4, filas - 3), a.modo))
                salida.append(linea(e))
                if a.seguir and a.imagen:
                    sys.stdout.write("\x1b[H\x1b[J")  # volver arriba y limpiar: no se desplaza
                print("\n".join(salida), flush=True)
            elif a.seguir and not avisado and time.time() - e["t"] > 3 * e.get("cada", 5):
                avisado = True  # sin datos nuevos: avisar una sola vez que el contador se detuvo
                print(linea(e), flush=True)
            if not a.seguir:
                break
            time.sleep(a.seguir)
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
