# SPDX-License-Identifier: GPL-3.0-only
"""Graba una muestra, pide el conteo manual y compara los detectores."""
import argparse
import csv
import json
import os
import sys
import time
from datetime import datetime
from pathlib import Path

import cv2
from control_patente.linea import LineaConteo
from scripts import comparar_hardware as banco


def grabar(a, carpeta, linea):
    ruta = carpeta / "calle.avi"
    cam = cv2.VideoCapture(a.camara)
    escritor = None
    n = 0
    punto = None

    def raton(evento, x, y, flags, param):
        nonlocal punto
        pos = (min(1, max(0, x / w)), min(1, max(0, y / h)))
        if evento == cv2.EVENT_LBUTTONDOWN:
            punto = pos
        elif evento == cv2.EVENT_LBUTTONUP and punto and punto != pos and escritor is None:
            linea.p1, linea.p2 = punto, pos
            punto = None

    try:
        if not cam.isOpened():
            raise RuntimeError("No se pudo abrir la webcam. Revise --camara y permisos.")
        while True:
            ok, imagen = cam.read()
            if not ok:
                raise RuntimeError("Se interrumpio la webcam.")
            h, w = imagen.shape[:2]
            if escritor is not None:
                escritor.write(imagen)
                n += 1
                duracion = time.monotonic() - inicio
                if duracion >= a.segundos:
                    break
            if not a.headless:
                vista = imagen.copy()
                linea.dibujar(vista, banda=10)
                texto = (f"REC {duracion:.1f}/{a.segundos}s | F finalizar" if escritor else
                         "Arrastrar linea | I invertir | ESPACIO grabar")
                cv2.putText(vista, texto, (8, 25), 0, .55, (0, 255, 255), 2)
                cv2.imshow("Validar", vista)
                cv2.setMouseCallback("Validar", raton)
                tecla = cv2.waitKey(1) & 255
                if tecla in (27, ord("q")):
                    raise RuntimeError("Prueba cancelada.")
                if escritor and tecla == ord("f"):
                    break
                if escritor is None and tecla == ord("i"):
                    linea.invertir()
                if tecla != 32:
                    continue
            if escritor is None:
                fps = cam.get(cv2.CAP_PROP_FPS)
                escritor = cv2.VideoWriter(str(ruta), cv2.VideoWriter_fourcc(*"MJPG"),
                                           fps if 1 <= fps <= 120 else 25, (w, h))
                if not escritor.isOpened():
                    raise RuntimeError("No se pudo crear el AVI.")
                inicio = time.monotonic()
    finally:
        cam.release()
        if escritor is not None:
            escritor.release()
        if not a.headless:
            cv2.destroyAllWindows()
    return ruta, n, n / max(duracion, .001)


def revisar(video, linea, fps):
    lector = cv2.VideoCapture(str(video))
    marcas = []
    pausa = False
    fin = False
    try:
        ok, imagen = lector.read()
        if not ok:
            raise RuntimeError("No se pudo reproducir el video.")
        while True:
            vista = imagen.copy()
            linea.dibujar(vista, banda=10)
            totales = [marcas.count(k) for k in (101, 115)]
            ayuda = ("FIN: ENTER confirmar | R repetir" if fin else
                     "ESPACIO pausa | R repetir | ESC cancelar")
            for y, texto in [(24, f"E entra {totales[0]} | S sale {totales[1]} | Z deshacer"), (50, ayuda)]:
                cv2.putText(vista, texto, (6, y), 0, .55, (0, 255, 255), 2)
            cv2.imshow("Revision", vista)
            k = cv2.waitKey(40 if pausa or fin else max(1, round(1000 / fps))) & 255
            if k == 27:
                raise RuntimeError("Revision cancelada.")
            if k in (10, 13) and fin:
                return totales
            if k in (ord("e"), ord("s")):
                marcas.append(k)
            elif k == ord("z") and marcas:
                marcas.pop()
            elif k == 32:
                pausa = not pausa
            elif k == ord("r"):
                lector.set(cv2.CAP_PROP_POS_FRAMES, 0)
                marcas.clear()
                pausa = fin = False
            if not pausa and not fin:
                ok, siguiente = lector.read()
                if ok:
                    imagen = siguiente
                else:
                    fin = True
    finally:
        lector.release()
        cv2.destroyAllWindows()


def clasificar(filas, cuadros, objetivo):
    validas = [f for f in filas if f["error_totales"] != "" and int(f["cuadros"]) == cuadros]
    def criterio(f):
        fps = float(f["fps_total"])
        cpu = float(f["cpu_ms_cuadro"])
        return (int(f["error_totales"]), fps < objetivo,
                cpu if fps >= objetivo else -fps, -fps, cpu)
    return sorted(validas, key=criterio)


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--camara", type=int, default=0)
    ap.add_argument("--segundos", type=int, default=30)
    ap.add_argument("--video", type=Path)
    ap.add_argument("--linea", default="v:0.5:derecha")
    ap.add_argument("--headless", action="store_true")
    ap.add_argument("--solo-autos", action="store_true")
    ap.add_argument("--esperado", type=int, nargs=2, metavar=("ENTRAN", "SALEN"))
    ap.add_argument("--fps-objetivo", type=int)
    a = ap.parse_args()
    if a.segundos < 1 or (a.fps_objetivo is not None and a.fps_objetivo < 1):
        ap.error("Duracion y FPS deben ser positivos.")
    if a.esperado and min(a.esperado) < 0:
        ap.error("Los conteos no pueden ser negativos.")
    linea = LineaConteo.desde_texto(a.linea)
    destino = banco.RAIZ / "pruebas/validacion" / datetime.now().strftime("%Y%m%d_%H%M%S_%f")
    destino.mkdir(parents=True)
    print("Sesion:", destino, flush=True)
    if sys.platform.startswith("linux") and not (os.getenv("DISPLAY") or os.getenv("WAYLAND_DISPLAY")):
        a.headless = True
    if a.video:
        video = a.video.resolve()
        escritos = None
    else:
        if a.headless:
            print("Grabando sin ventana. Linea:", a.linea, flush=True)
        video, escritos, fps = grabar(a, destino, linea)
    lector = cv2.VideoCapture(str(video))
    if a.video:
        fps = lector.get(cv2.CAP_PROP_FPS)
    cuadros = 0
    while lector.grab():
        cuadros += 1
    lector.release()
    if cuadros < 2 or (escritos is not None and escritos != cuadros):
        raise RuntimeError("Video vacio o incompleto. Revise la camara y el espacio libre.")
    objetivo = a.fps_objetivo or fps
    if not objetivo > 0:
        ap.error("Indique --fps-objetivo para este video.")
    a.video = video
    a.linea = ",".join(map(str, (*linea.p1, *linea.p2))) + (":+" if linea.sentido == 1 else ":-")
    a.banda_px = 10
    print("Video:", video, "| Linea:", a.linea, "| Objetivo:", round(objetivo, 2), "FPS")
    if a.esperado is None and not a.headless:
        a.esperado = revisar(video, linea, fps if fps > 0 else objetivo)
    while a.esperado is None:
        valores = input("Conteo manual ENTRAN SALEN (ej. 5 3): ").split()
        if len(valores) == 2 and all(v.isdecimal() for v in valores):
            a.esperado = list(map(int, valores))
    datos = dict(vars(a), cuadros=cuadros, fps_muestra=fps, objetivo=objetivo)
    (destino / "sesion.json").write_text(json.dumps(datos, default=str, indent=2))
    banco.comparar(a, destino)
    with (destino / "resumen.csv").open(encoding="utf-8-sig") as f:
        filas = list(csv.DictReader(f, delimiter=";"))
    orden = clasificar(filas, cuadros, objetivo)
    informe = [f"Referencia: {a.esperado} | Objetivo: {objetivo:.2f} FPS | Completas: {len(orden)}/{len(filas)}",
               "Modelo    Motor    Entra Sale Error FPS CPU(ms/cuadro)"]
    for f in orden:
        informe.append("{modelo:9} {motor:8} {entra:5} {sale:4} {error_totales:5} {fps_total:7} {cpu_ms_cuadro}".format(**f))
    if not orden:
        informe.append("Ninguna prueba completa. Revisar los archivos .log.")
    elif not sum(a.esperado) or len(orden) < 2:
        informe.append("Sin recomendacion: hacen falta cruces y dos pruebas completas.")
    else:
        mejor = orden[0]
        informe.append("Mejor en esta muestra: {modelo} / {motor}".format(**mejor))
        if float(mejor["fps_total"]) < objetivo:
            informe.append("La primera opcion no alcanza los FPS objetivo.")
        if not min(a.esperado):
            informe.append("Falta validar ambos sentidos con trafico.")
    informe.append("OpenCL puede usar CPU parcial. El tiempo de CPU no mide consumo electrico.")
    texto = "\n".join(informe)
    (destino / "ranking.txt").write_text(texto, encoding="utf8")
    print(texto, destino, sep="\n")
    return 0 if orden else 1


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (RuntimeError, ValueError, EOFError, cv2.error) as exc:
        sys.exit(f"Error de validacion: {exc}")
