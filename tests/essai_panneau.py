# SPDX-License-Identifier: GPL-3.0-or-later
"""Panneau complet avec session simulée : mémorisation, états, fermeture."""
import json, os, stat, sys, tempfile, threading
os.environ["XDG_CONFIG_HOME"] = tempfile.mkdtemp()
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from ecran_tv import panneau as p
from ecran_tv.detection import Tele
from gi.repository import GLib
class FauxDetecteur:
    actif = True
    def __init__(self, f): self.f = f
    def demarrer(self): self.actif = True; GLib.idle_add(lambda: self.f([Tele("/x", "<b>Salon</b> & tv", "02:00:00:00:00:01", 80)]) and False); return True
    def arreter(self): self.actif = False
class FausseSession:
    def __init__(self, mac, etat, code=None): self.e = etat; self.fini = False
    def demarrer(self): self.e("connexion", "Connexion à la TV…"); GLib.timeout_add(300, lambda: self.e("diffusion", "1920x1080 à 60 images/s"))
    def arreter(self):
        if not self.fini: self.fini = True; self.e("arret", "Diffusion arrêtée.")
p.Detecteur, p.Session = FauxDetecteur, FausseSession
app = p.Application(); app.set_flags(p.Gio.ApplicationFlags.NON_UNIQUE); app.send_notification = lambda *a: None
tele = Tele("/x", "<b>Salon</b> & tv", "02:00:00:00:00:01", 80); ok = []
def verifier(nom, v): ok.append(bool(v)); print("ok " if v else "ÉCHEC", nom)
def e1():
    w = app.get_active_window(); verifier("nom affiché sans interpréter le balisage", w._liste.get_row_at_index(0).get_title() == tele.nom)
    verifier("TV inconnue d'abord", not app.est_connue(tele)); app.diffuser(tele, True); app.diffuser(tele)
    verifier("mémorisée", app.est_connue(tele)); f = app._fichier
    verifier("dossier privé", stat.S_IMODE(os.stat(os.path.dirname(f)).st_mode) == 0o700); GLib.timeout_add(700, e2)
def e2():
    w = app.get_active_window(); verifier("bouton d'arrêt visible", w._arreter.get_visible() and not w._liste.get_visible())
    app.activate(); GLib.timeout_add(500, e3)
def e3():
    verifier("panneau fermé, diffusion conservée", app.get_active_window() is None and app._session); app.activate(); GLib.timeout_add(500, e4)
def e4():
    w = app.get_active_window(); verifier("état retrouvé à la réouverture", w._arreter.get_visible()); app.activate_action("arreter", None)
    verifier("arrêt", app._session is None and not w._arreter.get_visible() and w._detecteur.actif)
    open(app._fichier, "w").write("{abîmé"); verifier("fichier abîmé toléré", not app.est_connue(tele)); app.hold(); app.activate(); GLib.timeout_add(500, e5)
def e5():
    app._attendu = []; threading.Thread(target=lambda: app._attendu.append(app._demander_code()), daemon=True).start(); GLib.timeout_add(700, e6)
def e6():
    d, champ = app._dialogue_code; champ.set_text("12345670"); d.emit("response", "oui"); GLib.timeout_add(300, e7)
def e7():
    verifier("code saisi, panneau rouvert au besoin", app._attendu == ["12345670"] and app.get_active_window()); app.quit()
GLib.timeout_add(1500, e1); GLib.timeout_add_seconds(15, app.quit); app.run([]); print("RÉUSSI" if ok and all(ok) and len(ok) == 10 else "ÉCHEC"); sys.exit(not all(ok))
