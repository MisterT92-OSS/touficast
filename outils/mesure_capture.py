#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Prototype : l'écran virtuel tient-il 60 i/s jusqu'à l'encodeur ? (sans TV)

Une fenêtre animée est placée sur l'écran virtuel, car GNOME n'envoie
une image que si quelque chose a bougé.
"""
import os, resource, statistics, sys, time
import gi
gi.require_version("Gdk", "4.0"); gi.require_version("Gtk", "4.0"); gi.require_version("Gst", "1.0")
from gi.repository import Gdk, GLib, Gst, Gtk
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from ecran_tv.ecran_virtuel import EcranVirtuel
from ecran_tv.video import chaine_video

DUREE = float(sys.argv[2]) if len(sys.argv) > 2 else 10
SORTIE = sys.argv[1]
Gst.init(None); Gtk.init()
boucle = GLib.MainLoop()
ecran = EcranVirtuel()
captures, encodees, entrees = [], [], {}
latences, peints = [], []
etat = {"pipe": None, "fen": None, "cpu": None, "code": 1}
afficheur = Gdk.Display.get_default()
avant = {m.get_connector() for m in afficheur.get_monitors()}

def fin(code, message=None):
    if message: print(message)
    etat["code"] = code
    boucle.quit()
    return False

def sur_flux(node):
    print("noeud PipeWire", node)
    p = etat["pipe"] = Gst.parse_launch(
        chaine_video(node) + f" ! filesink name=sortie sync=false location={SORTIE}")
    def capture(_pad, info):
        captures.append(time.monotonic()); return Gst.PadProbeReturn.OK
    def entree(_pad, info):
        entrees[info.get_buffer().pts] = time.monotonic(); return Gst.PadProbeReturn.OK
    def sortie(_pad, info):
        t = time.monotonic(); encodees.append(t)
        # le PTS de sortie peut être décalé par l'encodeur : sans correspondance, on ignore
        d = entrees.pop(info.get_buffer().pts, None)
        if d: latences.append(1000 * (t - d))
        return Gst.PadProbeReturn.OK
    p.get_by_name("compteur").get_static_pad("src").add_probe(Gst.PadProbeType.BUFFER, capture)
    p.get_by_name("cadence").get_static_pad("src").add_probe(Gst.PadProbeType.BUFFER, entree)
    p.get_by_name("encodeur").get_static_pad("src").add_probe(Gst.PadProbeType.BUFFER, sortie)
    bus = p.get_bus(); bus.add_signal_watch()
    bus.connect("message::error", lambda b, m: fin(1, "ERREUR GStreamer : %s\n%s" % m.parse_error()))
    p.set_state(Gst.State.PLAYING)
    GLib.timeout_add(200, chercher_ecran, [0])

def chercher_ecran(essais):
    essais[0] += 1
    for m in afficheur.get_monitors():
        if m.get_connector() not in avant:
            g = m.get_geometry()
            print("écran virtuel :", m.get_connector(), g.x, g.y, g.width, g.height, m.get_refresh_rate() / 1000, "Hz")
            animer(m); return False
    return True if essais[0] < 40 else fin(1, "écran virtuel jamais apparu")

def animer(moniteur):
    fen = etat["fen"] = Gtk.Window(title="mesure"); zone = Gtk.DrawingArea()
    def dessin(_z, cr, l, h):
        t = time.monotonic(); peints.append(t)
        cr.set_source_rgb(.1, .1, .15); cr.paint()
        cr.set_source_rgb(.9, .7, .2); cr.rectangle((t * 600) % l, h * .3, 200, 200); cr.fill()
    zone.set_draw_func(dessin)
    zone.add_tick_callback(lambda z, c: (z.queue_draw(), True)[1])
    fen.set_child(zone); fen.fullscreen_on_monitor(moniteur); fen.present()
    GLib.timeout_add(2000, debut)

def compter():
    c = etat["pipe"].get_by_name("cadence")
    return c.get_property("out"), c.get_property("duplicate"), c.get_property("drop")

def debut():
    for l in (captures, encodees, latences, peints): l.clear()
    etat["cadence0"] = compter()
    etat["cpu"] = (time.monotonic(), sum(resource.getrusage(resource.RUSAGE_SELF)[:2]))
    GLib.timeout_add(int(DUREE * 1000), lambda: fin(0)); return False

def resume(nom, t):
    if len(t) < 3: print(f"{nom} : {len(t)} image(s)"); return
    e = [1000 * (b - a) for a, b in zip(t, t[1:])]
    print(f"{nom} : {(len(t)-1)/(t[-1]-t[0]):.1f} i/s, écart médian {statistics.median(e):.1f} ms, "
          f"p99 {sorted(e)[int(len(e)*.99)]:.1f}, max {max(e):.1f}")

try:
    ecran.demarrer(sur_flux, lambda: fin(1, "session fermée par GNOME"))
    GLib.timeout_add_seconds(int(DUREE) + 20, lambda: fin(1, "délai dépassé"))
    boucle.run()
    if etat["cpu"]:
        t0, c0 = etat["cpu"]
        c = sum(resource.getrusage(resource.RUSAGE_SELF)[:2]) - c0
        o, d, j = (b - a for a, b in zip(etat["cadence0"], compter()))
        print(f"images répétées : {100*d/max(o,1):.1f} % ; jetées : {j}")
        print(f"CPU du processus (fenêtre animée comprise) : {100*c/(time.monotonic()-t0):.0f} % d'un coeur")
    resume("dessin", peints); resume("capture", captures); resume("encodeur", encodees)
    if latences: print(f"encodage : médiane {statistics.median(latences):.1f} ms, max {max(latences):.1f} ms")
    if etat["pipe"]:
        caps = etat["pipe"].get_by_name("compteur").get_static_pad("src").get_current_caps()
        print("format capturé :", caps.to_string() if caps else None)
finally:
    if etat["pipe"]: etat["pipe"].set_state(Gst.State.NULL)
    ecran.arreter()
sys.exit(etat["code"])
