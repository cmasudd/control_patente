# control_patente

## Prueba rápida en Orange Pi Zero 3W A733

Desde la raíz, con la imagen que ya ejecuta la demo NPU y una webcam conectada, usar una sesión gráfica para ajustar la línea de conteo.

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements-webcam.txt
.venv/bin/python validar_webcam.py --segundos 30
```

1. Arrastra la línea sobre la calle, pulsa `i` para invertir la flecha de entrada y espacio para grabar. Usa `f` para terminar antes.
2. En la reproducción pulsa `e` por entrada y `s` por salida. Espacio pausa, `z` deshace y `r` reinicia el conteo. Al final confirma con Enter. Añade `--solo-autos` si solo contarás autos.
3. Consulta `pruebas/validacion/<fecha>/ranking.txt` y `resumen.csv`. El video local `calle.avi` se conserva hasta que lo borres. La comparación usa el mismo tramo sin OCR. Ordena por suma de errores absolutos de entradas y salidas. En empate prioriza alcanzar los FPS de captura y luego menos tiempo de CPU por cuadro. Si ninguno de los empatados alcanza el objetivo, prioriza más FPS. Puedes fijar `--fps-objetivo 15`.

Por SSH usa `--headless --linea h:0.5:abajo` e ingresa los totales en la terminal. Con `--video ruta.avi --esperado 12 9` puedes repetir una muestra sin cámara. Para ver solo el detector en vivo ejecuta `bash yolo11n.sh --sin-fotos`.

Para comparar sin clasificación, sustituir la ruta y los totales de ejemplo por las entradas y salidas contadas a mano. La línea horizontal del ejemplo cuenta hacia abajo como entrada.

```bash
bash comparar.sh /ruta/calle.mp4 --linea h:0.5:abajo --esperado 12 9
```

Revisar `pruebas/comparacion/<fecha>/resumen.csv`. Comparar primero el error por sentido y luego el rendimiento y uso de CPU. La demo YOLOv5 requiere `/opt/yolov5/model/yolov5.nb`. Para YOLOv8n, YOLO11n y YOLO26n usar `bash yolov8n.sh` (NPU), `bash yolov8n_cpu.sh` o `bash yolov8n_gpu.sh` (OpenCL), cambiando el nombre según corresponda. La disponibilidad de OpenCL depende de la imagen y de OpenCV.

Los modelos están en `modelos/`. Para trasladar las pruebas sin Git, ejecutar `python3 scripts/empaquetar_orangepi.py` y descomprimir `pruebas/OrangePi_Repo.zip` en la placa. Ver [guía del A733](docs/flujo_a733.md).

Conteo de vehículos y reconocimiento opcional de patentes chilenas en **Orange Pi 4 Pro** y **Zero 3W** (Allwinner A733). El modelo predeterminado es el YOLOv5 de la imagen del sistema. La prueba de la Zero 3W en hardware está pendiente.

Proyecto de Centro C+ – Universidad del Desarrollo. Estado: **prototipo / pruebas (v0.1.0)**.

## Qué hace hoy

- Detecta la patente en una imagen (YOLOv9-tiny) y la lee (OCR fast-plate-ocr).
- Corrige la lectura según los formatos chilenos:

  | Tipo | Formato | Ejemplo |
  |---|---|---|
  | Auto actual (2007+) | `LLLL·NN`, solo consonantes | `GK·SB·78` |
  | Auto antiguo | `LL·NNNN` | `ZD·65·34` |
  | Moto actual | `LLL·NN` | `BJH·61` |
  | Moto antigua | `LL·NNN` | `SD·648` |

## Resultados (2026-12-11, CPU Cortex-A76, `yolo-v9-t-384` + `cct-xs-v1-global`)

- **20/20 patentes civiles correctas** sobre las fotos de `data/cl_plates/`.
- Fallan (esperable): patentes de Carabineros, formato anterior a 1985 y patentes muy pequeñas en la imagen.
- ~250 ms por imagen de 1280 px. El detector toma ~150 ms y el OCR ~16 ms → el siguiente paso es llevar el detector a la NPU.
- Las lecturas con confianza de OCR baja (< 0,8) deben descartarse: el corrector puede "acomodar" una lectura errónea a un formato válido.

## Uso

```bash
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
taskset -c 6,7 .venv/bin/python scripts/test_images.py data/cl_plates   # guarda imágenes anotadas en results/
```

`taskset -c 6,7` usa los 2 núcleos rápidos (Cortex-A76).

## Estructura

```
control_patente/chile.py      validación y corrección de formatos chilenos
scripts/test_images.py        prueba sobre una carpeta de imágenes
scripts/bench.py, split.py    benchmarks de detector / OCR
scripts/download_commons.py   descarga las fotos de prueba
scripts/commons_credits.py    genera los créditos de las fotos
data/cl_plates/               fotos de prueba (Wikimedia Commons) + CREDITS.md
```

## Conteo de vehículos que entran y salen

```bash
.venv/bin/python -m control_patente.conteo --fuente 0            # webcam, pantalla completa
.venv/bin/python -m control_patente.conteo --fuente 0 --ventana  # webcam, ventana normal
.venv/bin/python -m control_patente.conteo --fuente rtsp://... --headless --patentes
```

- Detecta autos, motos, buses y camiones con YOLOv5 en la NPU (~43 ms/cuadro) y los sigue entre cuadros.
- Cuenta una vez por trayectoria. La flecha verde indica ENTRA. Con `--solo-autos` excluye motos, buses y camiones según la clase estimada al cruzar.
- El centro del vehículo debe atravesar el segmento dibujado y salir de la banda de tolerancia (`--banda-px 6` por lado). Coloca los extremos dentro de la calzada y evita los autos estacionados. El ancho de banda se mide en píxeles del video.
- **En la ventana:** arrastra con el mouse para dibujar la línea (cualquier ángulo); el botón **INVERTIR** (o tecla `i`) cambia el sentido de entrada; **REINICIAR** (o tecla `r`) vuelve el marcador a 0 sin borrar datos (queda registrado en la tabla `reinicios`). El marcador parte en 0 en cada inicio. Se guarda en `config_linea.json` y se reutiliza en modo `--headless`.
- Con `--capturas CARPETA` guarda una foto por cruce al terminar el seguimiento. Prefiere la vista completa de mayor área. Si solo hay una vista parcial, usa el cuadro del cruce. El conteo queda registrado incluso sin foto. Con `--patentes` también intenta leer en segundo plano.
- Resultados en la tabla `conteos` de la base SQLite (`--db`) y, con `--csv CARPETA`, un CSV por día.

### Contar ahora y leer después

```bash
scripts/iniciar_conteo.sh --banda-px 10
# Al terminar, si se necesitan las patentes
.venv/bin/python -m control_patente.leer_pendientes --db pruebas/conteo.db --csv pruebas/csv
```

La lectura posterior solo procesa filas con foto y sin patente. Una lectura aceptada actualiza esa fila sin sumar un cruce. Si falla, queda pendiente. Para contar sin guardar imágenes, usa directamente `python -m control_patente.conteo --fuente 0`.

Consulta [las pruebas de flujo y la preparación para la NPU](docs/flujo_a733.md) para reproducir los ensayos en PC o Zero 3W.

### Modo kiosko al encender

En la Orange Pi (escritorio XFCE con inicio de sesión automático):

```bash
scripts/instalar_autoinicio.sh            # instala ~/.config/autostart/conteo_vehiculos.desktop
sudo reboot                               # al volver, el conteo se abre solo con la webcam
scripts/instalar_autoinicio.sh --quitar   # para desactivarlo
```

Mientras la ventana del conteo está abierta, el escritorio no se oscurece ni se apaga: cada 30 s el programa desactiva el protector de pantalla y DPMS (`xset`), porque el administrador de energía de XFCE puede volver a activarlos. Al cerrar el programa vuelve el ahorro de energía normal.

**Separación por tipo de vehículo.** El marcador de la pantalla, el panel web (privado y público), el resumen por SSH (`a12/9 m1/0 b0/0 c2/1` = autos, motos, buses y camiones que entran/salen), el log y `python -m control_patente.exportar --resumen` muestran los conteos de autos, motos, buses y camiones por separado. Cada conteo guarda su tipo en la columna `clase` de la base de datos y del CSV.

- `scripts/autoinicio_conteo.sh` espera la webcam, evita que la pantalla se apague y lanza `scripts/iniciar_conteo.sh` (webcam 0, YOLO26n en NPU, fotos y OCR diferido). Para volver al detector anterior usa `scripts/iniciar_conteo.sh --modelo /opt/yolov5/model/yolov5.nb`. Para leer durante la sesión usa `scripts/iniciar_conteo.sh --patentes`.
- Si el programa se cae, se vuelve a abrir a los 5 s. Si se cierra con **CERRAR**, `q` o `Esc`, queda cerrado hasta el próximo reinicio (o hasta abrirlo con el ícono del escritorio).
- En HDMI se abre en una ventana para poder usar el escritorio. En el LCD se mantiene la pantalla completa. Si faltan cuadros durante 6 s, el conteo se cierra con error y el autoinicio espera la webcam para reintentar.

### Monitor HDMI enchufable y pantalla Waveshare 3,5"

La Orange Pi usa la pantalla SPI Waveshare 3,5" y, opcionalmente, un monitor HDMI. El modo de X se elige **solo al arrancar** (`/usr/local/lib/waveshare-lcd/start-xorg.sh`):

| Al iniciar la sesión | Escritorio |
|---|---|
| Sin monitor HDMI/DP | Escritorio virtual de 960×640 (driver `dummy`) copiado al LCD de 3,5" |
| Con monitor HDMI/DP | Escritorio en el monitor, y también copiado al LCD |

Para que enchufar o desenchufar el HDMI funcione con el equipo encendido, se instala un vigilante (una vez, con sudo):

```bash
sudo scripts/instalar_hotplug_hdmi.sh     # servicio systemd hotplug-hdmi
journalctl -t hotplug-hdmi -f             # ver qué hace
```

- `scripts/hotplug_hdmi.sh` revisa cada 2 s si hay monitor conectado y en qué modo corre X. Si no coinciden (dos lecturas seguidas), reinicia LightDM. El autologin y el autoinicio vuelven a abrir el conteo en la pantalla que corresponda.
- El cambio toma entre 10 y 20 s y en ese tiempo no se cuenta. Lo ya contado queda en la base de datos.
- Desinstalar: `sudo systemctl disable --now hotplug-hdmi && sudo rm /etc/systemd/system/hotplug-hdmi.service`.

**Puntero en el LCD.** La copia original al LCD (`mirror-desktop.py`) no muestra el puntero del mouse. `scripts/instalar_autoinicio.sh` instala también `~/.config/autostart/waveshare-mirror.desktop`, que reemplaza al del sistema por `scripts/mirror_lcd.py`. Esa versión dibuja el puntero (con XFixes), convierte a RGB565 con Pillow (~3 ms por cuadro en vez de ~45 ms) y no reenvía por SPI los cuadros que no cambiaron. Para volver a la original, borra ese archivo `.desktop`.

### Reparto de la CPU

El Allwinner A733 tiene 2 núcleos rápidos (A76: 6 y 7) y 6 lentos (A55: 0-5). La NPU hace la detección de vehículos.

| Proceso | Núcleos | Notas |
|---|---|---|
| Conteo (`iniciar_conteo.sh`) | 6, 7 | Con los A55 incluidos no rendía más: 22,4 contra 24,0 cuadros/s, y la lectura de patentes ~270 ms por recorte en ambos casos. |
| Espejo del LCD (`mirror_lcd.py`) | 0-3, `nice 10` | 3 cuadros/s, ~23 % de un núcleo lento. |

Para destinar todos los recursos al reconocimiento, el conteo corre también sin pantalla (`--headless`). En ese caso no hacen falta ni el espejo ni el escritorio.

### Dónde quedan los resultados

Con `scripts/iniciar_conteo.sh` (y por lo tanto con el autoinicio) todo se guarda en `pruebas/`, que **no se sube al repositorio** (contiene patentes, que son datos personales):

| Archivo | Contenido |
|---|---|
| `pruebas/conteo.db` | Base SQLite: tabla `conteos` (fecha/hora, ENTRA/SALE, clase, patente, recorte) y tabla `reinicios`. Se acumula entre reinicios; nunca se borra sola. |
| `pruebas/csv/conteo_AAAA-MM-DD.csv` | Un CSV por día, actualizado con cada vehículo contado (separador `;`, se abre directo en Excel). |
| `pruebas/capturas_conteo/` | Recortes de los vehículos contados. Se conservan aunque falle el OCR. Revisar el espacio libre y definir la retención. |
| `pruebas/conteo.log` | Registro del programa (inicios, cambios de línea, errores). |

Para exportar otro rango de fechas o ver los totales por día:

```bash
.venv/bin/python -m control_patente.exportar --db pruebas/conteo.db --resumen
.venv/bin/python -m control_patente.exportar --db pruebas/conteo.db --desde 2026-12-01 --hasta 2026-12-31 --salida diciembre.csv
```

### Chequeo remoto liviano (SSH/PuTTY, sin pantalla)

Sin espectadores, cada 5 s (`--estado-cada`) el conteo deja en `/dev/shm/control_patente/` (en RAM, no gasta la SD) un `estado.json` (~200 bytes) y una `miniatura.jpg` del cuadro anotado (160 px por defecto, 640 px con `scripts/iniciar_conteo.sh`). Desde una sesión SSH:

```bash
.venv/bin/python -m control_patente.estado                     # 16:27:00 E12 S9 +3 7.8fps | ENTRA auto 14:02:58 BBBB10
.venv/bin/python -m control_patente.estado --imagen            # + miniatura a color (~23 KB a 60 columnas)
.venv/bin/python -m control_patente.estado --imagen --modo ascii -w 60   # ~1 KB: para enlaces lentos
.venv/bin/python -m control_patente.estado --imagen --seguir 10          # se refresca solo si hay datos nuevos
```

Si el resumen tiene más de 3 intervalos de antigüedad, avisa `SIN DATOS`: el contador está detenido. La línea de texto y el `--json` están pensados para enviarse por LoRa o una red de poca capacidad. **Ojo:** incluyen la última patente leída, que es un dato personal: no los mandes por un enlace sin cifrar. Para ver cualquier imagen en la terminal: `python -m control_patente.terminal foto.jpg --modo 256`. En PuTTY: *Translation → UTF-8* y *Colours → 24-bit*.

## Próximos pasos

1. Validar el conteo por sentido con la cámara fija y videos independientes de los usados para ajustar la línea.
2. Comparar los candidatos compilados para A733 con el YOLOv5s de la imagen del sistema. Ver [pruebas y preparación](docs/flujo_a733.md).
3. Servicio `systemd` headless (sin pantalla); con pantalla ya existe el modo kiosko.

## Licencias

| Componente | Licencia |
|---|---|
| Software (`control_patente/`, `scripts/`) | [GPL-3.0-only](LICENSE) |
| Documentación | [CC-BY-SA-4.0](LICENSES/CC-BY-SA-4.0.txt) |
| Imágenes de prueba | Licencia original de cada archivo ([créditos](data/cl_plates/CREDITS.md)) |
| Nombres y logos C+ / UDD | Reservados ([TRADEMARKS.md](TRADEMARKS.md)) |

Detalle en [NOTICE.md](NOTICE.md) y [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md). Para contribuir, ver [CONTRIBUTING.md](CONTRIBUTING.md). Para citar, ver [CITATION.cff](CITATION.cff).

> **Aviso de uso.** Este software se proporciona tal como está, sin garantía y conforme a su licencia. C+/UDD no garantiza compatibilidad, disponibilidad, ausencia de errores o vulnerabilidades ni idoneidad para aplicaciones críticas. El usuario es responsable de probar, validar e integrar el material en su propio contexto. Este aviso no agrega restricciones a la licencia. Ver [DISCLAIMER.md](DISCLAIMER.md).

> **Datos personales.** Los registros de patentes con fecha y hora pueden ser datos personales. Las bases de datos y capturas generadas por el sistema no se publican en este repositorio. Ver [data/DATA_README.md](data/DATA_README.md).

> **No respaldo.** Las modificaciones, productos o servicios de terceros basados en este material no representan necesariamente a Centro C+ ni a Universidad del Desarrollo.

### Panel privado de conteo

El panel muestra el marcador desde su último reinicio, separado por tipo de vehículo
(autos, motos, buses y camiones: ↘ entran / ↗ salen), la temperatura máxima de los sensores
de CPU, los FPS del detector y video MJPEG de hasta 12 FPS. Consulta los datos cada segundo.
El navegador pausa el video al ocultar la pestaña. Tras tres intervalos
sin cuadros, oculta la imagen y los FPS. La hora del último dato usa la zona del navegador.
El contador debe estar en ejecución para recibir imágenes.

El servicio de usuario `panel-conteo` ejecuta `python3 -m control_patente.panel` en
`127.0.0.1:8765`. La variable `PANEL_USUARIO` en `~/.config/control_patente/panel.env`
debe contener el correo de acceso a Tailscale. El servidor solo acepta la identidad
que Tailscale Serve entrega en `Tailscale-User-Login`. Los procesos locales pueden
simular esa cabecera. Mantener el servidor en loopback y no exponerlo mediante otros proxies.

En la Orange Pi, `ts-panel` ejecuta Tailscale en espacio de usuario. El servicio
`publicar-panel` espera a que la cuenta coincida y configura Serve en el puerto 8080
para la red privada. Consultar el enlace y el estado con estos comandos.

```bash
systemctl --user status ts-panel panel-conteo publicar-panel
~/.local/bin/tailscale --socket="$XDG_RUNTIME_DIR/ts-panel.sock" serve status
```

Para retirar la publicación, detener primero `publicar-panel` y ejecutar
`~/.local/bin/tailscale --socket="$XDG_RUNTIME_DIR/ts-panel.sock" serve --http=8080 off`.

### Totales diarios en Firebase

`python -m control_patente.nube` sube a Firebase Realtime Database **solo los totales de cada día por tipo de vehículo** (autos, motos, buses, camiones; entran y salen). No sube patentes, capturas ni video. Cada minuto recalcula los días desde la base local y escribe el día completo, así que un corte de internet no pierde ni duplica datos.

```
conteos/camara1/2026-12-18 = {auto: {entra, sale}, moto: {…}, bus: {…}, camion: {…}, total: {…}, actualizado}
```

Configuración, una sola vez, en la consola de Firebase:

1. **Authentication → Método de acceso:** activar *Correo electrónico/contraseña*. En **Usuarios → Agregar usuario**, crear uno para la Orange Pi y copiar su **UID**.
2. **Reglas:** con la línea de comandos (`npm install -g --prefix ~/.local firebase-tools`, luego `firebase login --no-localhost`), publicar las reglas del repositorio con `firebase deploy --only database` (usa `firebase.json`, `.firebaserc` y `database.rules.json`). O bien, a mano en **Realtime Database → Reglas:** pegar [docs/firebase/reglas.json](docs/firebase/reglas.json), cambiar `UID_DE_LA_ORANGE_PI` por ese UID y publicar. Así solo la Orange Pi puede escribir y nadie de fuera puede leer. La consola de Firebase sigue mostrando los datos.
3. En la Orange Pi: copiar [docs/firebase/firebase.env.ejemplo](docs/firebase/firebase.env.ejemplo) a `~/.config/control_patente/firebase.env` (`chmod 600`) y completar el correo y la contraseña. Ese archivo no va al repositorio.

```bash
.venv/bin/python -m control_patente.nube --ver                                     # qué subiría, sin conectarse
set -a; . ~/.config/control_patente/firebase.env; set +a
.venv/bin/python -m control_patente.nube --una-vez                                 # prueba de envío
install -m 644 scripts/systemd/nube-conteo.service ~/.config/systemd/user/
systemctl --user daemon-reload && systemctl --user enable --now nube-conteo        # cada minuto, al encender
```

Los datos se ven en la consola de Firebase, en **Realtime Database → Datos → conteos**.

### Página web con usuarios (Firebase Hosting, plan Spark)

**https://vehiculo-ai.web.app** muestra los totales de cada cámara por día (autos, motos, buses y camiones que entran y salen) y una tabla de los últimos 31 días. Requiere iniciar sesión. El código está en `web/` y no usa Cloud Functions, así que funciona en el plan gratuito Spark.

- **Roles:** *lector* ve los datos; *administrador* además agrega usuarios, cambia roles, activa o desactiva cuentas y envía correos de cambio de contraseña. La cuenta principal (UID en `database.rules.json`) siempre es administradora.
- **Permisos:** los aplican las reglas de `database.rules.json`, no la página. Sin sesión no se lee nada; una cuenta desactivada pierde el acceso al instante; solo la Orange Pi escribe en `conteos/`.
- Desactivar no borra la cuenta de Authentication: para eso, eliminarla en la consola de Firebase.
- **Descargar y borrar (administradores):** en la vista de datos se elige cámara (o todas) y un rango de días para bajar un CSV (`;`, abre en Excel) o todo el histórico, o para borrar esos días. Al borrar, la página deja una marca en `borrados/<cámara>/<día>` con la hora; la Orange Pi la lee y ya no vuelve a subir lo contado antes de esa hora (si se borra hoy, el día vuelve a partir de cero). La base local de la Orange Pi no se borra.

Publicar cambios de la página o de las reglas:

```bash
~/.local/bin/firebase deploy --only hosting,database
```

### Transmisión por Remote.It

El servicio de usuario `scripts/systemd/panel-remoto.service` escucha en
`127.0.0.1:8767`. El modo predeterminado solo sirve el esquema y el marcador.
Para compartir video real sin contraseña, definir `Environment=VIDEO_PUBLICO=1`
en la sección `[Service]` de un archivo local de configuración adicional de systemd.
Con una URL pública de Remote.It cualquier persona con el enlace puede ver y grabar el
directo. El servicio no ofrece el historial, las capturas de disco ni la base de datos.

El navegador comprueba el flujo de video independientemente de las estadísticas.
Si no llega un cuadro completo durante 5 segundos, cancela esa transmisión y vuelve
a conectarse. El límite inicial es de 8 segundos. Tras un corte baja de 6 a 2 FPS
y vuelve a probar la velocidad normal después de 45 segundos con al menos 65 cuadros.
Sin conexión, los reintentos se espacian hasta 8 segundos. Al volver a una pestaña
oculta, el navegador abre una transmisión nueva. Estos límites no modifican los FPS de YOLO.

Para instalar el servicio en una cuenta con el repositorio en `~/repos/control_patente`:

```bash
mkdir -p ~/.config/systemd/user
install -m 644 scripts/systemd/panel-remoto.service ~/.config/systemd/user/
systemctl --user daemon-reload
systemctl --user enable --now panel-remoto.service
```

El panel se inicia al abrir sesión y se reinicia ante fallos. El lanzador
`scripts/autoinicio_conteo.sh` espera la webcam y reintenta si el contador falla.
Cerrar la interfaz con el botón, Esc o q detiene el conteo voluntariamente.
