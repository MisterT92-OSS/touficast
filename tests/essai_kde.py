# SPDX-License-Identifier: GPL-3.0-or-later
"""ecran-kde face à un faux KWin : création, coupure, refus, réponses hostiles, arrêt."""
import os, socket, struct, subprocess, sys, tempfile, threading
R = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
d = tempfile.mkdtemp(); prog = d + "/ecran-kde"
subprocess.run(["gcc", "-O2", "-Wall", "-Wextra", "-Werror", "-fsanitize=address,undefined", R + "/kde/ecran-kde.c", "-o", prog], check=True)
os.environ.update(XDG_RUNTIME_DIR=d, WAYLAND_DISPLAY="w", ECRAN_TV_KDE=prog); sys.path.insert(0, R)
from gi.repository import GLib
from ecran_tv.ecran_kde import EcranKde
txt = lambda t: struct.pack("I", len(t) + 1) + (t.encode() + b"\0").ljust((len(t) + 4) // 4 * 4, b"\0")
ev = lambda o, op, c=b"": struct.pack("II", o, (8 + len(c)) << 16 | op) + c
demandes = []


def kwin(cas, srv):
    c, _ = srv.accept(); f = c.makefile("rb")
    def lire():
        t = f.read(8)
        if len(t) < 8: return None
        o, m = struct.unpack("II", t); return o, m & 0xffff, f.read((m >> 16) - 8)
    lire(); lire(); g = lambda i, n, v: ev(2, 0, struct.pack("I", i) + txt(n) + struct.pack("I", v))
    if cas == "hostile": c.sendall(struct.pack("III", 2, 12 << 16, 1) + ev(2, 0, struct.pack("III", 1, 0xfffffff0, 1)) + struct.pack("II", 9, 3 << 16)); f.read(); return
    b = g(1, "wl_compositor", 6) + (b"" if cas == "refus" else g(7, "zkde_screencast_unstable_v1", 5)) + ev(3, 0, b"\0" * 4)
    for i in range(0, len(b), 5): c.sendall(b[i:i + 5])  # réponses morcelées
    if cas == "refus": f.read(); return
    demandes.append((lire(), lire())); c.sendall(ev(5, 1, struct.pack("I", 77)))
    if cas == "coupure": c.sendall(ev(5, 0))
    if f.read() == b"": demandes.append("parti")


ok = True
for cas, attendu in (("normal", ["flux 77"]), ("coupure", ["flux 77", "KDE a arrêté le partage."]),
                     ("refus", ["KDE n'autorise pas la création d'écran."]), ("hostile", ["réponse incorrecte du bureau."])):
    srv = socket.socket(socket.AF_UNIX); srv.bind(d + "/w"); srv.listen()
    fil = threading.Thread(target=kwin, args=(cas, srv)); fil.start()
    vus, b = [], GLib.MainLoop(); e = EcranKde(1280, 720)
    e.demarrer(lambda n: (vus.append(f"flux {n}"), cas == "normal" and b.quit()), lambda t: (vus.append(t), b.quit()))
    GLib.timeout_add_seconds(5, b.quit); b.run(); e.arreter(); fil.join(5)
    print(cas, vus, "fini" if not fil.is_alive() else "BLOQUÉ"); ok &= vus == attendu and not fil.is_alive(); srv.close(); os.unlink(d + "/w")
lier, creer = demandes[0]
ok &= lier == (2, 0, struct.pack("I", 7) + txt("zkde_screencast_unstable_v1") + struct.pack("II", 2, 4))
ok &= creer == (4, 3, struct.pack("I", 5) + txt("EcranTV") + struct.pack("IIII", 1280, 720, 256, 2)) and demandes[1] == "parti"
print("RÉUSSI" if ok else "ÉCHEC"); sys.exit(not ok)
