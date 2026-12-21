# Interrupción del conteo del 21 de diciembre de 2026

Todas las horas están en UTC, según el reloj de la Orange Pi. La prueba usaba una cámara FaceCam 1000X con un video en reproducción. La causa del fallo sigue abierta.

## Cronología

| Fecha y hora | Evidencia |
|---|---|
| 18 dic. 17:54:15 | Inicio del conteo registrado en la tabla `reinicios`. |
| 20 dic. | 17 766 detecciones. La mayor separación entre eventos fue de 27 s. Ningún JPEG vacío del día. |
| 21 dic. 10:30 | 13 detecciones en ese minuto. |
| 21 dic. 10:31:06 | Última imagen legible, evento 66154. |
| 21 dic. 10:31:10 | Primer archivo de 0 bytes, evento 66155. Los diez últimos archivos están vacíos. |
| 21 dic. 10:31:42 | Último conteo en SQLite, evento 66164, entrada de un auto. |
| 21 dic. 10:31:44 | Último nombre de archivo de captura, evento 66164. |
| 21 dic. 14:10:24 y 14:37:57 | Nuevos inicios de la aplicación. |

**Funcionamiento continuo estimado de la aplicación: 64 h 37 min 27 s** desde el inicio hasta el último conteo, sin otro inicio registrado entre ambos. La última imagen válida y el último conteo están separados por 36 s. Se desconoce el instante exacto del bloqueo y cuánto tiempo llevaba reproduciéndose el video.

## Capturas conservadas

Copias de `pruebas/capturas_conteo/` incluidas en esta carpeta de documentación porque Git ignora los originales. Las dos imágenes muestran vehículos distintos.

### Penúltima válida · 10:31:03 · 39 870 bytes

![Vehículo oscuro, evento 66153](docs/incidente-2026-12-21/20261221_103103_641730_66153.jpg)

### Última válida · 10:31:06 · 113 149 bytes

![Vehículo blanco, evento 66154](docs/incidente-2026-12-21/20261221_103106_393614_66154.jpg)

### Último archivo · 10:31:44 · 0 bytes

[20261221_103144_073460_66164.jpg](docs/incidente-2026-12-21/20261221_103144_073460_66164.jpg) se conserva vacío como evidencia. No contiene una imagen que pueda mostrarse.

## Temperaturas y diagnóstico

Lectura de `/sys/class/thermal` del 21 de diciembre a las **14:46:55 UTC**, después del reinicio.

| Sensor | °C |
|---|---:|
| CPU B | 72,6 |
| CPU L | 71,4 |
| DDR | 65,9 |
| NPU | 64,0 |
| GPU | 67,4 |

En ambas zonas de CPU hay umbrales pasivos de 55 y 90 °C y uno crítico de 110 °C. El panel consulta la temperatura al momento. No se recuperaron muestras de las 10:31. El diario conservado del arranque anterior termina a las 00:10:36 del día 21. No se puede confirmar ni descartar sobrecalentamiento.

- El 20 de diciembre se registraron 56 avisos de espera agotada de DMA durante ajustes de controladores MMC. 13 correspondieron a `4020000.sdmmc`, asociado a la microSD del sistema. El conteo continuó después de esos avisos. Revisar si coinciden con errores de escritura en una próxima prueba.
- Al revisar quedaban 3,7 GB libres (87 % ocupado). SQLite devolvió `ok` en `PRAGMA quick_check`. Los archivos vacíos son compatibles con escrituras pendientes perdidas al interrumpirse el sistema. Por sí solos no identifican la causa ni demuestran que la cámara dejara de entregar cuadros a las 10:31:10.
- Fuentes locales para contrastar los tiempos: `pruebas/conteo.db`, `pruebas/conteo.log`, `pruebas/csv/conteo_2026-12-21.csv` y el diario del kernel.

## Propuesta para la próxima prueba (sin implementar)

1. **Medir cada 30 s** con un proceso independiente. Guardar hora UTC, tiempo desde el arranque, temperaturas actuales y máximas del intervalo, frecuencia de CPU, RAM disponible, memoria del proceso, espacio libre, FPS y antigüedad del último cuadro recibido y procesado. Si el reproductor es local, registrar también el avance de su posición.
2. **Conservar evidencia** en un registro rotativo con sincronización periódica y, si es posible, una copia remota. Registrar errores USB, MMC, sistema de archivos, memoria y eventos térmicos. Comprobar alimentación bajo carga y refrigeración durante una prueba de al menos 72 h.
3. **Verificar las capturas** al guardar. Escribir a un temporal, comprobar el resultado y el tamaño, sincronizar y renombrar antes de asociar la ruta al evento. Registrar duración y errores de escritura. Si falla el almacenamiento, alertar y evitar reinicios en bucle.
4. **Supervisar el proceso**. En `control_patente/video.py` ya existe un límite predeterminado de 6 s sin cuadros y `scripts/autoinicio_conteo.sh` reabre el programa tras una salida con error. Añadir un watchdog externo que detecte si el proceso sigue vivo pero deja de procesar cuadros durante 30 s. No usar la ausencia de vehículos como señal de fallo.
5. **Recuperar por etapas**. Guardar el diagnóstico, reiniciar solo el conteo y verificar que vuelvan los cuadros. Limitar a tres intentos en diez minutos y alertar si persiste. Para un bloqueo total, evaluar un watchdog de hardware compatible con la placa, probarlo de forma controlada y registrar la causa del reinicio al arrancar. Respetar el cierre manual.
