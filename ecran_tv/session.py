# SPDX-License-Identifier: GPL-3.0-or-later
"""Une diffusion, du clic à l'arrêt, avec reprise après coupure."""
import threading

from gi.repository import Gio, GLib

from .lien import ASSISTANT, EchecLien, Lien
from .serveur import Serveur
from .son import Son

REPRISES = 3


class Session:
    """sur_etat(etat, texte), etat : connexion, diffusion, arret, erreur."""

    def __init__(self, mac, sur_etat, demander_code=None):
        self._mac, self._sur_etat = mac, sur_etat
        self._demander_code = demander_code
        self._lien = self._serveur = self._son = None
        self._guet = None
        self._arret = False
        self._reprises = 0

    def demarrer(self):
        self._sur_etat("connexion", "Connexion à la TV…")
        self._connecter()

    def _connecter(self):
        lien = self._lien = Lien(self._mac, demander_code=self._demander_code)

        def travail():
            try:
                adresses = lien.ouvrir()
                GLib.idle_add(self._relie, lien, adresses)
            except EchecLien as err:
                GLib.idle_add(self._echec, str(err))
            except Exception as err:  # ne jamais laisser l'interface bloquée
                lien.fermer()
                GLib.idle_add(self._echec, f"Erreur inattendue : {err}")
        threading.Thread(target=travail, daemon=True).start()
        return False

    def _relie(self, lien, adresses):
        if self._arret:
            lien.fermer()
            return False
        self._guet = Gio.bus_watch_name(Gio.BusType.SYSTEM, ASSISTANT, Gio.BusNameWatcherFlags.NONE,
                                        None, lambda *_: self._assistant_perdu(lien))
        self._son = Son()
        try:
            self._serveur = Serveur(*adresses, self._etat_serveur, son=self._son.source,
                                    ecoute=getattr(lien, "ecoute", None))
        except OSError as err:
            self._echec(f"Port vidéo occupé ({err.strerror}).")
        return False

    def _assistant_perdu(self, lien):
        """Sans lui, le lien n'a plus son pare-feu : le rétablir, ou se reconnecter."""
        if lien is self._lien and not self._arret and not lien.reproteger():
            self._echec("La protection du lien a disparu.")

    def _etat_serveur(self, etat, texte):
        print(f"serveur : {etat}, {texte}")
        if etat == "diffusion":
            GLib.timeout_add_seconds(30, self._stable, self._serveur)
            self._sur_etat("diffusion", texte)
        elif etat == "fin" and "arrêtée depuis" in texte:
            self.arreter(texte)  # arrêt voulu depuis la TV
        else:
            self._echec(texte)

    def _stable(self, serveur):
        if serveur is self._serveur:
            self._reprises = 0
        return False

    def _echec(self, texte):
        if self._arret:
            return False
        # Lien établi une fois : la TV est là et d'accord, une reprise a du sens.
        relie = self._serveur is not None
        self._liberer()
        if (relie or self._reprises) and self._reprises < REPRISES:
            self._reprises += 1
            self._sur_etat("connexion", f"Nouvelle tentative ({self._reprises}/{REPRISES})…")
            GLib.timeout_add_seconds(2, lambda: False if self._arret else self._connecter())
        else:
            self._arret = True
            self._sur_etat("erreur", texte)
        return False

    def _liberer(self):
        if self._guet:
            Gio.bus_unwatch_name(self._guet)
            self._guet = None
        if self._serveur:
            self._serveur.arreter()
            self._serveur = None
        if self._son:
            self._son.arreter()
            self._son = None
        if self._lien:
            self._lien.annuler()
            if self._lien.ip_pc:
                self._lien.fermer()
            self._lien = None

    def arreter(self, texte="Diffusion arrêtée."):
        if not self._arret:
            self._arret = True
            self._liberer()
            self._sur_etat("arret", texte)
