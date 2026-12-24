# -*- coding: utf-8 -*-
"""Pruebas básicas sin conexión, con datos inventados: python -m unittest pruebas"""
import os, tempfile, unittest
from unittest import mock
import numpy as np
from PIL import Image
import aves_migratorias as am
import armar_cuaderno


def datos_falsos():
    """Especie que cría en Nueva York (semanas 18-36) y pasa el invierno en RD, igual de abundante en los dos sitios,
    pero con 50 veces más observadores en Nueva York. Unas pocas se quedan allí todo el año."""
    r = np.random.default_rng(0); f, e = [], []
    for k in range(52):
        for la, lo, gente, tasa in ((41, -74, 50000, 0.10 if 18 <= k < 36 else 0.02), (18.9, -70.5, 1000, 0 if 18 <= k < 36 else 0.10)):
            for _ in range(20):
                a, o = la + r.normal(0, 0.4), lo + r.normal(0, 0.4)
                e.append((a, o, k, gente / 20)); f.append((a, o, k, gente / 20 * tasa))
    f, e = np.array(f), np.array(e); f = f[f[:, 3] > 0]
    d = lambda q: {"lat": q[:, 0], "lon": q[:, 1], "sem": q[:, 2].astype(int), "n": q[:, 3]}
    return dict(d(f), esfuerzo=d(e), anios=(2018, 2025), taxonKey=None)


class Pruebas(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.d = datos_falsos(); cls.enc = am.encuadre_auto(cls.d, 270, 480)

    def test_rd_dentro_del_mapa_y_sobre_la_tarjeta(self):
        for W, H in ((1080, 1920), (1920, 1080), (720, 1280)):
            x, y = am.encuadre_auto(self.d, W, H).a_px(-70.5, 18.9)
            self.assertTrue(0 < x < W)
            self.assertTrue(0 < y < (am._medidas_tarjeta(W, H)[4] if H > W else H))
            if W > H:
                g = am.zona_grafico(W, H); self.assertGreater(x, g[0] + g[2])

    def test_la_correccion_equilibra_los_observadores(self):
        def en_rd(corregir):
            q = am.densidades_semanales(self.d, self.enc, corregir=corregir)
            D = q["D"][2]; f = np.arange(D.shape[0])
            y = (f + 0.5 - q["pad"]) * q["celda"]
            corte = float(self.enc.a_px(-72.0, 30.0)[1])
            return D[y > corte].sum()
        self.assertLess(en_rd(False), 0.3); self.assertGreater(en_rd(True), 0.5)

    def test_ciclo_y_sin_pasarse(self):
        q = am.densidades_semanales(self.d, self.enc)
        T = am.trayectorias(q, n=300); P = T["pos"]
        np.testing.assert_array_equal(P[0], P[52])
        cero = np.zeros((300, 2)); pos = lambda s: am.posicion_en(T, s, cero, amp=0)
        np.testing.assert_allclose(pos(0.0), pos(52.0), atol=1e-3)
        for k in (17, 20, 36):
            lo, hi = np.minimum(P[k], P[k + 1]) - 1e-2, np.maximum(P[k], P[k + 1]) + 1e-2
            for t in (0.2, 0.5, 0.9):
                self.assertTrue(((pos(k + t) >= lo) & (pos(k + t) <= hi)).all())

    def test_gbif_incompleto_da_error_y_no_se_guarda(self):
        def falla(params, k):
            if k == 7:
                raise RuntimeError("caído")
            return np.zeros((1, 4))
        with tempfile.TemporaryDirectory() as t, mock.patch.object(am, "_teselas_semana", falla):
            with self.assertRaises(RuntimeError):
                am._descargar_semanas({}, os.path.join(t, "x.npz"), None, "prueba")
            self.assertEqual(os.listdir(t), [])

    def test_ffmpeg_que_falla_da_error(self):
        T = am.trayectorias(am.densidades_semanales(self.d, self.enc), n=50)
        with self.assertRaises(RuntimeError):
            am.render_video(T, self.enc, np.zeros((480, 270, 3), np.float32), Image.new("RGBA", (270, 480)),
                            "/no/existe/x.mp4", segundos=0.2)

    def test_grupos_y_especies(self):
        self.assertEqual([n for l in am.GRUPOS.values() for n in l], list(am.ESPECIES))
        self.assertEqual(len({v[0] for v in am.ESPECIES.values()}), len(am.ESPECIES))

    def test_primavera_cabe(self):
        """El texto de la estación no toca el borde derecho de su capa."""
        fila = np.asarray(am.capa_reloj(1080, 1920, 100, "."))[60:125, -8:, 3]
        self.assertEqual(int(fila.max()), 0)

    def test_cuaderno_al_dia(self):
        self.assertEqual(armar_cuaderno.main(revisar=True), 0)


if __name__ == "__main__":
    unittest.main()
