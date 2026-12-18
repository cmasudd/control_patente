# Changelog

## [Sin publicar]

### Añadido
- Página web: los administradores descargan en CSV un rango de días o todo el histórico, y borran rangos de días; `nube.py` respeta esas marcas de borrado y no vuelve a subir lo borrado.
- Página web en Firebase Hosting (`web/`, https://vehiculo-ai.web.app) con inicio de sesión, administración de usuarios (lector/administrador) y totales por cámara y día; reglas de acceso en `database.rules.json`. Todo dentro del plan Spark.
- `control_patente/nube.py` y el servicio `nube-conteo`: suben a Firebase Realtime Database los totales diarios por tipo de vehículo (sin patentes ni video), con reglas de acceso en `docs/firebase/reglas.json`.
- Conteo separado por tipo de vehículo (auto, moto, bus, camión) en el marcador de la pantalla, los paneles web privado y público, el resumen remoto (`estado`), el log, las métricas y `exportar --resumen`.
- El escritorio no se oscurece ni se apaga mientras el conteo está abierto (repite `xset -dpms` cada 30 s y lo devuelve al cerrar).
- `control_patente/video.py`: webcam/RTSP/archivo → movimiento → detector+OCR → seguimiento → votación → cruce de línea (ENTRA/SALE) o modo alternado → SQLite + recortes.
- `scripts/video_sintetico.py`: video de prueba (auto que entra y sale).
- `control_patente/conteo.py`: conteo de vehículos (auto/moto/bus/camión) que entran y salen por cruce de línea, con YOLOv5 en la NPU (~43 ms/cuadro) y lectura de patente opcional en segundo plano.
- Línea de conteo editable con el mouse (cualquier ángulo), botón INVERTIR y guardado en `config_linea.json` (`control_patente/linea.py`).
- Botón REINICIAR (tecla `r`); el marcador parte en 0 en cada inicio y los reinicios quedan en la tabla `reinicios`.
- El conteo abre siempre en pantalla completa (`--ventana` para ventana normal) y la reajusta al conectar o desconectar un monitor HDMI/DP.
- Autoinicio al encender: `scripts/instalar_autoinicio.sh` + `scripts/autoinicio_conteo.sh` (reabre el conteo si se cae).
- Resultados en CSV: `--csv CARPETA` mantiene un `conteo_AAAA-MM-DD.csv` por día (lo usa `iniciar_conteo.sh` en `pruebas/csv/`), y `python -m control_patente.exportar` exporta cualquier rango o muestra totales por día.
- Monitor HDMI enchufable: servicio `hotplug-hdmi` (`scripts/hotplug_hdmi.sh`, `scripts/instalar_hotplug_hdmi.sh`) que reinicia la sesión gráfica al conectar o desconectar el monitor, para pasar entre el HDMI y el escritorio virtual del LCD Waveshare 3,5".
- `scripts/mirror_lcd.py`: copia del escritorio al LCD 3,5" que muestra el puntero del mouse, convierte a RGB565 ~15 veces más rápido y no reescribe cuadros iguales (CPU del espejo de ~53 % a ~34 % de un núcleo con HDMI de 1440×900). Lo instala `scripts/instalar_autoinicio.sh`.
- Reparto de la CPU: el conteo corre en los núcleos A76 (6 y 7) y el espejo del LCD en los A55 (0-3), con baja prioridad y a 3 cuadros/s (~23 % de un núcleo lento).
- Chequeo remoto liviano: el conteo escribe un resumen y una miniatura en `/dev/shm/control_patente/` (`--estado`, `--estado-cada`) y `python -m control_patente.estado` los muestra por SSH como texto, color o ASCII (~1 KB); `control_patente/terminal.py` dibuja imágenes en la terminal.
- `docs/mejoras_detector.md`: plan para mejorar los detectores YOLO y recompilarlos para la NPU.

### Corregido
- Cerrar la ventana con la X ya no termina con un error de OpenCV (`NULL guiReceiver`).
- `control_patente/npu.py`: acceso a la NPU VIP9000 vía VIPLite con ctypes.
- Probado con webcam Genius FaceCam 1000X (720p MJPG, 30 FPS).

## [0.1.0] – 2026-12-11

### Añadido
- Corrector de formatos de patentes chilenas (`control_patente/chile.py`).
- Script de prueba sobre carpetas de imágenes y benchmarks de detector/OCR.
- 25 imágenes de prueba de Wikimedia Commons con créditos.
- Licencias y avisos según la propuesta de licenciamiento C+ (GPL-3.0-only, CC-BY-SA-4.0).

### Resultados
- 20/20 patentes civiles leídas correctamente en Orange Pi 4 Pro (CPU), ~250 ms/imagen.
