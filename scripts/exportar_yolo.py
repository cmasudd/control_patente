# SPDX-License-Identifier: GPL-3.0-only
"""Exporta modelos COCO opcionales para comparar en CPU antes de considerar Acuity."""
import argparse
from pathlib import Path

import onnx
from ultralytics import YOLO


def exportar(pesos):
    if not pesos.is_file():
        raise FileNotFoundError(pesos)
    modelo = YOLO(str(pesos))
    ruta = modelo.export(format="onnx", imgsz=(384, 640), opset=13, simplify=False,
                         dynamic=False, device="cpu", nms=None)
    red = onnx.load(ruta)
    onnx.checker.check_model(red)
    formas = [[d.dim_value for d in s.type.tensor_type.shape.dim] for s in red.graph.output]
    if formas != [[1, 84, 5040]]:
        raise ValueError(f"Salida incompatible de {ruta}: {formas}. Comprueba la versión de ultralytics")
    print(f"ONNX verificado: {ruta}")


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("pesos", type=Path, nargs="+", help="archivos .pt de detección COCO de fuente confiable")
    for archivo in ap.parse_args().pesos:
        exportar(archivo)
