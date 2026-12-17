# SPDX-License-Identifier: GPL-3.0-only
"""Intenta leer fotos de cruces ya guardados sin crear ni modificar los conteos."""
import argparse
from pathlib import Path
import sqlite3

import cv2
import numpy as np

from .chile import corregir
from .exportar import csv_del_dia


def crear_lector(lado):
    from fast_alpr import ALPR
    return ALPR(detector_model=f"yolo-v9-t-{lado}-license-plate-end2end", ocr_model="cct-xs-v1-global-model")


def leer(alpr, imagen, conf_min=0.8):
    mejor = (None, 0.0)
    for r in alpr.predict(imagen):
        if r.ocr and r.ocr.text:
            conf = float(np.mean(r.ocr.confidence))
            pat = corregir(r.ocr.text)[0] if conf >= conf_min else None
            if pat and conf > mejor[1]:
                mejor = pat, conf
    return mejor


def procesar(db, lado=384, csv=""):
    pendientes = db.execute("""SELECT id, captura, ts FROM conteos
        WHERE patente IS NULL AND captura IS NOT NULL AND captura != '' ORDER BY id""").fetchall()
    if not pendientes:
        return 0, 0
    alpr = crear_lector(lado)
    fechas = set()
    aceptadas = 0
    for fila, ruta, ts in pendientes:
        imagen = cv2.imread(ruta)
        if imagen is None:
            continue
        pat, _ = leer(alpr, imagen)
        if pat:
            with db:
                cur = db.execute("UPDATE conteos SET patente=? WHERE id=? AND patente IS NULL", (pat, fila))
            if cur.rowcount:
                fechas.add(ts[:10])
                aceptadas += 1
    if csv:
        for fecha in fechas:
            csv_del_dia(db, csv, fecha)
    return len(pendientes), aceptadas


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--db", default="pruebas/conteo.db", type=Path)
    ap.add_argument("--csv", default="", help="actualizar los CSV diarios afectados")
    ap.add_argument("--lado-patente", type=int, choices=(256, 384), default=384)
    a = ap.parse_args()
    if not a.db.is_file():
        ap.error(f"No existe {a.db}")
    conexion = sqlite3.connect(a.db)
    try:
        total, ok = procesar(conexion, a.lado_patente, a.csv)
        print(f"{total} fotos pendientes, {ok} lecturas aceptadas, {total - ok} sin resolver")
    finally:
        conexion.close()
