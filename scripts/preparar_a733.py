# SPDX-License-Identifier: GPL-3.0-only
"""Separa las seis salidas de detección y prepara un directorio para el SDK de Allwinner."""
import argparse
import re
from pathlib import Path

import cv2
import numpy as np
import onnx
import onnxruntime as ort


def separar(ruta, raiz):
    original = onnx.shape_inference.infer_shapes(onnx.load(ruta))
    g = original.graph
    cortes = [v.name for v in g.value_info
              if re.fullmatch(r"/model\.\d+/cv[23]\.[012]/cv[23]\.[012]\.2/Conv_output_0", v.name)]
    if len(cortes) != 6 or [d.dim_value for d in g.input[0].type.tensor_type.shape.dim] != [1, 3, 384, 640]:
        raise ValueError("Se esperaba un modelo de scripts/exportar_yolo.py con seis convoluciones de salida")
    extractor = onnx.utils.Extractor(original)
    cuerpo = extractor.extract_model(["images"], cortes)
    cabeza = extractor.extract_model(cortes, ["output0"])
    # Nombres simples para la línea de órdenes de Pegasus.
    nombres = {nombre: f"salida{i}" for i, nombre in enumerate(cortes)}
    for parte in (cuerpo, cabeza):
        for tensor in [*parte.graph.input, *parte.graph.output, *parte.graph.value_info]:
            tensor.name = nombres.get(tensor.name, tensor.name)
        for nodo in parte.graph.node:
            for lista in (nodo.input, nodo.output):
                for i, nombre in enumerate(lista):
                    if nombre in nombres:
                        lista[i] = nombres[nombre]
        onnx.checker.check_model(parte, full_check=True)

    opciones = ort.SessionOptions()
    opciones.intra_op_num_threads = 2

    def sesion(red):
        return ort.InferenceSession(red.SerializeToString(), opciones, providers=["CPUExecutionProvider"])

    x = np.random.default_rng(7).random((1, 3, 384, 640), dtype=np.float32)
    esperado = sesion(original).run(None, {"images": x})[0]
    tensores = sesion(cuerpo).run(None, {"images": x})
    resultado = sesion(cabeza).run(None, dict(zip(nombres.values(), tensores)))[0]
    np.testing.assert_allclose(resultado, esperado, rtol=1e-4, atol=1e-4)

    nombre = ruta.stem
    if not re.fullmatch(r"[A-Za-z0-9_-]+", nombre):
        raise ValueError("Usa un nombre de modelo simple para Pegasus")
    carpeta = raiz / nombre
    carpeta.mkdir(parents=True, exist_ok=False)
    onnx.save(cuerpo, carpeta / ruta.name)
    onnx.save(cabeza, carpeta / "post.onnx")
    opciones = "--inputs images --input-size-list '3,384,640' --outputs '" + " ".join(nombres.values()) + "'"
    (carpeta / "inputs_outputs.txt").write_text(opciones + "\n", encoding="ascii", newline="\n")
    (carpeta / "channel_mean_value.txt").write_bytes(b"0 0 0 0.00392156862745\n")
    return carpeta


def calibracion(carpeta, videos, por_video=32):
    imagenes = carpeta / "images"
    imagenes.mkdir()
    lista = []
    for video in videos:
        cap = cv2.VideoCapture(str(video))
        try:
            n = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
            if not cap.isOpened() or n < 1:
                raise ValueError(f"No se pudo leer {video}")
            indices = set(np.linspace(0, n - 1, min(por_video, n), dtype=int))
            for i in range(n):
                if not cap.grab():
                    raise ValueError(f"Video incompleto en el cuadro {i} de {video}")
                if i not in indices:
                    continue
                ok, img = cap.retrieve()
                if not ok:
                    raise ValueError(f"No se pudo decodificar {video} en {i}")
                h, w = img.shape[:2]
                escala = min(640 / w, 384 / h)
                nw, nh = round(w * escala), round(h * escala)
                x, y = (640 - nw) // 2, (384 - nh) // 2
                lienzo = np.full((384, 640, 3), 114, np.uint8)
                lienzo[y:y + nh, x:x + nw] = cv2.resize(img, (nw, nh))
                archivo = imagenes / f"{len(lista):04d}.png"
                if not cv2.imwrite(str(archivo), lienzo):
                    raise OSError(archivo)
                lista.append(f"images/{archivo.name}\n")
        finally:
            cap.release()
    (carpeta / "dataset.txt").write_bytes("".join(lista).encode("ascii"))


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("onnx", type=Path)
    ap.add_argument("--salida", type=Path, default=Path("pruebas/a733"))
    ap.add_argument("--calibrar", type=Path, nargs="+", required=True, help="videos locales distintos al de evaluación")
    args = ap.parse_args()
    destino = separar(args.onnx, args.salida)
    calibracion(destino, args.calibrar)
    print(f"División ONNX verificada. Archivos locales para Pegasus en {destino}")
