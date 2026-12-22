# SPDX-License-Identifier: GPL-3.0-or-later
import unittest
from unittest import mock

from ecran_tv import raccourci as r


class Faux(dict):
    def get_strv(self, c): return self.get(c, [])
    set_strv = set_string = dict.__setitem__
    def get_string(self, c): return self.get(c, "")


class TestRaccourci(unittest.TestCase):
    def jouer(self, existants):
        objets = {c: Faux(binding=b, name="autre") for c, b in existants.items()}
        g = Faux({"custom-keybindings": list(existants)})
        with mock.patch.object(r.Gio.Settings, "sync"):
            ok, _ = r.activer(g, lambda c: objets.setdefault(c, Faux()))
        return ok, g["custom-keybindings"], objets

    def test_conserve_les_autres(self):
        ok, liste, objets = self.jouer({"/a/": "<Super>e"})
        self.assertEqual((ok, liste), (True, ["/a/", r.CHEMIN]))
        self.assertEqual(objets[r.CHEMIN]["binding"], "<Super>k")
        self.assertEqual(objets["/a/"]["binding"], "<Super>e")

    def test_deja_pris(self):
        ok, liste, _ = self.jouer({"/a/": "<Super>K"})
        self.assertEqual((ok, liste), (False, ["/a/"]))

    def test_repetable(self):
        ok, liste, _ = self.jouer({r.CHEMIN: "<Super>k"})
        self.assertEqual((ok, liste), (True, [r.CHEMIN]))


if __name__ == "__main__":
    unittest.main()
