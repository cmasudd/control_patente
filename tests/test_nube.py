# SPDX-License-Identifier: GPL-3.0-only
import sqlite3
import unittest

from control_patente import nube


class NubeFalsa:
    def __init__(self):
        self.puestos = []

    def poner(self, ruta, valor):
        self.puestos.append((ruta, valor))


def base(filas):
    db = sqlite3.connect(":memory:")
    db.execute("CREATE TABLE conteos (id INTEGER PRIMARY KEY, ts TEXT, direccion TEXT, clase TEXT,"
               " vehiculo_id INTEGER, patente TEXT, captura TEXT)")
    db.executemany("INSERT INTO conteos (ts, direccion, clase, patente) VALUES (?,?,?,'AB1234')", filas)
    return db


class PruebaNube(unittest.TestCase):
    def test_totales(self):
        db = base([("2026-12-18T09:00:00", "ENTRA", "auto"), ("2026-12-18T09:05:00", "SALE", "auto"),
                   ("2026-12-18T10:00:00", "ENTRA", "camion"), ("2026-12-19T08:00:00", "ENTRA", "moto"),
                   ("2026-12-17T23:00:00", "ENTRA", "auto")])
        t = nube.totales_por_dia(db, desde="2026-12-18")
        self.assertEqual(sorted(t), ["2026-12-18", "2026-12-19"])
        self.assertEqual(t["2026-12-18"]["auto"], {"entra": 1, "sale": 1})
        self.assertEqual(t["2026-12-18"]["camion"], {"entra": 1, "sale": 0})
        self.assertEqual(t["2026-12-18"]["total"], {"entra": 2, "sale": 1})
        self.assertEqual(t["2026-12-19"]["bus"], {"entra": 0, "sale": 0})
        self.assertNotIn("AB1234", repr(t))  # nunca sube patentes
        self.assertEqual(list(nube.totales_por_dia(db, dias=["2026-12-19"])), ["2026-12-19"])

    def test_solo_sube_cambios(self):
        db = base([("2026-12-18T09:00:00", "ENTRA", "auto")])
        f, enviado = NubeFalsa(), {}
        self.assertEqual(nube.sincronizar(db, f, "camara01", "", enviado), 1)
        self.assertEqual(f.puestos[0][0], "conteos/camara01/2026-12-18")
        self.assertIn("actualizado", f.puestos[0][1])
        self.assertEqual(nube.sincronizar(db, f, "camara01", "", enviado), 0)
        db.execute("INSERT INTO conteos (ts, direccion, clase) VALUES ('2026-12-18T10:00:00','SALE','bus')")
        self.assertEqual(nube.sincronizar(db, f, "camara01", "", enviado), 1)
        self.assertEqual(f.puestos[-1][1]["bus"], {"entra": 0, "sale": 1})


if __name__ == "__main__":
    unittest.main()
