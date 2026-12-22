# SPDX-License-Identifier: GPL-3.0-or-later
"""Écoute la TV sur le seul lien direct et pilote la diffusion."""
import socket
import time

from gi.repository import GLib

from .diffusion import Diffusion
from .rtsp import ErreurRtsp, Negociation

PORT_SOURCE = 19002


class Serveur:
    """sur_etat(nom, detail) avec nom dans : diffusion, fin, erreur."""

    def __init__(self, ip_pc, ip_tv, sur_etat, son=None, ips_max=60, port=7236,
                 delai=60, veille=20, ecoute=None):
        self._ip_pc, self._ip_tv, self._sur_etat = ip_pc, ip_tv, sur_etat
        self._son, self._ips_max, self._veille = son, ips_max, veille
        self._client = self._nego = self.diffusion = None
        self._sources = []
        self._fini = False
        self._ecoute = ecoute or socket.create_server((ip_pc, port), backlog=1)
        self._ecoute.setblocking(False)
        print("prêt, en attente de la TV")
        self._surveiller(self._ecoute, self._accepter)
        self._delai = GLib.timeout_add_seconds(delai, self._trop_long)

    def _surveiller(self, prise, fonction):
        self._sources.append(GLib.io_add_watch(
            prise.fileno(), GLib.PRIORITY_DEFAULT,
            GLib.IOCondition.IN | GLib.IOCondition.HUP | GLib.IOCondition.ERR,
            lambda *_: fonction()))

    def _trop_long(self):
        self._delai = None
        self._finir("erreur", "La TV n'a pas terminé la connexion.")
        return False

    def _accepter(self):
        try:
            prise, (ip, _port) = self._ecoute.accept()
        except OSError:
            return True
        if ip != self._ip_tv or self._client:
            print("connexion refusée depuis", ip)
            prise.close()
            return True
        prise.settimeout(3)
        prise.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        # Lien rompu sans adieu : l'erreur arrive au plus tard 30 s après un envoi.
        prise.setsockopt(socket.IPPROTO_TCP, socket.TCP_USER_TIMEOUT, 30000)
        self._client = prise
        print("TV connectée")
        self._nego = Negociation(self._ip_pc, prise.sendall, self._lire,
                                 lambda: self.diffusion and self.diffusion.image_cle(),
                                 lambda: GLib.idle_add(self._finir, "fin", "Diffusion arrêtée depuis la TV."),
                                 PORT_SOURCE, self._ips_max)
        self._surveiller(prise, self._donnees)
        self._protege(self._nego.commencer)
        return True

    def _protege(self, action, *args):
        try:
            action(*args)
            return not self._fini
        except (ErreurRtsp, OSError) as err:
            self._finir("erreur", f"Échange avec la TV interrompu : {err}")
            return False

    def _donnees(self):
        if self._fini:
            return False
        try:
            octets = self._client.recv(16384)
        except OSError as err:
            self._finir("fin", f"La liaison avec la TV est coupée ({err.strerror}).")
            return False
        if not octets:
            # Fermée proprement par la TV : quelqu'un a quitté la recopie avec la
            # télécommande. Une vraie coupure de Wi-Fi, elle, n'envoie rien.
            self._finir("fin", "Diffusion arrêtée depuis la TV.")
            return False
        return self._protege(self._nego.recevoir, octets)

    def _lire(self, mode, port, son):
        if self._delai:
            GLib.source_remove(self._delai)
            self._delai = None
        self.diffusion = Diffusion(mode, self._ip_pc, self._ip_tv, port, PORT_SOURCE,
                                   lambda m: GLib.idle_add(self._finir, "erreur", m),
                                   self._son, son)
        try:
            self.diffusion.demarrer()
        except (GLib.Error, RuntimeError) as err:
            raise ErreurRtsp(f"écran virtuel indisponible ({err})") from err
        self._sources.append(GLib.timeout_add_seconds(self._veille, self._maintenir))
        self._sur_etat("diffusion", f"{mode.largeur}x{mode.hauteur} à {mode.ips} images/s")

    def _maintenir(self):
        if self._nego.veilles_sans_reponse >= 2:
            self._finir("erreur", "La TV ne répond plus.")
            return False
        return self._protege(self._nego.veille)

    def _finir(self, etat, detail):
        if not self._fini:
            self.arreter(prevenir=False)
            self._sur_etat(etat, detail)
        return False

    def arreter(self, prevenir=True):
        if self._fini:
            return
        self._fini = True
        if prevenir and self._client and self._nego.en_lecture:
            try:
                # Laisser la TV terminer d'elle-même (elle répond TEARDOWN) :
                # coupée net, elle se croit occupée une quinzaine de secondes.
                self._nego.demander_arret()
                fin = time.monotonic() + 2
                while self._nego.en_lecture and (reste := fin - time.monotonic()) > 0:
                    self._client.settimeout(reste)
                    octets = self._client.recv(16384)
                    if not octets:
                        break
                    self._nego.recevoir(octets)
            except (OSError, ErreurRtsp):
                pass
        if self._delai:
            GLib.source_remove(self._delai)
        contexte = GLib.MainContext.default()
        for ident in self._sources:
            source = contexte.find_source_by_id(ident)
            if source:
                source.destroy()
        if self.diffusion:
            self.diffusion.arreter()
        for prise in (self._client, self._ecoute):
            if prise:
                prise.close()
