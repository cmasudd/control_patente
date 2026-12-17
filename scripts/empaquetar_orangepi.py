"""Genera el paquete de pruebas sin datos de camara ni SDK."""
from pathlib import Path
from zipfile import ZipFile, ZIP_DEFLATED

ROOT = Path(__file__).resolve().parents[1]
MODELS = ("yolov8n", "yolo11n", "yolo26n")


def archivos():
    yield from ("validar_webcam.py", "README.md", "LICENSE", "AUTHORS.md", "THIRD_PARTY_NOTICES.md",
                "docs/flujo_a733.md", "requirements-webcam.txt", "comparar.sh",
                "original.sh", "modelos/LICENSE", "modelos/SHA256SUMS")
    for script in ("probar_webcam", "comparar_hardware", "verificar_nb",
                   "exportar_yolo", "preparar_a733"):
        yield f"scripts/{script}.py"
    yield "scripts/compilar_a733.sh"
    for modulo in ("__init__", "chile", "conteo", "estado", "exportar", "linea",
                   "npu", "terminal", "video", "vehiculos", "vehiculos_onnx", "leer_pendientes"):
        yield f"control_patente/{modulo}.py"
    for name in MODELS:
        for suffix in ("", "_cpu", "_gpu"):
            yield name + suffix + ".sh"
        yield f"modelos/{name}.onnx"
        for file in (name + ".nb", "post.onnx", "SHA256SUMS", "nbinfo.txt"):
            yield f"modelos/npu/{name}/{file}"


if __name__ == "__main__":
    destino = ROOT / "pruebas/OrangePi_Repo.zip"
    destino.parent.mkdir(exist_ok=True)
    with ZipFile(destino, "w", ZIP_DEFLATED) as z:
        for name in archivos():
            data = (ROOT / name).read_bytes()
            if name.endswith(".sh"):
                data = data.replace(b"\r\n", b"\n")
            z.writestr(name, data)
    print(destino)
