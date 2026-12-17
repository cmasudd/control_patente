# SPDX-License-Identifier: GPL-3.0-only
"""Ejecuta cada configuración por separado sobre el mismo archivo de cámara."""
import argparse
import csv
import json
from datetime import datetime
from pathlib import Path
import subprocess
import sys

RAIZ = Path(__file__).resolve().parents[1]
MODELOS = ("yolov8n", "yolo11n", "yolo26n")


def temperatura():
    try:
        return round(int(Path("/sys/class/thermal/thermal_zone0/temp").read_text()) / 1000, 1)
    except (OSError, ValueError):
        return ""


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("video", type=Path)
    ap.add_argument("--linea", help="por defecto usa la línea guardada de la webcam 0")
    ap.add_argument("--esperado", type=int, nargs=2, metavar=("ENTRAN", "SALEN"))
    ap.add_argument("--banda-px", type=int, default=10)
    ap.add_argument("--solo-autos", action="store_true")
    a = ap.parse_args()
    if not a.video.is_file():
        ap.error("Se necesita un video local de la cámara")
    base = RAIZ / "pruebas"
    destino = base / "comparacion" / datetime.now().strftime("%Y%m%d_%H%M%S_%f")
    destino.mkdir(parents=True)
    return comparar(a, destino)


def comparar(a, destino):
    base = RAIZ / 'pruebas'
    casos = [("original", "npu", Path("/opt/yolov5/model/yolov5.nb"), [])]
    for nombre in MODELOS:
        d = RAIZ / "modelos" / "npu" / nombre
        onnx = RAIZ / "modelos" / (nombre + ".onnx")
        casos.extend([(nombre, "npu", d / (nombre + ".nb"), ["--postproceso", str(d / "post.onnx")]),
                      (nombre, "cpu", onnx, []), (nombre, "opencl", onnx, ["--gpu"])])
    campos = ["modelo", "motor", "estado", "cuadros", "entra", "sale", "error_totales",
              "fps_total", "detector_ms_p50", "detector_ms_p95", "cpu_ms_cuadro",
              "zona0_inicio_C", "zona0_fin_C", "dispositivo_opencl"]
    print(destino, flush=True)
    exitos = 0
    with (destino / "resumen.csv").open("w", encoding="utf-8-sig", newline="") as f:
        csvout = csv.DictWriter(f, campos, delimiter=";")
        csvout.writeheader()
        for nombre, motor, modelo, extra in casos:
            prefijo = destino / f"{nombre}_{motor}"
            salida = prefijo.with_suffix(".json")
            cmd = [sys.executable, "-u", "-m", "control_patente.conteo", "--headless",
                   "--fuente", str(a.video.resolve()), "--modelo", str(modelo), "--estado", "",
                   "--config", str(base / "webcam/linea_0.json"), "--banda-px", str(a.banda_px),
                   "--db", ":memory:", "--metricas", str(salida), *extra]
            if a.linea:
                cmd.extend(["--linea", a.linea])
            if a.solo_autos:
                cmd.append("--solo-autos")
            print(nombre, motor, flush=True)
            fila = dict(modelo=nombre, motor=motor, zona0_inicio_C=temperatura(), estado="sin resultado")
            with prefijo.with_suffix(".log").open("w") as log:
                resultado = subprocess.run(cmd, cwd=RAIZ, stdout=log, stderr=log)
            fila["zona0_fin_C"] = temperatura()
            if resultado.returncode == 0 and salida.exists():
                datos = json.loads(salida.read_text())
                fila.update({k: datos[k] for k in campos[3:] if k in datos})
                fila["estado"] = "OpenCL solicitado, posible CPU parcial" if motor == "opencl" else "OK"
                if a.esperado:
                    fila["error_totales"] = abs(datos["entra"] - a.esperado[0]) + abs(datos["sale"] - a.esperado[1])
                exitos += 1
                print(datos["entra"], "entran,", datos["sale"], "salen,", datos["fps_total"], "FPS")
            else:
                print("Sin resultado, revisar", prefijo.with_suffix(".log"))
            csvout.writerow(fila)
            f.flush()
    return 0 if exitos else 1


if __name__ == "__main__":
    sys.exit(main())
