import os, random, unittest
from ecran_tv.debit import Debit
from ecran_tv.rtsp import ErreurRtsp, Negociation, choisir_mode
S90F = "40 00 01 10 000001e3 0f3fffff 00000fff 00 0000 00c8 01 none none"
def nego(): return Negociation("127.0.0.1", lambda o: None, lambda *a: None, lambda: None, lambda: None)

class Tests(unittest.TestCase):
    def test_modes(self):
        self.assertEqual(choisir_mode(S90F).ips, 60)
        self.assertEqual(choisir_mode(S90F, 30).bit, 7)
        self.assertEqual(choisir_mode("00 00 01 01 00000060 0 0").hauteur, 720)
        for f in ("", "none", "00 00", "zz zz zz zz zz"):
            self.assertRaises(ErreurRtsp, choisir_mode, f)
    def test_ordre_impose(self):
        for m in ("PLAY", "SETUP"):
            self.assertRaises(ErreurRtsp, nego().recevoir, f"{m} * RTSP/1.0\r\nCSeq: 1\r\n\r\n".encode())
    def test_limites(self):
        for d in (b"A" * 20000, b"X * RTSP/1.0\r\nCSeq: 1\r\nContent-Length: 99999\r\n\r\n",
                  b"X * RTSP/1.0\r\nCSeq: 1\r\nContent-Length: -1\r\n\r\n",
                  b"X * RTSP/1.0\r\nCSeq: 1\r\nCSeq: 2\r\n\r\n", b"X\r\nrien\r\n\r\n",
                  b"X * RTSP/1.0\r\nCSeq: 1\r\nContent-Length: 1\r\nContent-Length: 2\r\n\r\n"):
            self.assertRaises(ErreurRtsp, nego().recevoir, d)
    def test_messages_aleatoires(self):
        rnd = random.Random(1)
        base = (b"RTSP/1.0 200 OK\r\nCSeq: 1\r\nContent-Length: 90\r\n\r\nwfd_video_formats: " + S90F.encode() + b"\r\nxx")
        for _ in range(20000):
            d = bytearray(base)
            for _ in range(rnd.randint(1, 12)): d[rnd.randrange(len(d))] = rnd.randrange(256)
            n = nego(); n.commencer(); n._attente["1"] = "M3"
            try: n.recevoir(bytes(d))
            except ErreurRtsp: pass
    def test_debit(self):
        d = Debit(14000, 2500)
        for _ in range(60): d.observer(10**6)
        self.assertEqual(d.actuel, 2500)
        pic = Debit()
        for i in range(400): pic.observer(400000 if i % 4 == 0 else 0)  # images clés seules
        self.assertEqual(pic.actuel, 14000)
        for _ in range(1000): d.observer(0)
        self.assertEqual(d.actuel, 14000)

def dialogue(formats, sons, ports="RTP/AVP/UDP;unicast 1028 0 mode=play", refus=0, transport="client_port=1028"):
    """Joue un récepteur complet ; rend (mode, port, son, derniers formats proposés)."""
    lu, recu = [], []
    n = Negociation("192.168.49.1", lambda o: recu.append(o.decode()), lambda *a: lu.append(a), lambda: None, lambda: None)
    def dire(t, corps=""): n.recevoir(f"{t}\r\nContent-Length: {len(corps)}\r\n\r\n{corps}".encode())
    n.commencer(); dire("RTSP/1.0 200 OK\r\nCSeq: 1"); dire("OPTIONS * RTSP/1.0\r\nCSeq: 1\r\nX-Marque: a\r\nX-Marque: b")
    dire("RTSP/1.0 200 OK\r\nCSeq: 2", f"wfd_video_formats: {formats}\r\nwfd_audio_codecs: {sons}\r\n" + (f"wfd_client_rtp_ports: {ports}\r\n" if ports else ""))
    c = 3
    for _ in range(refus): dire(f"RTSP/1.0 303 See Other\r\nCSeq: {c}"); c += 1
    m4 = [x for x in recu if "wfd_presentation_URL" in x][-1]
    dire(f"RTSP/1.0 200 OK\r\nCSeq: {c}"); assert "SETUP" in recu[-1]
    dire(f"SETUP rtsp://x RTSP/1.0\r\nCSeq: 2\r\nTransport: RTP/AVP/UDP;unicast;{transport}"); dire("PLAY rtsp://x RTSP/1.0\r\nCSeq: 3")
    return *lu[0], m4

class Recepteurs(unittest.TestCase):
    """Capacités construites d'après la norme, et non relevées sur de vrais appareils."""
    def test_adaptateur_son_pcm(self):
        m, port, son, m4 = dialogue("00 00 01 08 0001ffff 00000000 00000000 00 0000 0000 11 none none", "LPCM 00000002 00")
        self.assertEqual((m.hauteur, m.ips, port, son), (1080, 30, 1028, "lpcm"))  # niveau 4.1 : pas de 1080p60; self.assertIn("LPCM 00000002 00", m4)
    def test_minimum_obligatoire(self):
        m, _, son, m4 = dialogue("00 00 01 01 00000001 00000000 00000000 00 0000 0000 00 none none", "none")
        self.assertEqual((m.largeur, m.hauteur, m.ips, son), (640, 480, 60, None)); self.assertIn("wfd_audio_codecs: none", m4)
    def test_moniteur_vesa(self):
        m, *_, m4 = dialogue("d9 00 01 10 00000001 08000000 00000000 00 0000 0000 00 none none", "AAC 00000001 00")
        self.assertEqual((m.largeur, m.hauteur, m.table), (1680, 1050, 1)); self.assertIn("d9 00 01 10 00000000 08000000", m4)
    def test_50_hz(self):
        self.assertEqual(dialogue("00 00 01 10 00002801 0 0 00 0000 0000 00 none none", "none")[0].ips, 50)
    def test_profil_high_seul(self):
        self.assertIn("40 00 02 10 00000100", dialogue("00 00 02 10 00000101 0 0 00 0000 0000 00 none none", "none")[3])
    def test_format_refuse_puis_plus_modeste(self):
        self.assertEqual(dialogue(S90F, "AAC 00000001 00", refus=1)[0].ips, 30)
        self.assertEqual(dialogue(S90F, "AAC 00000001 00", refus=2)[0].hauteur, 720)
        self.assertRaises(ErreurRtsp, dialogue, "00 00 01 10 00000001 0 0", "none", refus=1)
    def test_port_donne_seulement_au_setup(self):
        self.assertEqual(dialogue(S90F, "none", ports=None, transport="client_port=24030-24031")[1], 24030)
        self.assertRaises(ErreurRtsp, dialogue, S90F, "none", ports=None, transport="x=1")
    def test_niveau_sous_estime(self):
        self.assertEqual(dialogue("00 00 01 01 00000100 0 0 00 0000 0000 00 none none", "none")[0].hauteur, 1080)
    def test_projecteur_niveau_trop_bas(self):
        f = "49 00 01 02 00000001 00000200 0 00 0000 0000 00 none none"
        self.assertEqual(dialogue(f, "none")[0].hauteur, 800)
        self.assertEqual(dialogue(f, "none", refus=1)[0].hauteur, 480)  # et repli s'il refuse
    def test_niveaux(self):
        self.assertEqual([choisir_mode(f"00 00 01 10 {1 << b:x} 0").niveau for b in (0, 5, 6, 7, 8)], [1, 1, 2, 4, 16])
    def test_veille_ignoree(self):
        n = nego(); [n.veille() for _ in range(5)]; self.assertEqual(n.veilles_sans_reponse, 0)
        n.recevoir(b"RTSP/1.0 200 OK\r\nCSeq: 5\r\n\r\n"); [n.veille() for _ in range(2)]; self.assertEqual(n.veilles_sans_reponse, 2)

if __name__ == "__main__": unittest.main()
