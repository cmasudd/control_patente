import unittest
from unittest.mock import patch
from tempfile import TemporaryDirectory
from pathlib import Path
from types import SimpleNamespace
import cv2
import numpy as np
from validar_webcam import clasificar, grabar, revisar, LineaConteo


class Validacion(unittest.TestCase):
    def test_prioridades(self):
        def fila(error, fps, cpu, n=10):
            return dict(error_totales=error, fps_total=fps, cpu_ms_cuadro=cpu, cuadros=n)
        orden = [fila(0, 16, 2), fila(0, 30, 4), fila(0, 14, 1), fila(1, 40, 1)]
        self.assertEqual(clasificar([fila(0, 50, 1, 8), *reversed(orden)], 10, 15), orden)

    def test_camara_y_revision(self):
        with TemporaryDirectory() as d:
            linea = LineaConteo()
            with patch.object(cv2, "VideoCapture") as cam, patch("validar_webcam.time.monotonic", side_effect=[0, .3, .6, 1]):
                cam.return_value.get.return_value = 3
                cam.return_value.read.return_value = True, np.zeros((240, 320, 3), np.uint8)
                ruta, n, fps = grabar(SimpleNamespace(camara=0, headless=True, segundos=1), Path(d), linea)
            self.assertEqual(n, 3)
            with patch.object(cv2, "imshow"), patch.object(cv2, "destroyAllWindows"), patch.object(
                    cv2, "waitKey", side_effect=[101, 115, 101, 122, 13]):
                self.assertEqual(revisar(ruta, linea, fps), [1, 1])
