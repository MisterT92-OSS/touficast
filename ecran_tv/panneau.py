# SPDX-License-Identifier: GPL-3.0-or-later
"""Panneau « Diffuser », l'équivalent de Windows+K. Relancer le ferme."""
import json
import os
import signal
import threading

import gi
gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gdk, Gio, GLib, Gtk

from .detection import Detecteur
from .session import Session


class Panneau(Adw.ApplicationWindow):
    def __init__(self, app):
        super().__init__(application=app, title="TouFiCast", default_width=380,
                         default_height=420, resizable=False)
        self._teles = None
        self._liste = Gtk.ListBox(selection_mode=Gtk.SelectionMode.NONE,
                                  css_classes=["boxed-list"], valign=Gtk.Align.START)
        self._liste.connect("row-activated", self._choisir)
        self._etat = Gtk.Label(label="Recherche des écrans…", wrap=True, xalign=0,
                               css_classes=["dim-label"])
        entete = Gtk.Box(spacing=8)
        self._attente = Adw.Spinner()
        entete.append(self._attente)
        entete.append(self._etat)
        boite = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12, margin_top=6,
                        margin_bottom=18, margin_start=18, margin_end=18)
        boite.append(entete)
        boite.append(self._liste)
        self._arreter = Gtk.Button(label="Arrêter la diffusion", visible=False,
                                   action_name="app.arreter",
                                   css_classes=["destructive-action", "pill"], halign=Gtk.Align.CENTER)
        boite.append(self._arreter)
        self._messages = Adw.ToastOverlay(child=Gtk.ScrolledWindow(child=boite, vexpand=True))
        vue = Adw.ToolbarView(content=self._messages)
        vue.add_top_bar(Adw.HeaderBar())
        self.set_content(vue)

        touches = Gtk.EventControllerKey()
        touches.connect("key-pressed", lambda _c, t, *_:
                        t == Gdk.KEY_Escape and (self.close(), True)[1])
        self.add_controller(touches)

        self._detecteur = Detecteur(self._afficher)
        self.connect("close-request", self._fermer)
        try:
            actif = self._detecteur.demarrer()
        except GLib.Error:
            actif = False
        self._liste.set_visible(False)
        if not actif:
            self._attente.set_visible(False)
            self._etat.set_label("Le Wi-Fi est éteint, ou ne permet pas la diffusion.")

    def _fermer(self, *_):
        self._detecteur.arreter()
        return False

    def _afficher(self, teles):
        # Le signal varie sans cesse : ne reconstruire que si la liste change.
        cle = [(t.adresse, t.nom, t.chemin) for t in teles]
        if cle == self._teles:
            return
        self._teles = cle
        self._liste.remove_all()
        for tele in teles:
            # Le nom vient de la radio : jamais interprété comme du balisage.
            # (réglé avant le titre, sinon il l'est un instant.)
            ligne = Adw.ActionRow(use_markup=False, activatable=True)
            ligne.set_title(tele.nom)
            ligne.set_subtitle("Écran sans fil")
            ligne.add_prefix(Gtk.Image(icon_name="video-display-symbolic", pixel_size=24))
            ligne.tele = tele
            self._liste.append(ligne)
        self._liste.set_visible(bool(teles))
        self._etat.set_label("Choisissez un écran" if teles else
                             "Recherche… Mettez l'écran en mode Recopie d'écran (Screen Mirroring).")

    def _choisir(self, _liste, ligne):
        app, tele = self.get_application(), ligne.tele
        if app.est_connue(tele):
            app.diffuser(tele)
            return
        dialogue = Adw.AlertDialog(
            heading="Première connexion", body_use_markup=False,
            body=f"Diffuser sur « {tele.nom} » ({tele.adresse}) ?\n"
                 "Ce PC s'en souviendra. N'acceptez que votre propre écran.")
        dialogue.add_response("non", "Annuler")
        dialogue.add_response("oui", "Diffuser")
        dialogue.set_response_appearance("oui", Adw.ResponseAppearance.SUGGESTED)
        dialogue.connect("response", lambda _d, r: r == "oui" and app.diffuser(tele, True))
        dialogue.present(self)

    def montrer(self, etat, texte):
        """Reflète l'état de la diffusion dans le panneau."""
        en_cours = etat in ("connexion", "diffusion")
        self._etat.set_label(texte)
        self._attente.set_visible(etat == "connexion")
        self._liste.set_visible(not en_cours and bool(self._teles))
        self._arreter.set_visible(en_cours)
        if en_cours:
            self._detecteur.arreter()
        elif not self._detecteur.actif:
            self._detecteur.demarrer()


class Application(Adw.Application):
    def __init__(self):
        super().__init__(application_id="io.github.ecran_tv.EcranTv")
        self._session = None
        self._etat = None
        self._fichier = os.path.join(GLib.get_user_config_dir(), "ecran-tv", "teles.json")

    def do_startup(self):
        Adw.Application.do_startup(self)
        arret = Gio.SimpleAction.new("arreter", None)
        arret.connect("activate", lambda *_: self._session and self._session.arreter())
        self.add_action(arret)
        for s in (signal.SIGINT, signal.SIGTERM):
            GLib.unix_signal_add(GLib.PRIORITY_HIGH, s, self._quitter)

    def _quitter(self):
        if self._session:
            self._session.arreter()
        self.quit()
        return False

    def do_activate(self):
        fenetre = self.get_active_window()
        if fenetre:
            fenetre.close()
            return
        fenetre = Panneau(self)
        if self._etat:
            fenetre.montrer(*self._etat)
        fenetre.present()

    def _connues(self):
        try:
            with open(self._fichier, encoding="utf-8") as f:
                donnees = json.load(f)
            return donnees if isinstance(donnees, dict) else {}
        except (OSError, ValueError):
            return {}

    def est_connue(self, tele):
        return tele.adresse.lower() in self._connues()

    def diffuser(self, tele, retenir=False):
        if self._session:
            return
        if retenir:
            os.makedirs(os.path.dirname(self._fichier), mode=0o700, exist_ok=True)
            connues = {**self._connues(), tele.adresse.lower(): tele.nom}
            with open(self._fichier, "w", encoding="utf-8") as f:
                json.dump(connues, f, ensure_ascii=False)
        self.hold()
        self._session = Session(tele.adresse, self._sur_etat, self._demander_code)
        self._session.demarrer()

    def _demander_code(self):
        """Appelé hors du fil principal ; attend la saisie, au plus 2 minutes."""
        pret, reponse = threading.Event(), []

        def montrer():
            fenetre = self.get_active_window()
            if not fenetre:
                self.activate()
                fenetre = self.get_active_window()
            champ = Gtk.Entry(input_purpose=Gtk.InputPurpose.DIGITS, max_length=8,
                              activates_default=True, halign=Gtk.Align.CENTER)
            dialogue = Adw.AlertDialog(heading="Code de l'écran", extra_child=champ,
                                       body="Saisissez le code affiché sur l'écran.")
            dialogue.add_response("non", "Annuler")
            dialogue.add_response("oui", "Connecter")
            dialogue.set_default_response("oui")
            dialogue.set_response_appearance("oui", Adw.ResponseAppearance.SUGGESTED)

            def finir(_d, choix):
                if choix == "oui":
                    reponse.append(champ.get_text().strip())
                pret.set()
            dialogue.connect("response", finir)
            dialogue.present(fenetre)
            self._dialogue_code = dialogue, champ
            return False
        GLib.idle_add(montrer)
        pret.wait(120)
        return reponse[0] if reponse else None

    def _sur_etat(self, etat, texte):
        fini = etat in ("arret", "erreur")
        self._etat = None if fini else (etat, texte)
        fenetre = self.get_active_window()
        if fenetre:
            fenetre.montrer(etat, texte)
        if etat == "connexion":
            self.withdraw_notification("etat")  # un ancien échec ne doit pas tromper
            return
        note = Gio.Notification.new({"diffusion": "Diffusion en cours", "arret": "Diffusion terminée",
                                     "erreur": "Diffusion impossible"}[etat])
        note.set_body(texte)
        if etat == "diffusion":
            note.add_button("Arrêter", "app.arreter")
        self.send_notification("etat", note)
        if fini and self._session:
            self._session = None
            self.release()
