# SPDX-License-Identifier: GPL-3.0-only
"""Comparar detectores con webcam en vivo y conservar una carpeta por sesión."""
import argparse
import os
from datetime import datetime
from pathlib import Path
import subprocess
import sys

RAIZ = Path(__file__).resolve().parents[1]


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("modelo", choices=["yolov8n", "yolo11n", "yolo26n", "npu"])
    ap.add_argument("--camara", type=int, default=0)
    ap.add_argument("--gpu", action="store_true", help="OpenCL experimental")
    ap.add_argument("--npu", action="store_true", help="usar el cuerpo .nb y post.onnx para el A733")
    ap.add_argument("--sin-fotos", action="store_true")
    ap.add_argument("--solo-autos", action="store_true")
    ap.add_argument("--headless", action="store_true")
    ap.add_argument("--banda-px", type=int, default=10)
    ap.add_argument("--video", type=Path, help="repetir un archivo en lugar de la webcam")
    a = ap.parse_args()
    if a.gpu and (a.npu or a.modelo == "npu"):
        ap.error("Elige solo GPU o NPU")
    modelo = (Path("/opt/yolov5/model/yolov5.nb") if a.modelo == "npu"
              else RAIZ / "modelos" / (a.modelo + ".onnx"))
    post = None
    if a.npu and a.modelo != "npu":
        carpeta = RAIZ / "modelos" / "npu" / a.modelo
        modelo = carpeta / (a.modelo + ".nb")
        post = carpeta / "post.onnx"
        if not post.is_file():
            ap.error(f"No se encontró {post}")
    if not modelo.is_file():
        ap.error(f"No se encontró {modelo}")
    base = RAIZ / "pruebas" / "webcam"
    sesion = base / f"{datetime.now():%Y%m%d_%H%M%S_%f}_{modelo.stem}_{modelo.suffix[1:]}"
    sesion.mkdir(parents=True)
    fuente = str(a.video.resolve()) if a.video else str(a.camara)
    cmd = [sys.executable, "-u", "-m", "control_patente.conteo",
           "--fuente", fuente, "--modelo", str(modelo),
           "--banda-px", str(a.banda_px), "--config", str(base / f"linea_{a.camara}.json"),
           "--db", str(sesion / "conteo.db"), "--csv", str(sesion / "csv"),
           "--metricas", str(sesion / "metricas.json"), "--estado", "",
           "--headless" if a.headless else "--ventana"]
    if not a.sin_fotos:
        cmd.extend(["--capturas", str(sesion / "fotos")])
    if a.solo_autos:
        cmd.append("--solo-autos")
    if post:
        cmd.extend(["--postproceso", str(post)])
    if a.gpu:
        cmd.append("--gpu")
    print(f"{a.modelo} | {fuente} | {sesion}", flush=True)
    if os.name == "posix":
        os.chdir(RAIZ)
        os.execv(sys.executable, cmd)
    try:
        return subprocess.call(cmd, cwd=RAIZ)
    except KeyboardInterrupt:
        return 130


if __name__ == "__main__":
    sys.exit(main())
