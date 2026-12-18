# SPDX-License-Identifier: GPL-3.0-only
import sqlite3
import unittest

from control_patente import conteo, estado, exportar


class PruebaClases(unittest.TestCase):
    def test_marcador_por_tipo(self):
        c = conteo.clases_en_cero()
        self.assertEqual(list(c), ["auto", "moto", "bus", "camion"])
        conteo.sumar_clase(c, "camion", "ENTRA")
        conteo.sumar_clase(c, "camion", "SALE", 2)
        conteo.sumar_clase(c, None, "ENTRA")
        self.assertEqual(c["camion"], [1, 2])
        self.assertEqual(c["?"], [1, 0])
        self.assertEqual(conteo.texto_clases({"auto": [3, 1], "camion": [0, 2]}), "autos 3/1, camiones 0/2")

    def test_resumen_diario_por_tipo(self):
        db = sqlite3.connect(":memory:")
        db.execute("CREATE TABLE conteos (id INTEGER PRIMARY KEY, ts TEXT, direccion TEXT, clase TEXT,"
                   " vehiculo_id INTEGER, patente TEXT, captura TEXT)")
        db.executemany("INSERT INTO conteos (ts, direccion, clase) VALUES (?,?,?)",
                       [("2026-12-18T10:00:00", "ENTRA", "auto"), ("2026-12-18T10:01:00", "SALE", "auto"),
                        ("2026-12-18T10:02:00", "ENTRA", "moto"), ("2026-12-18T10:03:00", "ENTRA", "bus")])
        d = exportar.resumen(db)["2026-12-18"]
        self.assertEqual((d["ENTRA"], d["SALE"]), (3, 1))
        self.assertEqual(d["clases"], {"auto": [1, 1], "moto": [1, 0], "bus": [1, 0], "camion": [0, 0]})

    def test_linea_remota(self):
        e = dict(t=0, cada=5, entra=3, sale=1, fps=10.0, clases={"auto": [2, 1], "camion": [1, 0]})
        self.assertIn("a2/1 c1/0", estado.linea(e, ahora=0))


if __name__ == "__main__":
    unittest.main()
