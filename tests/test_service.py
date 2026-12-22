# SPDX-License-Identifier: GPL-3.0-or-later
import subprocess
import unittest
from unittest import mock

from gi.repository import GLib

from assistant import service


class Retour:
    def __init__(self): self.erreur = self.valeur = None
    def return_value(self, v): self.valeur = v
    def return_dbus_error(self, _nom, texte): self.erreur = texte


class TestService(unittest.TestCase):
    def setUp(self):
        self.s = service.Service.__new__(service.Service)
        self.s.lien = self.s.proprietaire = self.s.guet = None
        self.s.autorise = lambda _e: True

    def appeler(self, methode, args=None, de=":1.1"):
        r = Retour()
        self.s.appel(None, de, "", "", methode, args, r)
        return r

    def test_non_autorise(self):
        self.s.autorise = lambda _e: False
        with mock.patch.object(service, "supprimer_orphelines") as f:
            self.assertEqual(self.appeler("Nettoyer").erreur, "non autorisé")
            f.assert_not_called()

    def test_autre_programme_refuse(self):
        self.s.proprietaire = ":1.9"
        self.assertIn("déjà en cours", self.appeler("Liberer").erreur)

    def test_delai_depasse_repond_quand_meme(self):
        faux = mock.Mock()
        faux.return_value.ouvrir.side_effect = subprocess.TimeoutExpired("iptables", 10)
        with mock.patch.object(service, "Lien", faux):
            r = self.appeler("Preparer", GLib.Variant("(ss)", ("p2p-wlo1-0", "02:00:00:00:00:01")))
        self.assertTrue(r.erreur)
        self.assertIsNone(self.s.lien)

    def test_entrees_invalides(self):
        for i, m in (("wlo1", "02:00:00:00:00:01"), ("p2p-a-0;id", "x"), ("../etc", "x"), ("", "")):
            self.assertTrue(self.appeler("Preparer", GLib.Variant("(ss)", (i, m))).erreur)
            self.assertTrue(self.appeler("Proteger", GLib.Variant("(ss)", (i, m))).erreur)


if __name__ == "__main__":
    unittest.main()
