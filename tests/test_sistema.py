# SPDX-License-Identifier: GPL-3.0-only
import unittest
from unittest.mock import patch

from control_patente.sistema import resumen_sistema


class PruebasSistema(unittest.TestCase):
    @patch("control_patente.sistema.temperatura", return_value=72.6)
    @patch("control_patente.sistema.shutil.disk_usage", return_value=(9 << 30, 7 << 30, 1 << 30))
    def test_espacio_disponible(self, uso, cpu):
        self.assertEqual(resumen_sistema("fotos"), "CPU 72.6 C   Disco 88%   1.0 GiB libres")
        uso.assert_called_once_with("fotos")

    @patch("control_patente.sistema.temperatura", return_value=None)
    @patch("control_patente.sistema.shutil.disk_usage", side_effect=OSError)
    def test_sin_datos(self, uso, cpu):
        self.assertEqual(resumen_sistema("fotos"), "CPU -- C   Disco --")
