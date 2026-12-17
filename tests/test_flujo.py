# SPDX-License-Identifier: GPL-3.0-only
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import cv2
import numpy as np

from control_patente.conteo import LectorPatentes, RegistroConteo, Seguidor, Vehiculo
from control_patente.leer_pendientes import procesar
from control_patente.linea import LineaConteo
from control_patente.vehiculos import DecodificadorV5, preparar_v5


class PruebasFlujo(unittest.TestCase):
    def test_cambio_de_clase_y_dos_carriles(self):
        seg = Seguidor()
        linea = LineaConteo.desde_texto("v:0.5:derecha")
        eventos = []
        for i, x in enumerate([30, 50, 70]):
            seg.actualizar([(x - 20, 10, x + 20, 40, 0.8, 2),
                            (x - 19, 10, x + 20, 40, 0.6, 7),
                            (80 - x, 50, 120 - x, 80, 0.9, 2)], i / 15)
            self.assertEqual(len(seg.vehiculos), 2)
            for v in seg.vehiculos:
                d = linea.actualizar(v.cruce, v.centro, 100, 100, confirmado=v.visto >= 3)
                if d:
                    eventos.append(d)
        self.assertCountEqual(eventos, ["ENTRA", "SALE"])

    def test_caja_lejana_no_hereda_la_pista(self):
        seg = Seguidor()
        seg.actualizar([(0, 0, 150, 120, 0.8, 2)], 0)
        seg.actualizar([(80, 60, 100, 80, 0.9, 2)], 0.1)
        self.assertEqual(len(seg.vehiculos), 2)

    def test_foto_sin_ocr_y_reintento_sin_duplicar_eventos(self):
        reg = RegistroConteo(":memory:")
        self.addCleanup(reg.db.close)
        v = Vehiculo((0, 0, 50, 30), 2, 1, 0)
        fila = reg.contar(v, "ENTRA")
        with tempfile.TemporaryDirectory() as carpeta, patch("control_patente.conteo.crear_lector") as crear:
            lector = LectorPatentes(reg, carpeta, ejecutar_ocr=False)
            lector.start()
            lector.enviar(fila, np.full((30, 50, 3), 120, np.uint8))
            lector.cerrar()
            crear.assert_not_called()
            ruta, pat = reg.db.execute("SELECT captura, patente FROM conteos").fetchone()
            self.assertIsNone(pat)
            self.assertEqual(cv2.imread(ruta).shape, (30, 50, 3))
            with patch("control_patente.leer_pendientes.crear_lector"), \
                    patch("control_patente.leer_pendientes.leer", side_effect=[(None, 0), ("BBBB10", 0.97)]):
                self.assertEqual(procesar(reg.db), (1, 0))
                self.assertEqual(procesar(reg.db), (1, 1))
                self.assertEqual(procesar(reg.db), (0, 0))
            self.assertTrue(Path(ruta).is_file())
            self.assertEqual(reg.db.execute("SELECT id,direccion,patente FROM conteos").fetchall(),
                             [(fila, "ENTRA", "BBBB10")])

    def test_letterbox_y_coordenadas_originales(self):
        img = np.zeros((540, 960, 3), np.uint8)
        _, region = preparar_v5(img, 640, True)
        self.assertEqual(region, (0, 140, 640, 360))
        salidas = [np.full((1, 3, n, n, 85), -20, np.float32) for n in (80, 40, 20)]
        p = salidas[0][0, 0, 40, 40]
        p[:4] = 0
        p[4] = p[7] = 10
        deteccion, = DecodificadorV5(0.35)(salidas, 960, 540, region)
        self.assertAlmostEqual((deteccion[0] + deteccion[2]) / 2, 486)
        self.assertAlmostEqual((deteccion[1] + deteccion[3]) / 2, 276)
        self.assertEqual(deteccion[5], 2)
