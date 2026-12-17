# SPDX-License-Identifier: GPL-3.0-only
"""Verifica el destino y los tensores de las redes compiladas sin abrir la cámara."""
import argparse
from pathlib import Path
import re
import subprocess


def verificar(nbinfo, modelo):
    def informe(opcion):
        return subprocess.check_output([nbinfo, opcion, modelo], text=True, errors="replace")

    resumen, entrada, salidas = map(informe, ("-b", "-in", "-out"))
    (modelo.parent / "nbinfo.txt").write_text(resumen + entrada + salidas, encoding="utf-8")
    if not re.search(r"Target:\s+0x1000003b\b", resumen, re.I):
        raise ValueError(f"Destino incompatible con A733 en {modelo}")

    def formas(texto):
        dims = [int(d) for d in re.findall(r"Size of Dim\[\d+\]:\s+(\d+)", texto)]
        return sorted(tuple(dims[i:i+4]) for i in range(0, len(dims), 4))

    if formas(entrada) != [(640, 384, 3, 1)] or "VIP_BUFFER_FORMAT_UINT8" not in entrada:
        raise ValueError(f"Entrada incompatible en {modelo}")
    canales = 4 if modelo.stem == "yolo26n" else 64
    esperadas = sorted((640 // s, 384 // s, c, 1) for s in (8, 16, 32) for c in (canales, 80))
    if formas(salidas) != esperadas:
        raise ValueError(f"Salidas incompatibles en {modelo}: {formas(salidas)}")
    print(f"{modelo.name} compatible con A733, entrada 640x384, seis salidas")


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--nbinfo", default="data/NPU Sample Program/ai-sdk/ai-sdk/tools/nbinfo")
    ap.add_argument("modelos", type=Path, nargs="+")
    args = ap.parse_args()
    for ruta in args.modelos:
        verificar(args.nbinfo, ruta)
