#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Diffuse vers une TV sans panneau, avec mire : diffuser.py MAC [DURÉE]"""
import os, subprocess, sys, time
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import gi
gi.require_version("Gdk", "4.0"); gi.require_version("Gtk", "4.0")
from gi.repository import Gdk, GLib, Gtk
from ecran_tv.session import Session
Gtk.init()
duree = int(sys.argv[2]) if len(sys.argv) > 2 else 20
boucle = GLib.MainLoop(); t0 = time.monotonic(); r = {"etats": [], "fen": None}
avant = {m.get_connector() for m in Gdk.Display.get_default().get_monitors()}
def etat(e, t):
    print(f"[{time.monotonic()-t0:5.1f}s] {e} : {t}", flush=True); r["etats"].append(e)
    if e == "diffusion":
        GLib.timeout_add(500, mire)
        if r["etats"].count(e) == 1: GLib.timeout_add_seconds(duree, lambda: s.arreter()); GLib.timeout_add_seconds(4, mesurer)
    if e in ("arret", "erreur"): GLib.timeout_add(500, boucle.quit)
def mire():
    for m in Gdk.Display.get_default().get_monitors():
        if m.get_connector() in avant: continue
        f = r["fen"] = Gtk.Window(title="mire"); z = Gtk.DrawingArea()
        def dessin(_z, c, l, h):
            t = time.monotonic()
            for i in range(8):
                for j in range(4):
                    k = (i + j) % 7 + 1; c.set_source_rgb(k & 1, k >> 1 & 1, k >> 2 & 1); c.rectangle(i*l/8, j*h/4, l/8, h/4); c.fill()
            c.set_source_rgb(0, 0, 0); c.rectangle((t*500) % l, h*.4, 160, 200); c.fill()
            c.set_source_rgb(1, 1, 1); c.set_font_size(90); c.move_to(80, h - 80); c.show_text(time.strftime("ECRAN TV  %H:%M:%S"))
        z.set_draw_func(dessin); z.add_tick_callback(lambda w, _: (w.queue_draw(), True)[1])
        f.set_child(z); f.fullscreen_on_monitor(m); f.present(); return False
    return True
def mesurer():
    sv, l = s._serveur, s._lien
    if sv and l and l.interface:
        d = subprocess.run(["/usr/sbin/iw", "dev", l.interface, "station", "dump"], capture_output=True, text=True).stdout
        v = {k.strip(): x.strip() for k, _, x in (g.partition(":") for g in d.splitlines())}
        p = subprocess.run(["ping", "-c", "4", "-i", ".2", "-q", l.ip_tv], capture_output=True, text=True).stdout.splitlines()[-1]
        print(f"[{time.monotonic()-t0:5.1f}s] envoyé {sv.diffusion.octets_envoyes/1e6:.1f} Mo, signal {v.get('signal')}, lien {v.get('tx bitrate')}, échecs {v.get('tx failed')}, débit {sv.diffusion._debit.actuel}, file max {max(sv.diffusion.attentes[-16:], default=0)//1000} ko, {p}", flush=True)
    return True
def guetter():
    l = s._lien
    if l and l.interface and "diffusion" not in r["etats"]:
        n = subprocess.run(["ip", "neigh", "show", "dev", l.interface], capture_output=True, text=True).stdout.replace("\n", "; ")
        a = subprocess.run(["ip", "-4", "-br", "addr", "show", "dev", l.interface], capture_output=True, text=True).stdout.strip()
        print(f"[{time.monotonic()-t0:5.1f}s] voisins: {n or '-'} | {a}", flush=True)
    return "diffusion" not in r["etats"]
if os.environ.get("VOISINS"): GLib.timeout_add(2500, guetter)
s = Session(sys.argv[1], etat); s.demarrer()
GLib.timeout_add_seconds(duree + 100, boucle.quit); boucle.run(); s.arreter()
sys.exit(0 if "diffusion" in r["etats"] and r["etats"][-1] == "arret" else 1)
