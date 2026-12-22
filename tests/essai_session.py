# SPDX-License-Identifier: GPL-3.0-or-later
"""Session réelle (écran, son, reprise) sur un lien simulé et la fausse TV.

essai_session.py [coupure|telecommande|teardown] : seule la coupure se reconnecte."""
import os, subprocess, sys, threading, time
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from gi.repository import GLib
import ecran_tv.session as ses
from fausse_tv import tv
sortie = lambda: subprocess.run(["pactl", "get-default-sink"], capture_output=True, text=True).stdout.strip()
passages, etats, fermes = [], [], []; cas = sys.argv[1] if len(sys.argv) > 1 else "coupure"
class FauxLien:
    def __init__(self, mac, demander_code=None): self.ip_pc = None
    def ouvrir(self):
        time.sleep(.5); self.ip_pc = "127.0.0.1"; n = len(passages); passages.append({})
        def client():
            time.sleep(1); passages[n].update(tv("127.0.0.1", "127.0.0.2", 4 if n == 0 else 99, "/dev/null", cas))
        threading.Thread(target=client, daemon=True).start()
        return "127.0.0.1", "127.0.0.2"
    def annuler(self): pass
    def fermer(self): fermes.append(1); self.ip_pc = None
ses.Lien = FauxLien
boucle = GLib.MainLoop(); avant = sortie(); pendant = []
def etat(e, t):
    print(f"{time.monotonic()-t0:5.1f}s {e} : {t}"); etats.append(e)
    if e == "diffusion":
        pendant.append(sortie())
        if etats.count(e) == 2: GLib.timeout_add_seconds(5, s.arreter)
    if e in ("arret", "erreur"): GLib.timeout_add(1500, boucle.quit)
t0 = time.monotonic(); s = ses.Session("02:00:00:00:00:01", etat); s.demarrer()
GLib.timeout_add_seconds(45, boucle.quit); boucle.run()
print("son pendant :", pendant, "| rendu :", sortie() == avant, "| liens fermés :", len(fermes))
print("paquets :", [(p.get("paquets"), p.get("perdus"), p.get("arret_pc")) for p in passages])
attendus = ["connexion", "diffusion"] * (2 if cas == "coupure" else 1) + ["arret"]
ok = etats == attendus and sortie() == avant and set(pendant) == {"ecran_tv"} and len(fermes) == attendus.count("connexion")
print("RÉUSSI" if ok else "ÉCHEC"); sys.exit(not ok)
