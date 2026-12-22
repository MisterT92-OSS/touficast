# SPDX-License-Identifier: GPL-3.0-or-later
"""Toute la chaîne en local, avec la fausse TV : essai_complet.py [durée] [fin]"""
import json, os, subprocess, sys, threading
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from gi.repository import GLib
from ecran_tv.serveur import Serveur
from fausse_tv import tv
duree = float(sys.argv[1]) if len(sys.argv) > 1 else 10; fin = sys.argv[2] if len(sys.argv) > 2 else "teardown"
ts = os.environ.get("TS", "/dev/null"); boucle = GLib.MainLoop(); etats, res = [], {}
def etat(n, d):
    print("état :", n, "-", d); etats.append(n)
    if n != "diffusion": boucle.quit()
son = subprocess.run(["pactl", "get-default-sink"], capture_output=True, text=True).stdout.strip() + ".monitor"
s = Serveur("127.0.0.1", "127.0.0.2", etat, son=son, veille=3)
if fin == "pc": GLib.timeout_add(int(duree * 1000), lambda: (s.arreter(), boucle.quit())[0])
th = threading.Thread(target=lambda: res.update(tv("127.0.0.1", "127.0.0.2", duree if fin != "pc" else 999, ts, fin, profil=os.environ.get("PROFIL", "samsung")))); th.start()
GLib.timeout_add_seconds(int(duree) + 25, lambda: (print("DÉLAI"), boucle.quit())[0])
boucle.run(); s.arreter(); th.join(10)
print(json.dumps(res, ensure_ascii=False)); sys.exit(0 if etats[:1] == ["diffusion"] and res.get("paquets") else 1)
