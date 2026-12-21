# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 Centro C+ - Universidad del Desarrollo y autores (ver AUTHORS.md)
"""Conteo de vehículos que entran y salen de una calle.

Detecta vehículos (auto, moto, bus, camión) con YOLO en la NPU o CPU, los sigue entre cuadros y
cuenta cada cruce de una línea virtual según su sentido. Opcionalmente intenta leer la patente
en segundo plano (CPU) sin frenar el conteo.

Ejemplos:
  python -m control_patente.conteo --fuente 0                        # webcam, pantalla completa
  python -m control_patente.conteo --fuente 0 --linea h:0.6:abajo    # línea horizontal

En la ventana: arrastra con el mouse para dibujar la línea; botón INVERTIR (o tecla i) cambia
qué sentido es ENTRA; botón REINICIAR (o tecla r) vuelve el contador a 0 (los datos quedan en la BD). La línea se guarda en --config y se usa también en modo --headless.
  python -m control_patente.conteo --fuente rtsp://... --headless --patentes

Los resultados quedan en --db (SQLite: tablas conteos y reinicios), un CSV por día en --csv y los
recortes en --capturas. Para leerlos después: python -m control_patente.leer_pendientes.

Chequeo remoto liviano (SSH/PuTTY, sin pantalla): cada --estado-cada segundos deja un resumen y una
miniatura en --estado; se ven con: python -m control_patente.estado --imagen
"""
import argparse
import collections
import datetime as dt
import json
import logging
import pathlib
import queue
import sqlite3
import subprocess
import threading
import time

import cv2
import numpy as np

from .leer_pendientes import crear_lector, leer
from .estado import CARPETA as CARPETA_ESTADO, EscritorEstado
from .exportar import csv_del_dia
from .vehiculos import CLASES_VEHICULO, DetectorVehiculos
from .linea import EstadoCruce, LineaConteo
from .sistema import resumen_sistema
from .video import Camara, tecla_ventana

log = logging.getLogger("conteo")


# --------------------------------------------------------------------------- seguimiento
class Vehiculo:
    _sig = 1

    def __init__(self, caja, clase, conf, t):
        self.id = Vehiculo._sig
        Vehiculo._sig += 1
        self.caja, self.t_ult, self.visto = caja, t, 1
        self.clases = collections.Counter({clase: conf})
        self.puntos = collections.deque([self.centro], maxlen=40)
        self.cruce = EstadoCruce()
        self.contado = None          # id de fila en la BD cuando ya se contó
        self.recorte, self.area_rec = None, 0

    @property
    def centro(self):
        x1, y1, x2, y2 = self.caja
        return ((x1 + x2) / 2, (y1 + y2) / 2)

    @property
    def clase(self):
        return CLASES_VEHICULO.get(self.clases.most_common(1)[0][0], "?")

    def actualizar(self, caja, clase, conf, t):
        self.caja, self.t_ult = caja, t
        self.visto += 1
        self.clases[clase] += conf
        self.puntos.append(self.centro)


def _iou(a, b):
    ix = max(0, min(a[2], b[2]) - max(a[0], b[0]))
    iy = max(0, min(a[3], b[3]) - max(a[1], b[1]))
    i = ix * iy
    return i / ((a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - i + 1e-6)


def sin_duplicados(dets):
    """COCO puede etiquetar la misma caja como auto y camión. La NMS por clase conserva ambas."""
    resultado = []
    for d in sorted(dets, key=lambda caja: caja[4], reverse=True):
        if not any(d[5] != r[5] and _iou(d, r) > 0.8 for r in resultado):
            resultado.append(d)
    return resultado


class Seguidor:
    """Asociación codiciosa por IoU y distancia, con predicción lineal de la posición
    (los autos rápidos se mueven mucho entre cuadros)."""

    def __init__(self, ttl=0.8):
        self.vehiculos, self.ttl = [], ttl

    def actualizar(self, dets, t):
        dets = sin_duplicados(dets)
        # Una detección nueva no debe heredar el lado de una pista ya vencida.
        vencidos = [v for v in self.vehiculos if t - v.t_ult > self.ttl]
        self.vehiculos = [v for v in self.vehiculos if t - v.t_ult <= self.ttl]
        pares = []
        for v in self.vehiculos:
            # predicción: última posición + último desplazamiento
            dx = dy = 0
            if len(v.puntos) >= 2:
                dx, dy = v.puntos[-1][0] - v.puntos[-2][0], v.puntos[-1][1] - v.puntos[-2][1]
            pc = (v.centro[0] + dx, v.centro[1] + dy)
            w = v.caja[2] - v.caja[0]
            h = v.caja[3] - v.caja[1]
            for j, d in enumerate(dets):
                # Evitar que una pista en primer plano salte a un vehículo lejano al desaparecer.
                area = (d[2] - d[0]) * (d[3] - d[1])
                if min(area, w * h) < 0.25 * max(area, w * h):
                    continue
                cx, cy = (d[0] + d[2]) / 2, (d[1] + d[3]) / 2
                dist = np.hypot(cx - pc[0], cy - pc[1]) / max(w, h, 1)
                io = _iou(v.caja, d[:4])
                if io > 0.1 or dist < 1.0:
                    pares.append((io - dist, v, j))
        pares.sort(key=lambda x: -x[0])
        usados_v, usados_d = set(), set()
        for _, v, j in pares:
            if v.id in usados_v or j in usados_d:
                continue
            usados_v.add(v.id)
            usados_d.add(j)
            d = dets[j]
            v.actualizar(tuple(d[:4]), d[5], d[4], t)
        for j, d in enumerate(dets):
            if j not in usados_d:
                self.vehiculos.append(Vehiculo(tuple(d[:4]), d[5], d[4], t))
        return vencidos


# --------------------------------------------------------------------------- base de datos
ORDEN_CLASES = ("auto", "moto", "bus", "camion")
NOMBRE_CLASE = {"auto": "Autos", "moto": "Motos", "bus": "Buses", "camion": "Camiones"}


def clases_en_cero():
    """Marcador por tipo de vehículo: {clase: [entran, salen]}."""
    return {c: [0, 0] for c in ORDEN_CLASES}


def sumar_clase(clases, clase, direccion, cantidad=1):
    fila = clases.setdefault(clase or "?", [0, 0])
    fila[0 if direccion == "ENTRA" else 1] += cantidad


def texto_clases(clases):
    """'autos 3/1, motos 0/0, ...' (entran/salen) para el log."""
    return ", ".join(f"{NOMBRE_CLASE.get(c, c).lower()} {e}/{s}" for c, (e, s) in clases.items())


class RegistroConteo:
    def __init__(self, ruta, carpeta_csv=""):
        self.db = sqlite3.connect(ruta, check_same_thread=False)
        self.lock = threading.Lock()
        self.carpeta_csv = carpeta_csv  # si se da, mantiene al día un CSV por fecha
        self.db.execute("""CREATE TABLE IF NOT EXISTS conteos (
            id INTEGER PRIMARY KEY, ts TEXT NOT NULL, direccion TEXT NOT NULL, clase TEXT,
            vehiculo_id INTEGER, patente TEXT, captura TEXT)""")
        self.db.execute("CREATE INDEX IF NOT EXISTS ix_conteos_ts ON conteos(ts)")
        self.db.execute("CREATE TABLE IF NOT EXISTS reinicios (id INTEGER PRIMARY KEY, ts TEXT NOT NULL, motivo TEXT)")
        self.db.commit()
        self.ultima_patente = (None, None)  # (fila, patente) para el resumen remoto

    def contar(self, v, direccion):
        with self.lock:
            cur = self.db.execute("INSERT INTO conteos (ts, direccion, clase, vehiculo_id) VALUES (?,?,?,?)",
                                  (dt.datetime.now().isoformat(timespec="seconds"), direccion, v.clase, v.id))
            self.db.commit()
            self._csv()
            return cur.lastrowid

    def _csv(self, fecha=None):
        if self.carpeta_csv:
            try:
                csv_del_dia(self.db, self.carpeta_csv, fecha)
            except OSError as e:  # el conteo sigue aunque falle el CSV (p. ej. disco lleno)
                log.warning("No se pudo escribir el CSV: %s", e)

    def poner_patente(self, fila, patente, captura):
        with self.lock:
            self.db.execute("UPDATE conteos SET patente=?, captura=? WHERE id=?", (patente, captura, fila))
            if patente:
                self.ultima_patente = (fila, patente)
            self.db.commit()
            ts = self.db.execute("SELECT ts FROM conteos WHERE id=?", (fila,)).fetchone()
            self._csv(ts[0][:10] if ts else None)

    def marcar_reinicio(self, motivo):
        """Deja constancia en la BD de desde cuándo cuenta el marcador (no borra conteos)."""
        with self.lock:
            self.db.execute("INSERT INTO reinicios (ts, motivo) VALUES (?, ?)",
                            (dt.datetime.now().isoformat(timespec="seconds"), motivo))
            self.db.commit()

    def totales_hoy(self):
        hoy = dt.date.today().isoformat()
        with self.lock:
            r = dict(self.db.execute("SELECT direccion, COUNT(*) FROM conteos WHERE ts >= ? GROUP BY direccion",
                                     (hoy,)).fetchall())
        return r.get("ENTRA", 0), r.get("SALE", 0)


# --------------------------------------------------------------------------- patentes en segundo plano
class LectorPatentes(threading.Thread):
    """Guarda el mejor recorte y, opcionalmente, ejecuta OCR sin bloquear el conteo."""

    def __init__(self, registro, carpeta, conf_min=0.8, lado=384, ejecutar_ocr=True):
        super().__init__(daemon=True)
        self.cola = queue.Queue(maxsize=8)
        self.reg, self.carpeta, self.conf_min = registro, carpeta, conf_min
        self.lado = lado
        self.ejecutar_ocr = ejecutar_ocr
        self.leidas = self.omitidas = self.fotos = 0
        if carpeta:
            pathlib.Path(carpeta).mkdir(parents=True, exist_ok=True)

    def enviar(self, fila, recorte, esperar=False):
        while self.is_alive():
            try:
                self.cola.put((fila, recorte), timeout=0.2 if esperar else 0)
                return
            except queue.Full:
                if not esperar:
                    break
        self.omitidas += 1
        log.warning("Lector detenido o cola llena, se omite la fila %d", fila)

    def cerrar(self, limite=10):
        # Una cola vacía puede tener aún una lectura en curso.
        fin = time.monotonic() + limite
        while self.is_alive() and time.monotonic() < fin:
            try:
                self.cola.put(None, timeout=0.2)
                self.join(timeout=max(0, fin - time.monotonic()))
                break
            except queue.Full:
                continue
        if self.is_alive():
            log.warning("El lector no terminó en %s segundos, pueden faltar patentes", limite)

    def run(self):
        alpr = None
        if self.ejecutar_ocr:
            try:
                alpr = crear_lector(self.lado)
            except Exception:
                log.exception("No se pudo cargar OCR, continúa el conteo y la captura")
        while True:
            item = self.cola.get()
            if item is None:
                return
            fila, rec = item
            ruta = pat = None
            if self.carpeta:
                archivo = pathlib.Path(self.carpeta) / f"{dt.datetime.now():%Y%m%d_%H%M%S_%f}_{fila}.jpg"
                try:
                    if not cv2.imwrite(str(archivo), rec, [cv2.IMWRITE_JPEG_QUALITY, 95]):
                        raise OSError("No se pudo escribir el JPEG")
                    ruta = str(archivo.resolve())
                    self.fotos += 1
                except (cv2.error, OSError) as exc:
                    log.warning("Falló la captura de la fila %d: %s", fila, exc)
            if alpr:
                try:
                    pat, _ = leer(alpr, rec, self.conf_min)
                except Exception:
                    log.exception("Falló la lectura de la fila %d", fila)
            if ruta or pat:
                self.reg.poner_patente(fila, pat, ruta)
            if pat:
                self.leidas += 1


def monitores():
    """Salidas HDMI/DP conectadas; si cambian hay que volver a ajustar la pantalla completa."""
    drm = pathlib.Path("/sys/class/drm")
    estados = [*drm.glob("card*-HDMI-*/status"), *drm.glob("card*-DP-*/status")]
    return tuple(sorted(e.parent.name for e in estados if e.read_text().strip() == "connected"))


def pantalla_encendida(si):
    """Mientras el conteo está abierto, que el escritorio no se oscurezca ni se apague.

    El administrador de energía de XFCE puede volver a activar DPMS (p. ej. tras reiniciar la sesión
    gráfica al enchufar un HDMI), por eso se repite cada 30 s. Al cerrar se devuelve el ahorro normal."""
    ordenes = ["s", "off", "s", "noblank", "-dpms", "s", "reset"] if si else ["+dpms"]
    try:
        subprocess.run(["xset", *ordenes], timeout=5, check=False,
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except (OSError, subprocess.SubprocessError):
        pass  # sin X o sin xset: no es motivo para detener el conteo


# --------------------------------------------------------------------------- principal
def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--fuente", default="0", help="índice de webcam (0), URL rtsp:// o archivo de video")
    ap.add_argument("--ancho", type=int, default=1280)
    ap.add_argument("--alto", type=int, default=720)
    ap.add_argument("--headless", action="store_true", help="sin ventana (producción)")
    ap.add_argument("--ventana", action="store_true", help="ventana normal en vez de pantalla completa")
    ap.add_argument("--linea", default=None,
                    help="línea inicial: v:0.5:derecha, h:0.6:abajo o x1,y1,x2,y2[:+|-] (fracciones). "
                         "Si se indica, reemplaza la guardada en --config")
    ap.add_argument("--config", default="config_linea.json", help="archivo donde se guarda la línea")
    ap.add_argument("--conf", type=float, default=0.35, help="confianza mínima del detector de vehículos")
    ap.add_argument("--min-cuadros", type=int, default=3, help="cuadros mínimos de seguimiento para contar")
    ap.add_argument("--banda-px", type=int, default=6, help="tolerancia a cada lado de la línea en píxeles (6)")
    ap.add_argument("--solo-autos", action="store_true", help="contar solo vehículos clasificados como auto al cruzar")
    ap.add_argument("--patentes", action="store_true", help="intentar leer la patente de cada vehículo contado")
    ap.add_argument("--lado-patente", type=int, choices=(256, 384), default=384,
                    help="resolución de YOLOv9-t sobre el recorte del vehículo")
    ap.add_argument("--metricas", type=pathlib.Path, help="guardar resumen JSON de la prueba sin identificadores")
    ap.add_argument("--db", default="conteo.db")
    ap.add_argument("--csv", default="", help="carpeta donde mantener un CSV por día (conteo_AAAA-MM-DD.csv)")
    ap.add_argument("--capturas", default="", help="guardar una foto por cruce incluso sin OCR")
    ap.add_argument("--grabar", default="", help="guardar el video anotado en este archivo .mp4")
    ap.add_argument("--estado", default=CARPETA_ESTADO,
                    help="carpeta del resumen para chequeo remoto ('' = no escribir)")
    ap.add_argument("--reanudar-marcador", action="store_true",
                    help="restaurar los totales desde el último reinicio registrado")
    ap.add_argument("--estado-cada", type=float, default=5.0, help="segundos entre resúmenes")
    ap.add_argument("--modelo", default="/opt/yolov5/model/yolov5.nb",
                    help="YOLOv5 .nb en VIPLite o YOLOv5s del SDK y YOLOv8/11/26 COCO .onnx en CPU")
    ap.add_argument("--letterbox-v5", action="store_true", help="conservar proporciones en YOLOv5 como en el SDK")
    ap.add_argument("--postproceso", help="post.onnx de scripts/preparar_a733.py para un cuerpo .nb u .onnx")
    ap.add_argument("--gpu", action="store_true", help="OpenCV DNN OpenCL experimental con ONNX 640x384")
    ap.add_argument("--ancho-miniatura", type=int, default=160, help="ancho de la captura para el panel y SSH")
    a = ap.parse_args()
    if a.banda_px < 0 or a.min_cuadros < 1:
        ap.error("--banda-px debe ser >= 0 y --min-cuadros >= 1")

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s", datefmt="%H:%M:%S")
    for n in ("open_image_models", "fast_alpr", "fast_plate_ocr"):
        logging.getLogger(n).setLevel(logging.WARNING)

    fuente = int(a.fuente) if a.fuente.isdigit() else a.fuente
    try:
        linea = LineaConteo.desde_texto(a.linea) if a.linea else LineaConteo.cargar(a.config, "v:0.5:derecha")
    except (ValueError, TypeError, KeyError) as exc:
        ap.error(f"Línea inválida: {exc}")
    if a.gpu:
        if a.postproceso or not a.modelo.lower().endswith(".onnx"):
            ap.error("--gpu requiere un ONNX completo de 640x384")
        from .vehiculos_onnx import DetectorOpenCL
        det = DetectorOpenCL(a.modelo, conf=a.conf)
        log.info("OpenCL solicitado en %s", det.dispositivo)
    elif a.postproceso or a.modelo.lower().endswith(".onnx"):
        from .vehiculos_onnx import DetectorONNX
        det = DetectorONNX(a.modelo, conf=a.conf, letterbox=a.letterbox_v5, post=a.postproceso)
    else:
        det = DetectorVehiculos(a.modelo, conf=a.conf, letterbox=a.letterbox_v5)
    nombre_modelo = pathlib.Path(a.modelo).stem.replace("yolo", "YOLO")
    log.info("Detector de vehículos: %s", a.modelo)
    cam = Camara(fuente, a.ancho, a.alto)
    reg = RegistroConteo(a.db, a.csv)
    lector = None
    if a.patentes or a.capturas:
        lector = LectorPatentes(reg, a.capturas, lado=a.lado_patente, ejecutar_ocr=a.patentes)
        lector.start()
    seg = Seguidor()
    hoy_e, hoy_s = reg.totales_hoy()
    marcador = {"ENTRA": 0, "SALE": 0, "desde": dt.datetime.now(), "clases": clases_en_cero()}  # parte en 0
    sesion = {"ENTRA": 0, "SALE": 0, "clases": clases_en_cero()}
    reinicio = reg.db.execute("SELECT ts FROM reinicios ORDER BY id DESC LIMIT 1").fetchone() if a.reanudar_marcador else None
    if reinicio:
        marcador["desde"] = dt.datetime.fromisoformat(reinicio[0])
        for sentido, clase, cantidad in reg.db.execute(
                "SELECT direccion, clase, COUNT(*) FROM conteos WHERE ts >= ? GROUP BY direccion, clase", reinicio):
            marcador[sentido] += cantidad
            sumar_clase(marcador["clases"], clase, sentido, cantidad)
    else:
        reg.marcar_reinicio("inicio")
    estado = EscritorEstado(a.estado, a.estado_cada, a.ancho_miniatura) if a.estado else None
    ultimo = None  # último vehículo contado, para el resumen remoto
    log.info("Iniciado. Fuente=%s línea=%s->%s sentido=%+d db=%s (antes hoy: %d entran, %d salen)", a.fuente,
             linea.p1, linea.p2, linea.sentido, a.db, hoy_e, hoy_s)

    VENTANA = "Conteo de vehiculos"
    ui = {"botones": {}, "cerrar": False, "arrastre": None, "cambio": False, "tam": (1, 1), "reiniciar": False,
          "monitores": None, "t_pantalla": 0.0, "t_despierta": 0.0}
    if not a.headless:
        cv2.namedWindow(VENTANA, cv2.WINDOW_NORMAL | cv2.WINDOW_KEEPRATIO | cv2.WINDOW_GUI_NORMAL)
        cv2.resizeWindow(VENTANA, 1280, 720)
        cv2.moveWindow(VENTANA, 0, 0)

        def en_boton(x, y):
            for nombre, (x1, y1, x2, y2) in ui["botones"].items():
                if x1 <= x <= x2 and y1 <= y <= y2:
                    return nombre
            return None

        def mouse(ev, x, y, *_):
            w, h = ui["tam"]
            if ev == cv2.EVENT_LBUTTONDOWN:
                b = en_boton(x, y)
                if b == "CERRAR":
                    ui["cerrar"] = True
                elif b == "REINICIAR":
                    ui["reiniciar"] = True
                elif b == "INVERTIR":
                    linea.invertir()
                    ui["cambio"] = True
                else:
                    ui["arrastre"] = [(x, y), (x, y)]
            elif ev == cv2.EVENT_MOUSEMOVE and ui["arrastre"]:
                ui["arrastre"][1] = (x, y)
            elif ev == cv2.EVENT_LBUTTONUP and ui["arrastre"]:
                (x1, y1), (x2, y2) = ui["arrastre"]
                ui["arrastre"] = None
                if np.hypot(x2 - x1, y2 - y1) > 30:  # ignorar clics sueltos
                    linea.p1, linea.p2 = (x1 / w, y1 / h), (x2 / w, y2 / h)
                    ui["cambio"] = True
        cv2.setMouseCallback(VENTANA, mouse)
    grabador = None

    def terminar(v):
        if lector and v.contado and v.recorte is not None:
            lector.enviar(v.contado, v.recorte, esperar=cam.es_archivo)

    tiempos = []
    inicio = time.perf_counter()
    cpu_inicio = time.process_time()
    t_fps, n_fps, fps = time.time(), 0, 0.0

    proximo_mapa = 0.0
    ruta_disco = a.capturas or pathlib.Path(a.db).parent
    proxima_lectura = 0.0

    def atender():
        if a.headless:
            return False
        tecla = tecla_ventana(VENTANA)
        if tecla == ord("r"):
            ui["reiniciar"] = True
        if tecla == ord("i"):
            linea.invertir()
            ui["cambio"] = True
        return ui["cerrar"] or tecla in (ord("q"), 27)

    try:
        for n, cuadro in enumerate(cam.cuadros(atender), start=1):
            h, w = cuadro.shape[:2]
            if ui["reiniciar"] or ui["cambio"] or ui["tam"] != (w, h):
                for v in seg.vehiculos:
                    v.cruce = EstadoCruce(contado=v.contado is not None)
            ui["tam"] = (w, h)
            # En archivos la duración de cada pista depende del video, no de la velocidad del detector.
            t = n / cam.fps_fuente if cam.es_archivo else time.monotonic()
            if ui["reiniciar"]:
                ui["reiniciar"] = False
                marcador.update(ENTRA=0, SALE=0, desde=dt.datetime.now(), clases=clases_en_cero())
                reg.marcar_reinicio("boton")
                log.info("Contador reiniciado")
            if ui["cambio"]:
                ui["cambio"] = False
                linea.guardar(a.config)
                log.info("Línea actualizada: %s -> %s, ENTRA hacia lado %+d (guardada en %s)",
                         tuple(round(c, 3) for c in linea.p1), tuple(round(c, 3) for c in linea.p2),
                         linea.sentido, a.config)
            if a.metricas:
                t_det = time.perf_counter()
            dets = det.detectar(cuadro)
            if a.metricas:
                tiempos.append(1000 * (time.perf_counter() - t_det))
            for v in seg.actualizar(dets, t):
                terminar(v)

            for v in seg.vehiculos:
                if v.t_ult != t:
                    continue
                d = linea.actualizar(v.cruce, v.centro, w, h, banda=a.banda_px,
                                     confirmado=v.visto >= a.min_cuadros)
                if d and (not a.solo_autos or v.clase == "auto"):
                    v.contado = reg.contar(v, d)
                    sesion[d] += 1
                    sumar_clase(sesion["clases"], v.clase, d)
                    marcador[d] += 1
                    sumar_clase(marcador["clases"], v.clase, d)
                    ultimo = {"fila": v.contado, "dir": d, "clase": v.clase, "hora": f"{dt.datetime.now():%H:%M:%S}"}
                    log.info("%-5s %-6s #%d  (marcador: %d entran, %d salen | %s)", d, v.clase, v.id,
                             marcador["ENTRA"], marcador["SALE"], texto_clases(marcador["clases"]))
                if lector:  # guardar el recorte más grande que no toque los bordes
                    x1, y1, x2, y2 = map(int, v.caja)
                    area = (x2 - x1) * (y2 - y1)
                    completa = x1 > 2 and y1 > 2 and x2 < w - 2 and y2 < h - 2
                    if area > 0 and ((completa and area > v.area_rec) or (d and v.recorte is None)):
                        v.recorte, v.area_rec = cuadro[y1:y2, x1:x2].copy(), area
                        if not completa:
                            v.area_rec = 0  # priorizar la próxima vista completa

            n_fps += 1
            if time.time() - t_fps >= 2:
                fps, n_fps, t_fps = n_fps / (time.time() - t_fps), 0, time.time()

            if estado and not cam.es_archivo and time.monotonic() >= proximo_mapa:
                proximo_mapa = time.monotonic() + 0.15
                cajas = []
                for v in seg.vehiculos:
                    if v.t_ult == t:
                        x, y, x2, y2 = v.caja
                        cajas.append([round(float(x / w), 3), round(float(y / h), 3),
                                      round(float((x2-x) / w), 3), round(float((y2-y) / h), 3),
                                      v.clase, v.contado is not None])
                try:
                    estado.publicar_mapa(marcador, fps, linea, cajas)
                except OSError as exc:
                    log.warning("No se pudo escribir el mapa: %s", exc)
                    proximo_mapa += 10

            toca_estado = estado is not None and estado.toca()
            if not a.headless or a.grabar or toca_estado:
                vis = cuadro
                linea.dibujar(vis, banda=a.banda_px)
                if ui["arrastre"]:
                    cv2.line(vis, ui["arrastre"][0], ui["arrastre"][1], (255, 255, 255), 2, cv2.LINE_AA)
                for v in seg.vehiculos:
                    x1, y1, x2, y2 = map(int, v.caja)
                    color = (0, 255, 0) if v.contado else (255, 200, 0)
                    cv2.rectangle(vis, (x1, y1), (x2, y2), color, 2)
                    cv2.putText(vis, f"#{v.id} {v.clase}", (x1, max(18, y1 - 6)), cv2.FONT_HERSHEY_SIMPLEX, 0.6, color, 2)
                    pts = np.array(v.puntos, np.int32)
                    if len(pts) > 1:
                        cv2.polylines(vis, [pts], False, color, 2)
                me, ms = marcador["ENTRA"], marcador["SALE"]
                ahora = time.monotonic()
                if ahora >= proxima_lectura:
                    sistema = resumen_sistema(ruta_disco)
                    proxima_lectura = ahora + 5
                alto = 130 + 24 * ((len(marcador["clases"]) + 1) // 2)
                cv2.rectangle(vis, (0, 0), (430, alto + 30), (0, 0, 0), -1)
                fuente_texto = cv2.FONT_HERSHEY_SIMPLEX
                ancho_texto = cv2.getTextSize(sistema, fuente_texto, 1, 1)[0][0]
                escala = min(0.62, (min(w, 430) - 20) / ancho_texto)
                cv2.putText(vis, sistema, (10, alto + 20), fuente_texto, escala,
                            (255, 225, 90), 1, cv2.LINE_AA)
                cv2.putText(vis, f"ENTRAN: {me}", (10, 35), cv2.FONT_HERSHEY_SIMPLEX, 1.0, (0, 255, 0), 2)
                cv2.putText(vis, f"SALEN:  {ms}", (10, 70), cv2.FONT_HERSHEY_SIMPLEX, 1.0, (0, 140, 255), 2)
                cv2.putText(vis, f"balance {me - ms:+d}   {fps:.1f} FPS", (10, 98),
                            cv2.FONT_HERSHEY_SIMPLEX, 0.6, (255, 255, 255), 1)
                cv2.putText(vis, f"desde {marcador['desde']:%H:%M:%S}   {nombre_modelo}", (10, 120),
                            cv2.FONT_HERSHEY_SIMPLEX, 0.6, (200, 200, 200), 1)
                for i, (clase, (ce, cs)) in enumerate(marcador["clases"].items()):
                    x, y = 10 + 215 * (i % 2), 148 + 24 * (i // 2)  # dos tipos por fila: entran (verde) salen (naranjo)
                    cv2.putText(vis, NOMBRE_CLASE.get(clase, clase), (x, y), cv2.FONT_HERSHEY_SIMPLEX, 0.55,
                                (255, 255, 255), 1)
                    cv2.putText(vis, str(ce), (x + 100, y), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (0, 255, 0), 2)
                    cv2.putText(vis, str(cs), (x + 150, y), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (0, 140, 255), 2)
                if toca_estado:
                    if ultimo and reg.ultima_patente[0] == ultimo["fila"]:
                        ultimo["patente"] = reg.ultima_patente[1]
                    try:
                        estado.escribir({"entra": me, "sale": ms, "fps": round(fps, 1),
                                         "desde": f"{marcador['desde']:%H:%M:%S}", "ultimo": ultimo,
                                         "clases": marcador["clases"]}, vis)
                    except OSError as e:
                        log.warning("No se pudo escribir el estado remoto: %s", e)
                        estado.t_ult = time.time()
                if a.grabar:
                    if grabador is None:
                        grabador = cv2.VideoWriter(a.grabar, cv2.VideoWriter_fourcc(*"mp4v"),
                                                   cam.fps_fuente if cam.es_archivo else 15, (w, h))
                    grabador.write(vis)
                if not a.headless:
                    x = w - 10
                    for nombre, color in (("CERRAR", (0, 0, 200)), ("INVERTIR", (150, 90, 0)), ("REINICIAR", (0, 120, 0))):
                        ancho = 30 + 20 * len(nombre)
                        ui["botones"][nombre] = (x - ancho, 10, x, 60)
                        cv2.rectangle(vis, (x - ancho, 10), (x, 60), color, -1)
                        cv2.putText(vis, nombre, (x - ancho + 15, 45), cv2.FONT_HERSHEY_SIMPLEX, 0.9, (255, 255, 255), 2)
                        x -= ancho + 10
                    cv2.putText(vis, "Arrastra con el mouse para dibujar la linea de conteo", (10, h - 12),
                                cv2.FONT_HERSHEY_SIMPLEX, 0.6, (255, 255, 255), 2)
                    cv2.imshow(VENTANA, vis)
                    if time.time() - ui["t_despierta"] >= 30:
                        ui["t_despierta"] = time.time()
                        pantalla_encendida(True)
                    if not a.ventana and time.time() - ui["t_pantalla"] >= 2:
                        # pantalla completa siempre; se vuelve a aplicar si se conecta o desconecta un monitor
                        ui["t_pantalla"] = time.time()
                        mon = monitores()
                        if mon != ui["monitores"]:
                            ui["monitores"] = mon
                            cv2.setWindowProperty(VENTANA, cv2.WND_PROP_FULLSCREEN, cv2.WINDOW_NORMAL)
                            cv2.waitKey(1)
                            cv2.setWindowProperty(VENTANA, cv2.WND_PROP_FULLSCREEN, cv2.WINDOW_FULLSCREEN)
                            log.info("Pantalla completa (monitores: %s)", ", ".join(mon) or "solo LCD 3,5\"")
                    if atender():
                        break
    except KeyboardInterrupt:
        pass
    finally:
        for v in seg.vehiculos:
            terminar(v)
        if lector:
            lector.cerrar(limite=60 if cam.es_archivo else 10)
        cam.cerrar()
        if grabador:
            grabador.release()
        if not a.headless:
            cv2.destroyAllWindows()
            pantalla_encendida(False)
        log.info("Terminado. Esta sesión: %d entran, %d salen (%s).", sesion["ENTRA"], sesion["SALE"],
                 texto_clases(sesion["clases"]))
        if a.metricas and tiempos:
            duracion = time.perf_counter() - inicio
            p50, p95 = np.percentile(tiempos[5:] or tiempos, [50, 95])
            resumen = dict(modelo=pathlib.Path(a.modelo).name, cuadros=len(tiempos), letterbox_v5=a.letterbox_v5,
                           banda_px=a.banda_px, linea=[linea.p1, linea.p2, linea.sentido], solo_autos=a.solo_autos,
                           dispositivo_opencl=getattr(det, "dispositivo", None),
                           cpu_ms_cuadro=round(1000 * (time.process_time() - cpu_inicio) / len(tiempos), 2),
                           fps_total=round(len(tiempos) / duracion, 2),
                           detector_ms_p50=round(float(p50), 2), detector_ms_p95=round(float(p95), 2),
                           entra=sesion["ENTRA"], sale=sesion["SALE"], por_tipo=sesion["clases"],
                           fotos=lector.fotos if a.capturas else None,
                           lado_patente=a.lado_patente if a.patentes else None,
                           patentes_aceptadas=lector.leidas if a.patentes else None,
                           recortes_omitidos=lector.omitidas if lector else None)
            a.metricas.parent.mkdir(parents=True, exist_ok=True)
            a.metricas.write_text(json.dumps(resumen, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    import os
    main()
    logging.shutdown()
    os._exit(0)  # evita el cierre abrupto de hilos de ONNX Runtime/NPU al salir
