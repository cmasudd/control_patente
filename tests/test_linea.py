# SPDX-License-Identifier: GPL-3.0-only
import tempfile
import unittest
from pathlib import Path

from control_patente.conteo import Seguidor
from control_patente.linea import EstadoCruce, LineaConteo


class PruebasLinea(unittest.TestCase):
    def setUp(self):
        self.linea = LineaConteo.desde_texto("0.25,0.5,0.75,0.5:+")

    def pasos(self, puntos, minimo=1, banda=6):
        estado = EstadoCruce()
        return [self.linea.actualizar(estado, p, 200, 100, banda=banda, confirmado=i >= minimo)
                for i, p in enumerate(puntos, 1)]

    def test_un_evento_por_pista(self):
        self.assertEqual(self.pasos([(100, 25), (100, 75), (100, 25)]), [None, "ENTRA", None])
        self.assertEqual(self.pasos([(100, 75), (100, 25)]), [None, "SALE"])
        self.linea.invertir()
        self.assertEqual(self.pasos([(100, 75), (100, 25)]), [None, "ENTRA"])

    def test_inicio_en_banda_y_vibracion(self):
        ys = [50, 53, 65, 49, 50, 44, 54, 65]
        self.assertEqual(self.pasos([(100, y) for y in ys]), [None] * len(ys))

    def test_tocar_y_volver_no_es_cruzar(self):
        self.assertEqual(self.pasos([(80, 30), (80, 50), (80, 30)], banda=0), [None] * 3)

    def test_cruce_temprano_espera_confirmacion(self):
        self.assertEqual(self.pasos([(100, 30), (100, 70), (180, 80)], minimo=3), [None, None, "ENTRA"])

    def test_salto_aislado_antes_de_confirmar(self):
        self.assertEqual(self.pasos([(100, 30), (100, 70), (100, 30)], minimo=3), [None] * 3)

    def test_entrar_por_un_extremo_despues_de_cruzar_fuera(self):
        self.assertEqual(self.pasos([(49, 30), (49, 70), (120, 80)]), [None] * 3)

    def test_interseccion_dentro_aunque_ambos_centros_queden_fuera(self):
        self.assertEqual(self.pasos([(20, 20), (180, 80)]), [None, "ENTRA"])

    def test_trayectoria_curva_en_banda(self):
        # El segmento entre los dos centros lejanos sugeriría un cruce falso.
        puntos = [(100, 25), (10, 48), (10, 52), (100, 75)]
        self.assertEqual(self.pasos(puntos), [None] * 4)
        puntos = [(10, 25), (100, 48), (100, 52), (10, 75)]
        self.assertEqual(self.pasos(puntos), [None, None, None, "ENTRA"])

    def test_diagonal_en_rectangulo(self):
        self.linea = LineaConteo((0, 0), (1, 1))
        self.assertAlmostEqual(self.linea.distancia((100, 60), 200, 100), 20 / 5**0.5)
        self.assertEqual(self.pasos([(100, 60), (100, 40)]), [None, "SALE"])

    def test_sentido_y_config_anterior(self):
        for spec, inicio, fin in [("v:0.5:derecha", (60, 50), (130, 50)),
                                  ("v:0.5:izquierda", (130, 50), (60, 50)),
                                  ("h:0.5:arriba", (100, 75), (100, 25)),
                                  ("h:0.5:abajo", (100, 25), (100, 75))]:
            with self.subTest(spec=spec), tempfile.TemporaryDirectory() as carpeta:
                ruta = Path(carpeta) / "linea.json"
                LineaConteo.desde_texto(spec).guardar(ruta)
                self.linea = LineaConteo.cargar(ruta, "")
                self.assertEqual(self.pasos([inicio, fin]), [None, "ENTRA"])

    def test_rechaza_segmentos_invalidos(self):
        for spec in ("h:0.5:derecha", "v:nan:derecha", "0,0,0,0", "0,0,1,2", "0,0,1,1:x"):
            with self.subTest(spec=spec), self.assertRaises(ValueError):
                LineaConteo.desde_texto(spec)

    def test_vehiculo_nuevo_no_hereda_cruce_de_pista_vencida(self):
        seg = Seguidor()
        seg.actualizar([(60, 10, 140, 70, 0.9, 2)], 0)
        anterior = seg.vehiculos[0]
        self.linea.actualizar(anterior.cruce, anterior.centro, 200, 100)
        self.assertEqual(seg.actualizar([(60, 30, 140, 90, 0.9, 2)], 1), [anterior])
        nuevo = seg.vehiculos[0]
        self.assertIsNone(self.linea.actualizar(nuevo.cruce, nuevo.centro, 200, 100))
