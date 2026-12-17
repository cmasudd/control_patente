# Cómo mejorar los detectores (YOLO) y llevarlos a la NPU

Notas iniciales del 14 de diciembre de 2026. La prioridad actual es el conteo. Ver [resultados, pruebas y preparación para A733](flujo_a733.md).

## Situación actual

El sistema usa dos detectores distintos:

| Detector | Modelo | Dónde corre | Tiempo medido |
|---|---|---|---|
| Vehículos (conteo) | YOLOv5s 640, COCO genérico, el de la demo `/opt/yolov5/model/yolov5.nb` | NPU VIP9000 | ~43 ms/cuadro |
| Patentes (lectura) | `yolo-v9-t-384-license-plate-end2end` de fast-alpr | CPU, ONNX Runtime | ~150 ms/imagen (A76) |

El OCR (`cct-xs-v1-global`) toma ~16 ms en la CPU y no hace falta moverlo.

## La restricción de la NPU

- La NPU solo ejecuta modelos compilados en formato **`.nb`**.
- Ese formato se genera con el **toolkit Acuity** de VeriSilicon/Allwinner, que corre en un **PC x86 con Linux**, no en la Orange Pi.
- Cualquier modelo nuevo, sea YOLOv8, YOLO11 o uno reentrenado, pasa por la misma cadena: **PyTorch → ONNX → Acuity (importar, cuantizar, exportar) → `.nb`**.
- La NPU trabaja en enteros (int8/uint16). Por eso la cuantización necesita imágenes de calibración, y algunas capas se cuantizan mal.

## Opciones, en orden de prioridad

### 1. Llevar el detector de patentes a la NPU (mayor ganancia de velocidad)

Hoy es el cuello de botella: ~150 ms en la CPU contra ~43 ms del detector de vehículos en la NPU.

- Exportar el YOLOv9-t de patentes a ONNX **sin** la parte *end2end*. El NMS queda fuera del modelo y se hace en la CPU con numpy, igual que en `control_patente/vehiculos.py`.
- La entrada debe ser fija: 384×384, lote 1.
- Convertir con Acuity a `.nb` y cargarlo con `control_patente/npu.py`.
- Validar que las cajas en la NPU coincidan con las de ONNX Runtime en la CPU sobre las fotos de `data/cl_plates`.

### 2. Reentrenar con imágenes de la cámara real (mayor ganancia de precisión)

Pesa más que cambiar de versión de YOLO. El modelo actual es genérico (COCO). Uno ajustado al ángulo, la distancia, la luz (día, noche, contraluz) y los vehículos del lugar falla mucho menos.

- Grabar unos días de video en el lugar (`--grabar`) y etiquetar unos cientos de cuadros variados.
- Entrenar con pocas clases (auto, moto, bus, camión) partiendo de pesos preentrenados (*fine-tuning*).
- **Las imágenes del lugar muestran patentes y personas, que son datos personales: no se suben a este repositorio.**

### 3. Cambiar la versión de YOLO

| Modelo | Comentario |
|---|---|
| YOLOv8n / YOLO11n | Precisión parecida a YOLOv5s pero bastante más livianos → más cuadros por segundo. |
| YOLOv8s / YOLO11s | Algo más precisos que YOLOv5s, con un costo similar o un poco mayor. |
| YOLOv12, RT-DETR | Usan atención (*transformers*): suelen correr mal o no convertirse en este tipo de NPU. **Evitar.** |

En YOLOv8/YOLO11 la cabeza final (DFL + decodificación de cajas) se cuantiza mal en int8. Lo habitual es **cortar el modelo antes de esa cabeza** y hacer la decodificación en la CPU, que es un cálculo barato.

## Pasos generales de la conversión (en el PC x86)

1. Exportar a ONNX con entrada fija y opset compatible con la versión de Acuity (ver la documentación del SDK).
2. Simplificar el ONNX (`onnxsim`) y cortar las salidas antes del postproceso.
3. Importar con Acuity (`pegasus import onnx ...`).
4. Cuantizar con 100 a 200 imágenes de calibración representativas de la cámara real (uint8 asimétrico. Si se pierde precisión, probar int16 o cuantización híbrida en las capas finales).
5. Exportar para el VIP9000 del A733 y generar el `.nb`.
6. En la Orange Pi: medir el tiempo y comparar los resultados contra la versión en la CPU antes de reemplazar el modelo en producción.

## Qué medir antes y después de cada cambio

- Tiempo por cuadro (ms) y cuadros por segundo del conteo.
- Vehículos contados contra el conteo manual en un mismo video de prueba.
- Patentes detectadas y leídas correctamente sobre `data/cl_plates` (hoy, 20 de 20 civiles).
- Uso de CPU de los núcleos A76.
