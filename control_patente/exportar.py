# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 Centro C+ - Universidad del Desarrollo y autores (ver AUTHORS.md)
"""Exporta los conteos guardados en la base SQLite a CSV (se abre directo en Excel/LibreOffice).

Ejemplos:
  python -m control_patente.exportar --db pruebas/conteo.db                       # todo -> conteo.csv
  python -m control_patente.exportar --db pruebas/conteo.db --desde 2026-12-01 --hasta 2026-12-14 \\
         --salida diciembre.csv
  python -m control_patente.exportar --db pruebas/conteo.db --resumen             # totales por día
"""
import argparse
import csv
import datetime as dt
import os
import pathlib
import sqlite3

TIPOS = ("auto", "moto", "bus", "camion")
COLUMNAS = ["fecha", "hora", "direccion", "clase", "vehiculo_id", "patente", "captura"]


def _filas(db, desde=None, hasta=None):
    """desde/hasta: 'AAAA-MM-DD' inclusive (o None)."""
    sql, args = "SELECT ts, direccion, clase, vehiculo_id, patente, captura FROM conteos WHERE 1=1", []
    if desde:
        sql += " AND ts >= ?"
        args.append(desde)
    if hasta:
        sql += " AND ts < ?"
        args.append((dt.date.fromisoformat(hasta) + dt.timedelta(days=1)).isoformat())
    for ts, direccion, clase, vid, patente, captura in db.execute(sql + " ORDER BY ts, id", args):
        fecha, _, hora = ts.partition("T")
        yield [fecha, hora, direccion, clase or "", vid, patente or "", captura or ""]


def escribir_csv(db, salida, desde=None, hasta=None):
    """Escribe el CSV de forma atómica (nunca queda a medio escribir si se corta la luz). Devuelve n.º de filas."""
    salida = pathlib.Path(salida)
    salida.parent.mkdir(parents=True, exist_ok=True)
    tmp = salida.with_suffix(salida.suffix + ".tmp")
    n = 0
    with open(tmp, "w", newline="", encoding="utf-8-sig") as f:  # BOM: Excel muestra bien los acentos
        w = csv.writer(f, delimiter=";")  # ';' porque Excel en español usa ',' como decimal
        w.writerow(COLUMNAS)
        for fila in _filas(db, desde, hasta):
            w.writerow(fila)
            n += 1
    os.replace(tmp, salida)
    return n


def csv_del_dia(db, carpeta, fecha=None):
    """Regenera carpeta/conteo_AAAA-MM-DD.csv con todos los conteos de ese día."""
    fecha = fecha or dt.date.today().isoformat()
    return escribir_csv(db, pathlib.Path(carpeta) / f"conteo_{fecha}.csv", fecha, fecha)


def resumen(db, desde=None, hasta=None):
    dias = {}
    for fecha, _, direccion, clase, *_ in _filas(db, desde, hasta):
        d = dias.setdefault(fecha, {"ENTRA": 0, "SALE": 0, "clases": {c: [0, 0] for c in TIPOS}})
        d[direccion] = d.get(direccion, 0) + 1
        d["clases"].setdefault(clase or "?", [0, 0])[0 if direccion == "ENTRA" else 1] += 1
    return dias


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--db", default="pruebas/conteo.db")
    ap.add_argument("--desde", help="AAAA-MM-DD (inclusive)")
    ap.add_argument("--hasta", help="AAAA-MM-DD (inclusive)")
    ap.add_argument("--salida", default="conteo.csv")
    ap.add_argument("--resumen", action="store_true", help="solo mostrar totales por día")
    a = ap.parse_args()
    if not pathlib.Path(a.db).exists():
        ap.error(f"no existe {a.db}")
    db = sqlite3.connect(f"file:{a.db}?mode=ro", uri=True)
    if a.resumen:
        print(f"{'fecha':<12}{'entran':>8}{'salen':>8}" + "".join(f"{c:>10}" for c in TIPOS) + "   (tipo: entran/salen)")
        for fecha, d in sorted(resumen(db, a.desde, a.hasta).items()):
            print(f"{fecha:<12}{d['ENTRA']:>8}{d['SALE']:>8}"
                  + "".join(f"{f'{e}/{s}':>10}" for e, s in d["clases"].values()))
    else:
        n = escribir_csv(db, a.salida, a.desde, a.hasta)
        print(f"{n} conteos -> {a.salida}")


if __name__ == "__main__":
    main()
