# SPDX-License-Identifier: GPL-3.0-or-later
"""Dialogue direct avec wpa_supplicant (groupe netdev, sans root).

NetworkManager impose son propre « go_intent » et ne laisse pas choisir le
canal du lien direct ; il faut les deux pour marcher hors du 5 GHz.
"""
import os
import re
import socket
import tempfile
import time

DOSSIER = "/run/wpa_supplicant"
MAC = re.compile(r"[0-9a-f]{2}(:[0-9a-f]{2}){5}\Z")
# Source WFD, session disponible, port RTSP 7236, 50 Mbit/s
WFD_SOURCE = "000600101c440032"


class ErreurWpa(Exception):
    pass


class Wpa:
    def __init__(self, interface):
        self._dossier = tempfile.mkdtemp(prefix="ecran-tv-")
        os.chmod(self._dossier, 0o755)  # wpa_supplicant doit pouvoir répondre
        self._prises = []
        self._cmd = self._ouvrir(interface, "cmd")
        self._evt = self._ouvrir(interface, "evt")
        self._evt.send(b"ATTACH")
        if self._evt.recv(64) != b"OK\n":
            raise ErreurWpa("abonnement refusé")

    def _ouvrir(self, interface, nom):
        prise = socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM)
        chemin = os.path.join(self._dossier, nom)
        prise.bind(chemin)
        os.chmod(chemin, 0o777)
        self._prises.append((prise, chemin))
        prise.settimeout(5)
        prise.connect(os.path.join(DOSSIER, interface))
        return prise

    def commande(self, texte, verifier=True):
        self._cmd.send(texte.encode())
        reponse = self._cmd.recv(8192).decode(errors="replace").strip()
        if verifier and reponse.startswith(("FAIL", "UNKNOWN")):
            raise ErreurWpa(f"{texte.split()[0]} : {reponse}")
        return reponse

    def evenements(self, duree):
        """Rend les évènements (sans le préfixe de niveau) pendant « duree » s."""
        fin = time.monotonic() + duree
        while (reste := fin - time.monotonic()) > 0:
            self._evt.settimeout(reste)
            try:
                brut = self._evt.recv(8192)
            except TimeoutError:
                return
            yield re.sub(r"^<\d>", "", brut.decode(errors="replace"))

    def fermer(self):
        for prise, chemin in self._prises:
            prise.close()
            try:
                os.unlink(chemin)
            except OSError:
                pass
        os.rmdir(self._dossier)
