import unittest
from ecran_tv.detection import est_recepteur, nom_sur

def ie(info): return bytes([0, 0, 6]) + info.to_bytes(2, "big") + b"\x1c\x44\x00\x32"

class Tests(unittest.TestCase):
    def test_types(self):
        self.assertFalse(est_recepteur(ie(0x0010)))      # source
        self.assertTrue(est_recepteur(ie(0x0011)))       # TV
        self.assertTrue(est_recepteur(b"\x01\x00\x01\xff" + ie(0x0013)))
    def test_malformes(self):
        for d in (b"", b"\0", b"\0\0\0", b"\0\xff\xff\x01", ie(0x11)[:-1], b"\0\0\1\1"):
            self.assertFalse(est_recepteur(d))
    def test_nom(self):
        self.assertEqual(nom_sur("Salon\n tv\x00"), "Salon tv")
        self.assertEqual(len(nom_sur("a" * 500)), 48)
        self.assertEqual(nom_sur("\x01"), "Écran sans nom")

if __name__ == "__main__": unittest.main()
