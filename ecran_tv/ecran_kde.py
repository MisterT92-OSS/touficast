# SPDX-License-Identifier: GPL-3.0-or-later
"""Écran virtuel KDE Plasma, tenu par le petit programme kde/ecran-kde.c."""
import os

from gi.repository import Gio, GLib

DEST = "org.kde.KWin"
PROGRAMME = os.environ.get("ECRAN_TV_KDE", "/usr/lib/ecran-tv/ecran-kde")


class EcranKde:
    def __init__(self, largeur=1920, hauteur=1080):
        self._taille = (str(largeur), str(hauteur))
        self._processus = None

    def demarrer(self, sur_flux, sur_fermeture=None):
        """Crée l'écran ; appelle sur_flux(node_id), puis sur_fermeture(texte) s'il tombe."""
        self._sur_flux, self._sur_fermeture = sur_flux, sur_fermeture
        self._processus = Gio.Subprocess.new(
            [PROGRAMME, *self._taille],
            Gio.SubprocessFlags.STDIN_PIPE | Gio.SubprocessFlags.STDOUT_PIPE)
        self._sortie = Gio.DataInputStream.new(self._processus.get_stdout_pipe())
        self._lire(self._processus)

    def _lire(self, processus):
        self._sortie.read_line_async(GLib.PRIORITY_DEFAULT, None, self._ligne, processus)

    def _ligne(self, sortie, resultat, processus):
        if processus is not self._processus:
            return  # déjà arrêté
        try:
            ligne = sortie.read_line_finish_utf8(resultat)[0]
        except GLib.Error:
            ligne = None
        if ligne and ligne.startswith("flux "):
            self._lire(processus)
            self._sur_flux(int(ligne[5:]))
            return
        self.arreter()
        if self._sur_fermeture:
            self._sur_fermeture((ligne or "erreur KDE a arrêté le partage").removeprefix("erreur ") + ".")

    def arreter(self):
        processus, self._processus = self._processus, None
        if processus:
            processus.force_exit()  # KWin retire l'écran avec la connexion
