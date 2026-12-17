# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 Centro C+ - Universidad del Desarrollo y autores (ver AUTHORS.md)
"""Control de acceso por patente desde webcam, cámara IP (RTSP) o archivo de video.

Flujo: captura -> detección de movimiento -> detector+OCR -> seguimiento ->
votación entre cuadros -> cruce de línea (entra/sale) -> SQLite.

Ejemplos:
  python -m control_patente.video --fuente 0                  # webcam con ventana
  python -m control_patente.video --fuente 0 --modo alternar  # sin línea: entra/sale alternado por patente
  python -m control_patente.video --fuente rtsp://... --headless
"""
import argparse
import collections
import datetime as dt
import logging
import pathlib
import sqlite3
import sys
import threading
import time

import cv2
import numpy as np

from .chile import corregir, formatear
from .linea import EstadoCruce, LineaConteo

log = logging.getLogger("control_patente")


# --------------------------------------------------------------------------- captura
class Camara:
    """Lee cuadros en un hilo aparte y entrega siempre el más reciente (sin retraso acumulado)."""

    def __init__(self, fuente, ancho=1280, alto=720):
        self.es_archivo = isinstance(fuente, str) and pathlib.Path(fuente).is_file()
        backend = cv2.CAP_V4L2 if isinstance(fuente, int) and sys.platform.startswith("linux") else cv2.CAP_ANY
        self.cap = cv2.VideoCapture(fuente, backend)
        if not self.cap.isOpened():
            raise SystemExit(f"No se pudo abrir la fuente de video: {fuente}")
        if isinstance(fuente, int):
            self.cap.set(cv2.CAP_PROP_FOURCC, cv2.VideoWriter_fourcc(*"MJPG"))
            self.cap.set(cv2.CAP_PROP_FRAME_WIDTH, ancho)
            self.cap.set(cv2.CAP_PROP_FRAME_HEIGHT, alto)
            self.cap.set(cv2.CAP_PROP_BUFFERSIZE, 1)
        self.fps_fuente = self.cap.get(cv2.CAP_PROP_FPS) or 25
        self.cuadro, self.n, self.fin = None, 0, False
        self.lock = threading.Lock()
        if not self.es_archivo:
            self.hilo = threading.Thread(target=self._capturar, daemon=True)
            self.hilo.start()

    def _capturar(self):
        try:
            self._loop()
        finally:
            # V4L2 no admite release concurrente con read.
            self.cap.release()

    def _loop(self):
        while not self.fin:
            ok, f = self.cap.read()
            if not ok:
                time.sleep(0.05)
                continue
            with self.lock:
                self.cuadro, self.n = f, self.n + 1

    def leer(self):
        if self.es_archivo:  # en archivos se procesa cuadro a cuadro, sin saltarse ninguno
            ok, f = self.cap.read()
            if not ok:
                self.fin = True
                return None, -1
            self.n += 1
            return f, self.n
        with self.lock:
            return self.cuadro, self.n

    def cerrar(self):
        self.fin = True
        if self.es_archivo:
            self.cap.release()
        else:
            self.hilo.join(timeout=1)
            if self.hilo.is_alive():
                log.warning("La cámara sigue bloqueada en read al cerrar")

    def cuadros(self, atender, limite=6):
        """Mantiene activa la interfaz incluso si el dispositivo deja de responder."""
        anterior = -1
        inicio = None
        while True:
            cuadro, n = self.leer()
            if self.fin:
                return
            if cuadro is not None and n != anterior:
                anterior = n
                yield cuadro
                inicio = None
                continue
            if inicio is None:
                inicio = time.monotonic()
            if atender():
                return
            if time.monotonic() - inicio >= limite:
                raise SystemExit(f"Sin cuadros durante {limite} s. Se cerrará la fuente de video.")
            time.sleep(0.01)


def tecla_ventana(nombre):
    try:
        tecla = cv2.waitKey(1) & 0xFF
        if cv2.getWindowProperty(nombre, cv2.WND_PROP_VISIBLE) < 1:
            return 27
        return tecla
    except cv2.error:  # Qt destruyó la ventana al pulsar la X
        return 27


# --------------------------------------------------------------------------- movimiento
class DetectorMovimiento:
    """Diferencia de cuadros sobre imagen reducida: muy barato, evita correr los modelos sin motivo."""

    def __init__(self, umbral=0.004):
        self.prev, self.umbral = None, umbral

    def hay_movimiento(self, cuadro):
        g = cv2.GaussianBlur(cv2.cvtColor(cv2.resize(cuadro, (320, 180)), cv2.COLOR_BGR2GRAY), (5, 5), 0)
        if self.prev is None:
            self.prev = g
            return True
        d = cv2.absdiff(g, self.prev)
        self.prev = g
        return (d > 25).mean() > self.umbral


# --------------------------------------------------------------------------- seguimiento
class Pista:
    _sig = 1

    def __init__(self, caja, t):
        self.id = Pista._sig
        Pista._sig += 1
        self.caja, self.t_ini, self.t_ult = caja, t, t
        self.centros = collections.deque(maxlen=60)
        self.centros.append(self.centro)
        self.votos = collections.Counter()
        self.formatos = {}
        self.n_lecturas = 0
        self.cruce = EstadoCruce()
        self.mejor_recorte, self.mejor_conf = None, 0.0

    @property
    def centro(self):
        x1, y1, x2, y2 = self.caja
        return ((x1 + x2) / 2, (y1 + y2) / 2)

    def actualizar(self, caja, t, patente, formato, conf, recorte):
        self.caja, self.t_ult = caja, t
        self.centros.append(self.centro)
        if patente:
            self.votos[patente] += conf
            self.formatos[patente] = formato
            self.n_lecturas += 1
            if conf > self.mejor_conf:
                self.mejor_conf, self.mejor_recorte = conf, recorte

    def patente(self):
        if not self.votos:
            return None, 0.0
        p, peso = self.votos.most_common(1)[0]
        return p, peso / sum(self.votos.values())


def iou(a, b):
    ix = max(0, min(a[2], b[2]) - max(a[0], b[0]))
    iy = max(0, min(a[3], b[3]) - max(a[1], b[1]))
    inter = ix * iy
    return inter / ((a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - inter + 1e-6)


class Seguidor:
    def __init__(self, ancho, alto, ttl=1.5):
        self.pistas, self.ttl = [], ttl
        self.dist_max = 0.2 * max(ancho, alto)

    def asociar(self, detecciones, t):
        """detecciones: lista de (caja, patente, formato, conf, recorte). Devuelve las pistas que expiraron."""
        vencidas = [p for p in self.pistas if t - p.t_ult > self.ttl]
        self.pistas = [p for p in self.pistas if t - p.t_ult <= self.ttl]
        libres = list(self.pistas)
        for caja, pat, fmt, conf, rec in detecciones:
            cx, cy = (caja[0] + caja[2]) / 2, (caja[1] + caja[3]) / 2

            def costo(p):
                if pat and pat in p.votos:
                    return -1.0  # misma patente: preferirla
                d = np.hypot(cx - p.centro[0], cy - p.centro[1])
                return 1 - iou(caja, p.caja) if d < self.dist_max else 99

            mejor = min(libres, key=costo, default=None)
            if mejor is not None and costo(mejor) < 99:
                libres.remove(mejor)
                mejor.actualizar(caja, t, pat, fmt, conf, rec)
            else:
                p = Pista(caja, t)
                p.actualizar(caja, t, pat, fmt, conf, rec)
                self.pistas.append(p)
        return vencidas


# --------------------------------------------------------------------------- base de datos
class Registro:
    def __init__(self, ruta, carpeta_capturas=None, enfriamiento=30):
        self.db = sqlite3.connect(ruta, check_same_thread=False)
        self.db.execute("""CREATE TABLE IF NOT EXISTS eventos (
            id INTEGER PRIMARY KEY, ts TEXT NOT NULL, patente TEXT NOT NULL, formato TEXT,
            direccion TEXT NOT NULL, confianza REAL, lecturas INTEGER, captura TEXT)""")
        self.db.execute("CREATE INDEX IF NOT EXISTS ix_pat ON eventos(patente, ts)")
        self.db.commit()
        self.capturas = pathlib.Path(carpeta_capturas) if carpeta_capturas else None
        if self.capturas:
            self.capturas.mkdir(parents=True, exist_ok=True)
        self.enfriamiento = enfriamiento

    def ultimo(self, patente):
        return self.db.execute("SELECT direccion, ts FROM eventos WHERE patente=? AND direccion IN ('ENTRA','SALE') "
                               "ORDER BY id DESC LIMIT 1", (patente,)).fetchone()

    def registrar(self, pista, direccion):
        pat, conf = pista.patente()
        ahora = dt.datetime.now()
        u = self.ultimo(pat)
        if u and u[0] == direccion and (ahora - dt.datetime.fromisoformat(u[1])).total_seconds() < self.enfriamiento:
            log.info("ignorado (repetido) %s %s", formatear(pat), direccion)
            return None
        ruta = None
        if self.capturas is not None and pista.mejor_recorte is not None:
            ruta = str(self.capturas / f"{ahora:%Y%m%d_%H%M%S}_{pat}_{direccion}.jpg")
            cv2.imwrite(ruta, pista.mejor_recorte)
        self.db.execute("INSERT INTO eventos (ts, patente, formato, direccion, confianza, lecturas, captura) "
                        "VALUES (?,?,?,?,?,?,?)", (ahora.isoformat(timespec="seconds"), pat, pista.formatos.get(pat),
                                                   direccion, round(conf, 3), pista.n_lecturas, ruta))
        self.db.commit()
        log.info("%-6s %-10s votos=%.0f%% lecturas=%d", direccion, formatear(pat), conf * 100, pista.n_lecturas)
        return pat, direccion

    def dentro(self):
        """Patentes cuyo último evento es ENTRA."""
        return [r[0] for r in self.db.execute(
            "SELECT patente FROM eventos e WHERE direccion IN ('ENTRA','SALE') AND id = "
            "(SELECT MAX(id) FROM eventos WHERE patente=e.patente AND direccion IN ('ENTRA','SALE')) "
            "AND direccion='ENTRA'")]


# --------------------------------------------------------------------------- principal
def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--fuente", default="0", help="índice de webcam (0), URL rtsp:// o archivo de video")
    ap.add_argument("--ancho", type=int, default=1280)
    ap.add_argument("--alto", type=int, default=720)
    ap.add_argument("--headless", action="store_true", help="sin ventana (producción)")
    ap.add_argument("--modo", choices=["linea", "alternar"], default="linea",
                    help="linea: dirección por cruce de línea; alternar: ENTRA/SALE alternado según la BD")
    ap.add_argument("--linea", default="h:0.5:abajo",
                    help="h:0.5:abajo, v:0.4:derecha o x1,y1,x2,y2[:+|-] en fracciones")
    ap.add_argument("--banda-px", type=int, default=6, help="tolerancia a cada lado de la línea en píxeles (6)")
    ap.add_argument("--conf-min", type=float, default=0.8, help="confianza mínima del OCR por lectura")
    ap.add_argument("--min-lecturas", type=int, default=2, help="lecturas válidas mínimas para registrar")
    ap.add_argument("--siempre", action="store_true", help="procesar todos los cuadros aunque no haya movimiento")
    ap.add_argument("--db", default="eventos.db")
    ap.add_argument("--capturas", default="capturas", help="carpeta para recortes de la patente ('' = no guardar)")
    ap.add_argument("--enfriamiento", type=int, default=30, help="segundos para ignorar eventos repetidos")
    ap.add_argument("--detector", default="yolo-v9-t-384-license-plate-end2end")
    ap.add_argument("--ocr", default="cct-xs-v1-global-model")
    ap.add_argument("--diagnostico", action="store_true", help="registra cada lectura cruda del OCR")
    a = ap.parse_args()
    if a.banda_px < 0:
        ap.error("--banda-px debe ser >= 0")
    try:
        linea = LineaConteo.desde_texto(a.linea)
    except ValueError as exc:
        ap.error(f"Línea inválida: {exc}")

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s", datefmt="%H:%M:%S")
    logging.getLogger("open_image_models").setLevel(logging.WARNING)
    logging.getLogger("fast_alpr").setLevel(logging.WARNING)

    from fast_alpr import ALPR  # import tardío: carga los modelos ONNX

    fuente = int(a.fuente) if a.fuente.isdigit() else a.fuente
    cam = Camara(fuente, a.ancho, a.alto)
    alpr = ALPR(detector_model=a.detector, ocr_model=a.ocr)
    reg = Registro(a.db, a.capturas or None, a.enfriamiento)
    mov = DetectorMovimiento()
    seguidor = None
    t_fps, n_fps, fps = time.time(), 0, 0.0
    log.info("Iniciado. Fuente=%s modo=%s db=%s", a.fuente, a.modo, a.db)

    VENTANA = "control_patente"
    boton = {"caja": (0, 0, 0, 0), "cerrar": False}
    if not a.headless:
        cv2.namedWindow(VENTANA, cv2.WINDOW_NORMAL | cv2.WINDOW_KEEPRATIO | cv2.WINDOW_GUI_NORMAL)
        cv2.resizeWindow(VENTANA, 1280, 720)
        cv2.moveWindow(VENTANA, 0, 0)

        def click(evento, x, y, *_):
            x1, y1, x2, y2 = boton["caja"]
            if evento == cv2.EVENT_LBUTTONDOWN and x1 <= x <= x2 and y1 <= y <= y2:
                boton["cerrar"] = True

        cv2.setMouseCallback(VENTANA, click)

    def cerrar_pista(p, w, h):
        pat, _ = p.patente()
        if not pat or p.n_lecturas < a.min_lecturas or p.cruce.contado:
            return
        if a.modo == "alternar":
            u = reg.ultimo(pat)
            reg.registrar(p, "SALE" if u and u[0] == "ENTRA" else "ENTRA")
        else:
            log.info("visto sin cruzar la línea: %s (%d lecturas)", formatear(pat), p.n_lecturas)


    def atender():
        if a.headless:
            return False
        tecla = tecla_ventana(VENTANA)
        return boton["cerrar"] or tecla in (ord("q"), 27)

    try:
        for n, cuadro in enumerate(cam.cuadros(atender), start=1):
            h, w = cuadro.shape[:2]
            if seguidor is None:
                seguidor = Seguidor(w, h)
            t = n / cam.fps_fuente if cam.es_archivo else time.monotonic()

            detecciones = []
            activo = a.siempre or bool(seguidor.pistas) or mov.hay_movimiento(cuadro)
            if activo:
                for r in alpr.predict(cuadro):
                    b = r.detection.bounding_box
                    caja = (b.x1, b.y1, b.x2, b.y2)
                    pat = fmt = None
                    conf = 0.0
                    if r.ocr and r.ocr.text:
                        c = r.ocr.confidence
                        conf = float(np.mean(c)) if isinstance(c, (list, tuple, np.ndarray)) else float(c)
                        if conf >= a.conf_min:
                            pat, fmt, _ = corregir(r.ocr.text)
                        if a.diagnostico:
                            log.info("lectura: %-10s conf=%.2f det=%.2f ancho=%dpx -> %s", r.ocr.text, conf,
                                     r.detection.confidence, b.x2 - b.x1, formatear(pat) or "descartada")
                    rec = cuadro[max(0, b.y1):b.y2, max(0, b.x1):b.x2].copy() if pat else None
                    detecciones.append((caja, pat, fmt, conf, rec))

            for p in seguidor.asociar(detecciones, t):
                cerrar_pista(p, w, h)

            # cruces de línea
            if a.modo == "linea":
                for p in seguidor.pistas:
                    if p.t_ult != t:
                        continue
                    pat, _ = p.patente()
                    d = linea.actualizar(p.cruce, p.centro, w, h, banda=a.banda_px,
                                         confirmado=bool(pat) and p.n_lecturas >= a.min_lecturas)
                    if d:
                        reg.registrar(p, d)

            n_fps += 1
            if time.time() - t_fps >= 2:
                fps, n_fps, t_fps = n_fps / (time.time() - t_fps), 0, time.time()
                if a.headless:
                    log.debug("%.1f FPS", fps)

            if not a.headless:
                vis = cuadro.copy()
                if a.modo == "linea":
                    linea.dibujar(vis, banda=a.banda_px)
                for p in seguidor.pistas:
                    x1, y1, x2, y2 = map(int, p.caja)
                    pat, cv = p.patente()
                    color = (0, 255, 0) if pat else (0, 165, 255)
                    cv2.rectangle(vis, (x1, y1), (x2, y2), color, 2)
                    txt = f"#{p.id} {formatear(pat) if pat else '...'} {cv*100:.0f}% ({p.n_lecturas})"
                    cv2.putText(vis, txt, (x1, max(20, y1 - 8)), cv2.FONT_HERSHEY_SIMPLEX, 0.7, color, 2)
                    pts = np.array(p.centros, np.int32)
                    if len(pts) > 1:
                        cv2.polylines(vis, [pts], False, color, 1)
                dentro = reg.dentro()
                cv2.putText(vis, f"{fps:.1f} FPS  {'ANALIZANDO' if activo else 'reposo'}  dentro: {len(dentro)}",
                            (10, 28), cv2.FONT_HERSHEY_SIMPLEX, 0.8, (255, 255, 255), 2)
                for i, pd in enumerate(dentro[-8:]):
                    cv2.putText(vis, formatear(pd), (10, 60 + 26 * i), cv2.FONT_HERSHEY_SIMPLEX, 0.7, (0, 255, 0), 2)
                bx2, by1 = w - 10, 10
                boton["caja"] = (bx2 - 150, by1, bx2, by1 + 50)
                cv2.rectangle(vis, boton["caja"][:2], boton["caja"][2:], (0, 0, 200), -1)
                cv2.putText(vis, "CERRAR", (bx2 - 135, by1 + 35), cv2.FONT_HERSHEY_SIMPLEX, 1.0, (255, 255, 255), 2)
                cv2.imshow(VENTANA, vis)
                if atender():
                    break
    except KeyboardInterrupt:
        pass
    finally:
        if seguidor:
            for p in seguidor.pistas:
                cerrar_pista(p, 0, 0)
        cam.cerrar()
        if not a.headless:
            cv2.destroyAllWindows()
        log.info("Terminado. Dentro ahora: %s", ", ".join(formatear(p) for p in reg.dentro()) or "nadie")


if __name__ == "__main__":
    main()
