# Avisos de terceros

## Dependencias de software (no incluidas en el repositorio; se instalan con `pip`)

| Paquete | Licencia | Uso |
|---|---|---|
| [fast-alpr](https://github.com/ankandrew/fast-alpr) | MIT | Pipeline detector + OCR |
| [fast-plate-ocr](https://github.com/ankandrew/fast-plate-ocr) | MIT | OCR de patentes |
| [open-image-models](https://github.com/ankandrew/open-image-models) | MIT | Detector de patentes (YOLOv9) |
| [ONNX Runtime](https://github.com/microsoft/onnxruntime) | MIT | Inferencia |
| [OpenCV](https://opencv.org/) (opencv-python-headless) | Apache-2.0 | Procesamiento de imágenes |
| [NumPy](https://numpy.org/) | BSD-3-Clause y otras | Cálculo numérico |

Todas son compatibles con GPL-3.0-only.

## Modelos de flujo incluidos

`modelos/` contiene conversiones ONNX y NPU de [YOLOv8n, YOLO11n y YOLO26n COCO](https://github.com/ultralytics/assets/releases/tag/v8.4.0) de Ultralytics. Consultar [AGPL-3.0](modelos/LICENSE) y [proceso de conversión](docs/flujo_a733.md). El SDK de Allwinner y la demo original se obtienen por separado.

## Modelos de patentes descargados en tiempo de ejecución

- `yolo-v9-t-384-license-plate-end2end`, `yolo-v9-t-256-license-plate-end2end` – proyecto open-image-models (MIT).
- `cct-xs-v1-global-model` – proyecto fast-plate-ocr (MIT).

## Imágenes

- `data/cl_plates/`: fotos de Wikimedia Commons bajo CC BY 3.0/4.0 y CC BY-SA 3.0/4.0. Autor, licencia y fuente de cada archivo en [data/cl_plates/CREDITS.md](data/cl_plates/CREDITS.md). Fueron redimensionadas a 1280 px de ancho, sin otras modificaciones.
- `test_imgs/sample.png`: imagen de prueba del repositorio [fast-alpr](https://github.com/ankandrew/fast-alpr) (MIT).
