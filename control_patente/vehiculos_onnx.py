# SPDX-License-Identifier: GPL-3.0-only
"""Comparación en CPU de la demo YOLOv5s del SDK y YOLO COCO con salida [1,84,N]."""
import cv2
import numpy as np
import onnxruntime as ort

from .vehiculos import CLASES_VEHICULO, DecodificadorV5, preparar_v5


class DetectorONNX:
    def __init__(self, modelo, conf=0.35, letterbox=False, post=None):
        opciones = ort.SessionOptions()
        opciones.intra_op_num_threads = 2

        def cpu(ruta):
            return ort.InferenceSession(str(ruta), opciones, providers=["CPUExecutionProvider"])

        self.conf, self.v5 = conf, None
        self.post = cpu(post) if post else None
        self.npu = str(modelo).lower().endswith(".nb")
        if self.npu:
            from .npu import RedNPU
            self.red = RedNPU(str(modelo))
            entrada, = self.red.entradas
            if not post or entrada.dims != [640, 384, 3, 1] or entrada.dtype != np.uint8:
                raise ValueError("El cuerpo A733 requiere RGB uint8 NCHW 640x384 y --postproceso")
            self.ancho, self.alto = 640, 384
            formas = [tuple(s.dims[::-1]) for s in self.red.salidas]
        else:
            self.red = cpu(modelo)
            entrada, = self.red.get_inputs()
            self._validar_entrada(entrada)
            self.alto, self.ancho = entrada.shape[2:]
            self.nombre = entrada.name
            formas = [tuple(s.shape) for s in self.red.get_outputs()]
        if self.post:
            self.por_forma = {tuple(e.shape): e.name for e in self.post.get_inputs()}
            if len(formas) != 6 or len(self.por_forma) != 6 or set(formas) != set(self.por_forma):
                raise ValueError("Las seis salidas del cuerpo no coinciden con el postproceso")
        salidas = (self.post or self.red).get_outputs()
        por_forma = {tuple(s.shape): s.name for s in salidas}
        formas_v5 = [(1, 3, n, n, 85) for n in (80, 40, 20)]
        self.letterbox = letterbox
        if not post and self.alto == self.ancho == 640 and all(f in por_forma for f in formas_v5):
            self.v5 = DecodificadorV5(conf)
            self.cabezas = [por_forma[f] for f in formas_v5]
        elif len(salidas) != 1 or len(salidas[0].shape) != 3 or salidas[0].shape[:2] != [1, 84]:
            raise ValueError("Usa yolov5s-sim del SDK o YOLO COCO [1,84,N] sin NMS ni end2end")

    @staticmethod
    def _validar_entrada(entrada):
        if (entrada.type != "tensor(float)" or len(entrada.shape) != 4 or entrada.shape[:2] != [1, 3]
                or not all(isinstance(d, int) and d > 0 for d in entrada.shape[2:])):
            raise ValueError("Se requiere una entrada FP32 fija [1,3,alto,ancho]")

    def detectar(self, bgr):
        h, w = bgr.shape[:2]
        if self.v5:
            imagen, region = preparar_v5(bgr, 640, self.letterbox)
            tensor = cv2.dnn.blobFromImage(imagen, 1 / 255, swapRB=True)
            return self.v5(self.red.run(self.cabezas, {self.nombre: tensor}), w, h, region)
        escala = min(self.ancho / w, self.alto / h)
        nw, nh = max(1, round(w * escala)), max(1, round(h * escala))
        x, y = (self.ancho - nw) // 2, (self.alto - nh) // 2
        img = np.full((self.alto, self.ancho, 3), 114, dtype=np.uint8)
        img[y:y + nh, x:x + nw] = cv2.resize(bgr, (nw, nh))
        if getattr(self, "gpu", False):
            self.red.setInput(cv2.dnn.blobFromImage(img, 1 / 255, swapRB=True))
            salidas = [self.red.forward()]
            if not cv2.ocl.useOpenCL():
                raise RuntimeError("OpenCL se desactivó durante la inferencia")
        elif self.npu:
            salidas = self.red.ejecutar(cv2.cvtColor(img, cv2.COLOR_BGR2RGB).transpose(2, 0, 1))
        else:
            tensor = cv2.dnn.blobFromImage(img, 1 / 255, swapRB=True)
            salidas = self.red.run(None, {self.nombre: tensor})
        if self.post:
            salidas = self.post.run(None, {self.por_forma[s.shape]: s for s in salidas})
        pred = salidas[0][0].T
        # Filtrar antes de NMS, conservando la clase más probable entre las 80.
        pred = pred[pred[:, 4:].max(axis=1) > self.conf]
        ids = pred[:, 4:].argmax(axis=1)
        usar = np.isin(ids, list(CLASES_VEHICULO))
        if not usar.any():
            return []
        pred, ids = pred[usar], ids[usar]
        confs = pred[:, 4:].max(axis=1).tolist()
        cajas = pred[:, :4].copy()
        cajas[:, :2] -= cajas[:, 2:] / 2
        indices = cv2.dnn.NMSBoxesBatched(cajas.tolist(), confs, ids.tolist(), self.conf, 0.45)
        res = []
        for i in np.asarray(indices).flatten():
            izq, arriba, bw, bh = cajas[i].tolist()
            x1, y1 = max(0, (izq - x) * w / nw), max(0, (arriba - y) * h / nh)
            x2, y2 = min(w, (izq + bw - x) * w / nw), min(h, (arriba + bh - y) * h / nh)
            if x2 > x1 and y2 > y1:
                res.append((x1, y1, x2, y2, confs[i], int(ids[i])))
        return res


class DetectorOpenCL(DetectorONNX):
    """Prueba experimental de OpenCV DNN. Algunas capas pueden ejecutarse en CPU."""
    gpu = True
    post = v5 = None
    ancho, alto = 640, 384

    def __init__(self, modelo, conf=0.35):
        cv2.ocl.setUseOpenCL(True)
        if not cv2.ocl.useOpenCL():
            raise RuntimeError("OpenCL no está disponible en este sistema")
        dispositivo = cv2.ocl.Device_getDefault()
        if not dispositivo.type() & cv2.ocl.Device_TYPE_GPU:
            raise RuntimeError("El dispositivo OpenCL no es GPU")
        if cv2.dnn.DNN_TARGET_OPENCL not in cv2.dnn.getAvailableTargets(cv2.dnn.DNN_BACKEND_OPENCV):
            raise RuntimeError("Este OpenCV DNN no ofrece OpenCL")
        self.dispositivo = dispositivo.name()
        self.conf = conf
        self.red = cv2.dnn.readNetFromONNX(str(modelo))
        self.red.setPreferableBackend(cv2.dnn.DNN_BACKEND_OPENCV)
        self.red.setPreferableTarget(cv2.dnn.DNN_TARGET_OPENCL)
