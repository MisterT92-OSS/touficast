# SPDX-License-Identifier: GPL-3.0-or-later
import os
import tempfile
import unittest
from unittest import mock

from ecran_tv import lien


class TestRepos(unittest.TestCase):
    def test_repos_apres_diffusion(self):
        with tempfile.TemporaryDirectory() as d, \
                mock.patch.object(lien, "_fichier_repos", lambda: os.path.join(d, "fin")):
            self.assertEqual(lien.repos_restant("a"), 0)  # aucun fichier
            lien.noter_fin("a")
            self.assertAlmostEqual(lien.repos_restant("a"), lien.REPOS, delta=0.5)
            self.assertEqual(lien.repos_restant("b"), 0)  # autre écran : aucune attente
            for texte in ("", "abîmé", "nan", "inf", "nan a", "inf a", "-5 a", "9e99 a", "0 a", "a a a"):
                with open(os.path.join(d, "fin"), "w") as f:
                    f.write(texte)
                self.assertTrue(0 <= lien.repos_restant("a") <= lien.REPOS, texte)

    def test_frequences(self):
        self.assertIs(lien.frequences_possibles(5180)[0], lien.CLIENT)
        self.assertEqual(lien.frequences_possibles(2462)[0], 2462)
        for f in (6295, None):
            self.assertIs(lien.frequences_possibles(f)[0], lien.CLIENT)
            self.assertNotIn(None, lien.frequences_possibles(f))
        self.assertEqual(lien.frequences_possibles(5500)[0], 2437)


class FauxWpa:
    def __init__(self, fiche): self.fiche, self.recu = fiche, []
    def commande(self, c, _exiger=True):
        self.recu.append(c)
        return self.fiche if c.startswith("P2P_PEER") else "OK"


class TestEcrans(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        for nom, valeur in (("GLib.get_user_runtime_dir", lambda: d.name), ("frequence_wifi", lambda: 5180)):
            p = mock.patch.object(lien.GLib if "." in nom else lien, nom.split(".")[-1], valeur)
            p.start()
            self.addCleanup(p.stop)

    def lien(self, methodes, groupe="0x0", code=None):
        l = lien.Lien("02:00:00:00:00:01", lambda t: None, lambda: code)
        l.wpa = FauxWpa(f"02:00:00:00:00:01\nconfig_methods={methodes}\ngroup_capab={groupe}\n")
        return l

    def test_une_seule_diffusion(self):
        a, b = self.lien("0x188"), self.lien("0x188")
        a._verrouiller()
        with mock.patch.object(lien, "appel_assistant") as assistant:
            self.assertRaises(lien.EchecLien, b.ouvrir)
            assistant.assert_not_called()  # surtout, ne rien nettoyer chez l'autre
        a._deverrouiller()
        b._verrouiller()
        b._deverrouiller()

    def test_bouton(self):
        l = self.lien("0x188"); l._etudier()
        self.assertEqual((l._methode, l._rejoindre), ("pbc", False))

    def test_deja_point_d_acces(self):
        l = self.lien("0x80", "0x21"); l._etudier()
        self.assertTrue(l._rejoindre)

    def test_code(self):
        l = self.lien("0x8", code="12345670"); l._etudier()
        self.assertEqual(l._methode, "12345670 keypad")
        self.assertIn("P2P_PROV_DISC 02:00:00:00:00:01 display", l.wpa.recu)

    def test_code_invalide(self):
        for c in (None, "", "123", "1234 join", "1234\nP2P_FLUSH", "abcd", "١٢٣٤"):
            self.assertRaises(lien.EchecLien, self.lien("0x8", code=c)._etudier)

    def test_tirage_defavorable(self):
        """Statut 7 : attendre le retour de la TV, puis redemander."""
        l = self.lien("0x188"); l._ecouter = lambda: None
        l.nm = mock.Mock(); l.nm.etat.return_value = lien.CONFIG
        l._trouver = mock.Mock(return_value=True)
        suite = [["P2P-GO-NEG-FAILURE status=7"]]
        def evenements(_d):
            if l._trouver.called and not suite:
                suite.extend([["P2P-GROUP-STARTED p2p-wlo1-1 client"],
                              ["P2P-GO-NEG-SUCCESS role=client peer_iface=02:00:00:00:00:02"]])
            return iter(suite.pop() if suite else [])
        l._evenements = evenements
        self.assertEqual(l._negocier(lien.CLIENT), "02:00:00:00:00:02")
        self.assertEqual(sum(c.startswith("P2P_CONNECT") for c in l.wpa.recu), 2)

    def test_code_exige_malgre_le_bouton(self):
        """L'écran refuse le bouton (statut 10) : code demandé, puis accord."""
        l = self.lien("0x188", code="12345670"); etapes = []
        l.nm = mock.Mock(); l.nm.etat.return_value = lien.CONFIG
        suite = [["P2P-GO-NEG-FAILURE status=10"], [],
                 ["P2P-GO-NEG-SUCCESS role=client peer_iface=02:00:00:00:00:02"],
                 ["P2P-GROUP-STARTED p2p-wlo1-1 client"]]
        l._evenements = lambda d: iter([] if d > .1 else suite.pop(0) if suite else [])
        l._ecouter = lambda: etapes.append("écoute")
        self.assertEqual(l._negocier(lien.CLIENT), "02:00:00:00:00:02")
        self.assertTrue(any("12345670 keypad go_intent=0" in c for c in l.wpa.recu))
        self.assertEqual((l.client, etapes), (True, ["écoute"]))

    def test_rejoindre_un_point_d_acces(self):
        l = self.lien("0x80", "0x1"); l._etudier()
        l.nm = mock.Mock(); l.nm.etat.return_value = lien.CONFIG; l._ecouter = lambda: None
        suite = [[], ["P2P-GROUP-STARTED p2p-wlo1-1 client"]]
        l._evenements = lambda _d: iter(suite.pop(0) if suite else [])
        self.assertEqual(l._negocier(lien.CLIENT), l.mac)
        self.assertTrue(l.client and any(c.endswith("pbc join") for c in l.wpa.recu))

    def test_fiche_vide(self):
        l = self.lien("zz"); l.wpa.fiche = "FAIL"; l._etudier()
        self.assertEqual((l._methode, l._rejoindre), ("pbc", False))


class TestProtection(unittest.TestCase):
    def session(self, protege):
        from ecran_tv.session import Session
        s = Session("02:00:00:00:00:01", lambda *a: None)
        s._lien = mock.Mock(); s._lien.reproteger.return_value = protege
        s._echec = mock.Mock()
        return s

    def test_assistant_perdu(self):
        s = self.session(True); s._assistant_perdu(s._lien); s._echec.assert_not_called()
        s = self.session(False); s._assistant_perdu(s._lien); s._echec.assert_called_once()
        s = self.session(False); s._assistant_perdu(mock.Mock()); s._echec.assert_not_called()

    def test_reproteger(self):
        l = lien.Lien("02:00:00:00:00:01", lambda t: None)
        l.interface, l.ip_tv = "p2p-wlo1-1", "192.168.49.1"
        with mock.patch.object(lien, "appel_assistant") as a:
            self.assertFalse(l.reproteger()); a.assert_not_called()
            l.client = True; self.assertTrue(l.reproteger())
            self.assertEqual(a.call_args[0][0], "Proteger")
            a.side_effect = lien.EchecLien("x"); self.assertFalse(l.reproteger())


class TestBlocage(unittest.TestCase):
    def test_seuils(self):
        self.assertFalse(lien.tv_bloquee(1, 90))   # un long silence isolé se rattrape
        self.assertFalse(lien.tv_bloquee(3, 45))   # tirages défavorables rapprochés
        self.assertTrue(lien.tv_bloquee(2, 70))


if __name__ == "__main__":
    unittest.main()
