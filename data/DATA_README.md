# Datos

## Procedencia

`data/cl_plates/` contiene 25 fotos de patentes chilenas descargadas de Wikimedia Commons con `scripts/download_commons.py`, usadas solo para pruebas. Cada una conserva su licencia original (ver [cl_plates/CREDITS.md](cl_plates/CREDITS.md)); **no** están bajo la licencia del proyecto.

## Material de prueba para Orange Pi

En [video_calle](video_calle/) se publicaron cinco videos de prueba. Los archivos nuevos de esa carpeta siguen excluidos por defecto.

Descarga el [AI SDK para A733](https://github.com/AleReb/control_patente/releases/download/ai-sdk-a733/ai-sdk-a733.zip) y extrae el ZIP en `data/NPU Sample Program/`. Incluye el árbol de trabajo del proveedor sin su directorio Git interno. Los modelos ya compilados en `modelos/` se pueden probar sin descargar el SDK.

SHA-256 del ZIP: `f630e3c9f59678470f4a16a7dac09cd624f1477027c2f529ac3ae7b748e9c107`.

## Datos generados por el sistema – no se publican

El sistema en operación genera registros de eventos (patente, fecha/hora, dirección entrada/salida y eventualmente imágenes). **Una patente asociada a lugar y hora puede constituir un dato personal**, porque permite identificar indirectamente a una persona.

Por eso, y de acuerdo con la propuesta C+ ("datos que no deben liberarse automáticamente"):

- las bases de datos de eventos (`*.db`), capturas y videos **no se suben** a este repositorio (ver `.gitignore`);
- cualquier publicación futura de datos derivados debe pasar por una evaluación previa de protección de datos y, si procede, anonimización;
- si en el futuro se publica una base de datos abierta (por ejemplo, conteos agregados y anónimos), se hará bajo **ODbL-1.0**, con su propio aviso de uso y archivo de procedencia.
