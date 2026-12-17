# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 Centro C+ - Universidad del Desarrollo y autores (ver AUTHORS.md)
"""Línea de conteo libre (cualquier ángulo), con sentido de entrada configurable y guardado en JSON."""
import json
import math
import pathlib
from dataclasses import dataclass

import cv2
import numpy as np


@dataclass
class EstadoCruce:
    """Estado de una sola trayectoria. Se descarta al mover o invertir la línea."""

    anterior: tuple | None = None
    lado_estable: int = 0
    interseccion: bool = False
    pendiente: str | None = None
    contado: bool = False


class LineaConteo:
    """Segmento normalizado. El lado +1 queda abajo si p1→p2 va hacia la derecha.
    La flecha verde apunta al lado que cuenta como ENTRA."""

    def __init__(self, p1=(0.5, 0.05), p2=(0.5, 0.95), sentido=1):
        self.p1, self.p2, self.sentido = tuple(p1), tuple(p2), sentido
        if (len(self.p1) != 2 or len(self.p2) != 2 or self.p1 == self.p2
                or not all(0 <= v <= 1 for v in self.p1 + self.p2) or sentido not in (-1, 1)):
            raise ValueError("Se requieren dos puntos distintos en [0,1] y sentido +1 o -1")

    # ---- configuración
    @classmethod
    def desde_texto(cls, spec):
        """'v:0.5:derecha', 'h:0.6:abajo' o 'x1,y1,x2,y2[:+|-]' (fracciones)."""
        if spec.startswith(("h:", "v:")):
            o, pos, s = spec.split(":")
            if s not in (("derecha", "izquierda") if o == "v" else ("abajo", "arriba")):
                raise ValueError(f"Sentido inválido para {o}: {s}")
            pos = float(pos)
            if o == "v":
                lin = cls((pos, 0.02), (pos, 0.98))
                lin.sentido = lin._lado_de_vector((1, 0)) * (1 if s == "derecha" else -1)
            else:
                lin = cls((0.02, pos), (0.98, pos))
                lin.sentido = lin._lado_de_vector((0, 1)) * (1 if s == "abajo" else -1)
            return lin
        coords, sep, s = spec.partition(":")
        if sep and s not in ("+", "-"):
            raise ValueError("El sentido del segmento debe ser + o -")
        x1, y1, x2, y2 = map(float, coords.split(","))
        return cls((x1, y1), (x2, y2), -1 if s == "-" else 1)

    @classmethod
    def cargar(cls, ruta, por_defecto):
        p = pathlib.Path(ruta)
        if p.is_file():
            d = json.loads(p.read_text())
            return cls(d["p1"], d["p2"], d.get("sentido", 1))
        return cls.desde_texto(por_defecto)

    def guardar(self, ruta):
        pathlib.Path(ruta).write_text(json.dumps({"p1": self.p1, "p2": self.p2, "sentido": self.sentido}, indent=2))

    def invertir(self):
        self.sentido *= -1

    # ---- geometría
    def _lado_de_vector(self, v):
        dx, dy = self.p2[0] - self.p1[0], self.p2[1] - self.p1[1]
        return 1 if dx * v[1] - dy * v[0] > 0 else -1

    def _segmento(self, w, h):
        x, y = self.p1[0] * w, self.p1[1] * h
        return x, y, self.p2[0] * w - x, self.p2[1] * h - y

    def distancia(self, c, w, h):
        """Distancia perpendicular con signo, en píxeles, incluso en imágenes no cuadradas."""
        x, y, dx, dy = self._segmento(w, h)
        return (dx * (c[1] - y) - dy * (c[0] - x)) / math.hypot(dx, dy)

    def lado(self, c, w, h):
        return 1 if self.distancia(c, w, h) > 0 else -1

    def dentro_del_tramo(self, c, w, h, margen=0.0):
        x, y, dx, dy = self._segmento(w, h)
        t = ((c[0] - x) * dx + (c[1] - y) * dy) / (dx * dx + dy * dy)
        return -margen - 1e-9 <= t <= 1 + margen + 1e-9

    def actualizar(self, estado, centro, w, h, *, banda=6, confirmado=True):
        """Devuelve ENTRA/SALE una vez por pista al completar un cruce del segmento.

        La intersección se mide entre observaciones consecutivas. La banda a cada
        lado evita que pequeñas oscilaciones de la caja confirmen un cambio.
        """
        if estado.contado:
            return None
        d = self.distancia(centro, w, h)
        anterior = estado.anterior
        estado.anterior = centro
        if anterior is not None and estado.lado_estable:
            da = self.distancia(anterior, w, h)
            if da * estado.lado_estable >= 0 and d * estado.lado_estable < 0:
                t = da / (da - d)
                punto = tuple(a + t * (b - a) for a, b in zip(anterior, centro))
                estado.interseccion = self.dentro_del_tramo(punto, w, h)
        if abs(d) <= banda:
            return None
        lado = 1 if d > 0 else -1
        if lado != estado.lado_estable:
            if estado.pendiente:
                # Regresó al lado de origen antes del mínimo de observaciones.
                estado.pendiente = None
            elif estado.interseccion:
                estado.pendiente = self.direccion(estado.lado_estable, lado)
            estado.lado_estable = lado
        estado.interseccion = False
        if confirmado and estado.pendiente:
            estado.contado = True
            return estado.pendiente
        return None

    def direccion(self, lado_ini, lado_fin):
        return "ENTRA" if lado_fin == self.sentido else "SALE"

    # ---- dibujo
    def dibujar(self, img, color=(0, 200, 255), banda=0):
        h, w = img.shape[:2]
        a = (int(self.p1[0] * w), int(self.p1[1] * h))
        b = (int(self.p2[0] * w), int(self.p2[1] * h))
        # normal hacia el lado de ENTRA (en píxeles)
        dx, dy = b[0] - a[0], b[1] - a[1]
        n = np.array([-dy, dx], float) * self.sentido  # vector hacia el lado +1 es (-dy, dx)
        n /= np.linalg.norm(n) + 1e-9
        if banda > 2:
            for signo in (-1, 1):
                delta = np.rint(n * signo * banda).astype(int)
                cv2.line(img, tuple(a + delta), tuple(b + delta), (0, 135, 175), 1, cv2.LINE_AA)
        cv2.line(img, a, b, color, 3)
        cv2.circle(img, a, 7, color, -1)
        cv2.circle(img, b, 7, color, -1)
        m = np.array([(a[0] + b[0]) / 2, (a[1] + b[1]) / 2])
        L = 70
        ini, fin = tuple((m - n * L).astype(int)), tuple((m + n * L).astype(int))
        cv2.arrowedLine(img, ini, fin, (0, 255, 0), 4, tipLength=0.3)
        cv2.putText(img, "ENTRA", (fin[0] - 35, fin[1] + (25 if n[1] >= 0 else -12)), cv2.FONT_HERSHEY_SIMPLEX,
                    0.8, (0, 255, 0), 2)
        cv2.putText(img, "SALE", (ini[0] - 30, ini[1] + (-12 if n[1] >= 0 else 25)), cv2.FONT_HERSHEY_SIMPLEX,
                    0.7, (0, 140, 255), 2)
