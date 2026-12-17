# Conteo en la Orange Pi Zero 3W

El objetivo es contar cruces por sentido incluso cuando la patente es ilegible. La [Zero 3W con A733](https://github.com/armbian/build/blob/main/config/boards/orangepizero3w.conf) comparte el destino de NPU de la Orange Pi 4 Pro. Comprobar que la imagen Linux tenga `/dev/vipcore`, `libNBGlinker.so` y el modelo de la demo. Conservar el `.nb` original durante las pruebas.

## Prueba con el detector que ya está instalado

Desde la raíz del proyecto, con el entorno virtual activo y sin otro proceso usando la NPU, ejecutar en la placa

```bash
mkdir -p pruebas
python -m control_patente.conteo --fuente "$VIDEO" --headless \
  --linea '0.45,0.20,0.45,0.75:-' --banda-px 10 --estado '' \
  --db pruebas/base.db --metricas pruebas/base.json --capturas pruebas/fotos
```

Definir `VIDEO` con el archivo local. Para una webcam usar `--fuente 0`. Esta línea vertical cuenta hacia la derecha como ENTRA y hacia la izquierda como SALE. Usar `:+` para invertirla o dibujarla sobre la calle con el mouse. Las direcciones físicas dependen del encuadre. La línea y el sentido se guardan en el JSON existente al editarlos en la ventana. El ancho de banda se pasa por argumento.

Probar también `--letterbox-v5` para conservar proporciones como en la demo, con otra base de datos y otro archivo de métricas. Para medir solo el conteo, omitir `--capturas` y `--patentes`. Para restringir el conteo a autos, añadir `--solo-autos`. El detector puede confundir camionetas con camiones.

La mediana y el percentil 95 del detector excluyen los primeros cinco cuadros en videos largos. Los FPS totales incluyen la lectura de video y el cierre de la cola de fotos. Los archivos se procesan completos. En vivo se usa el cuadro más reciente, por lo que también hay que comprobar si se pierden vehículos rápidos.

## Revisión del 15 de diciembre de 2026

Se procesaron 5.121 cuadros de cinco clips de 960×540 con YOLO26n en CPU. Se reutilizaron sus detecciones para probar la geometría, el seguimiento y la grabación de fotos. La revisión visual se hizo muestreando los videos. La línea de arriba y la banda de 10 px se ajustaron sobre estos clips. Los resultados corresponden a esa configuración.

| Clip por hora del archivo | Hacia la derecha | Hacia la izquierda | Fotos |
|---|---:|---:|---:|
| 2.24.18 | 3 | 0 | 3 |
| 2.24.21 | 2 | 0 | 2 |
| 2.24.47 | 5 | 0 | 5 |
| 2.24.48 | 0 | 15 | 15 |
| 2.24.56 | 0 | 5 | 5 |
| Total | 10 | 20 | 30 |

El clasificador asignó 27 cruces a autos, 2 a buses y 1 a camión. En el cuarto clip una línea en el centro coincidía con un auto estacionado. Al pasar un vehículo por delante cambiaba el centro de su caja. Desplazar la línea y consolidar cajas casi idénticas de distintas clases corrigió conteos adicionales. Un vehículo que desaparece y recibe otro identificador aún puede volver a contarse.

En una comparación inicial del tercer video con línea al 50 % del ancho, los cuatro modelos registraron los cinco cruces esperados. Los tres modelos nuevos se probaron secuencialmente en el mismo PC, con dos hilos de ONNX Runtime, a 640×384 y con OCR en segundo plano.

| Detector | Mediana por cuadro | Percentil 95 |
|---|---:|---:|
| YOLOv8n | 37,68 ms | 48,89 ms |
| YOLO11n | 42,82 ms | 57,53 ms |
| YOLO26n | 30,42 ms | 46,73 ms |

La referencia YOLOv5s del SDK funcionó tanto estirando el cuadro como conservando proporciones. Se ejecutó a 640×640 con otras pruebas simultáneas, por lo que se excluyó su tiempo de la comparación. Ninguna cifra de esta tabla mide la NPU.

## Candidatos y compilación

Probar **YOLOv8n primero en Acuity**. El cuerpo exportado evita las operaciones MatMul de atención que sí aparecen en YOLO11n y YOLO26n. **YOLO26n** fue el más rápido de los tres en este PC y es el segundo candidato para la placa. Ver las arquitecturas de [Ultralytics](https://docs.ultralytics.com/guides/yolo-architecture) y [YOLO26](https://docs.ultralytics.com/models/yolo26). Mantener el detector de la imagen del sistema hasta validar la velocidad y los errores por dirección en la placa.

### PC

Para comparar sin convertir, usar `--modelo` con `data/NPU Sample Program/ai-sdk/ai-sdk/models/yolov5s-sim/yolov5s-sim.onnx` o con un ONNX completo exportado abajo. Se usan los tres tensores de la demo del SDK en las escalas 80, 40 y 20.

En un entorno de exportación separado, instalar `ultralytics==8.4.239`, `onnx==1.23.2`, `onnxruntime` y OpenCV. Guardar los pesos de detección COCO de la [versión oficial](https://github.com/ultralytics/assets/releases/tag/v8.4.0) en `pruebas/`. Usar solo pesos de confianza.

```bash
python scripts/exportar_yolo.py pruebas/yolov8n.pt pruebas/yolo11n.pt pruebas/yolo26n.pt
python scripts/preparar_a733.py pruebas/yolov8n.onnx --calibrar "$CAL1" "$CAL2" "$CAL3" "$CAL4"
python -m control_patente.conteo --fuente "$VIDEO" --headless --estado '' \
  --modelo pruebas/a733/yolov8n/yolov8n.onnx --postproceso pruebas/a733/yolov8n/post.onnx \
  --linea '0.45,0.20,0.45,0.75:-' --banda-px 10 --db pruebas/v8.db --metricas pruebas/v8.json
```

Definir `CAL1` a `CAL4` con otros videos de calibración. El script verifica la división numérica en FP32 con una entrada de prueba, extrae 32 cuadros por video para calibrar y crea los archivos de entrada del SDK. Cada directorio de salida debe ser nuevo. Las fotos, videos, modelos intermedios y bases son locales. En esta prueba se reservó el tercer clip para comparar, dejando los otros cuatro como material de calibración. Para validar un futuro modelo cuantizado hacen falta videos independientes.

### Binarios para la Zero 3W

Se compiló cada cuerpo con Acuity 6.30.22, destino VIP9000 del A733, cuantización asimétrica uint8 y 128 cuadros de calibración. La placa ejecuta el cuerpo en la NPU y la decodificación de sus seis salidas en CPU mediante ONNX Runtime. Cada modelo requiere su propio par de archivos en `modelos/npu/NOMBRE/`, con `NOMBRE.nb` y `post.onnx`. Mantener ambos juntos.

En la placa, desde el directorio del paquete, cerrar el contador anterior para liberar la cámara. Con el entorno virtual del contador activo, ejecutar un modelo por vez.

```bash
python scripts/probar_webcam.py yolov8n --npu
python scripts/probar_webcam.py yolo11n --npu
python scripts/probar_webcam.py yolo26n --npu
python scripts/probar_webcam.py npu
```

El último comando usa el detector original de la imagen del sistema. Agregar `--sin-fotos` para medir solo flujo o `--video ruta.mp4` para comparar con el mismo tráfico. Las pruebas de rendimiento anteriores corresponden a ONNX en PC. Falta comprobar la precisión cuantizada y los tiempos en la placa.

### Linux x86 con Acuity

La [carpeta del fabricante](https://drive.google.com/drive/folders/1P7v8hXtn9t2mTYoCv5b7DQjYMcwo1qMS) contiene el SDK de ejemplo. Su archivo `machinfo/a733/config.mk` selecciona v3 y `scripts/pegasus_setup.sh` fija `VIP9000NANODI_PLUS_PID0X1000003B`. La herramienta de conversión requiere además Pegasus, acuitylib y el entorno VIV_SDK. Ver [flujo de referencia para A733](https://doc.kickpi.com/products/linux_customization/linux_npu/).

Dentro del entorno del fabricante, con `ACUITY_PATH` y `VIV_SDK` definidos y el proyecto montado en `/workspace`, ejecutar

```bash
cd /workspace
bash scripts/compilar_a733.sh
python3 scripts/verificar_nb.py pruebas/npu/*/*.nb
```

El script usa una copia temporal y pasa explícitamente el número de imágenes a Pegasus. El script original del SDK usaba una sola iteración. El verificador llama a `nbinfo` para comprobar el destino, la entrada y las seis salidas. Esta verificación estática no mide la precisión del conteo.

La recompilacion escribe en `pruebas/npu/`. Para actualizar los modelos incluidos, copiar cada directorio verificado completo a `modelos/npu/`.
