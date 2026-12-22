# SPDX-License-Identifier: GPL-3.0-or-later
"""Détection des TV Miracast proches, par NetworkManager (Wi-Fi Direct)."""
from dataclasses import dataclass

from gi.repository import Gio, GLib

NM = "org.freedesktop.NetworkManager"
TYPE_WIFI_P2P = 30


@dataclass(frozen=True)
class Tele:
    chemin: str
    nom: str
    adresse: str
    signal: int


def est_recepteur(ies: bytes) -> bool:
    """Vrai si les données WFD annoncent un écran. Entrée non fiable (radio)."""
    i = 0
    while i + 3 <= len(ies):
        ident, taille = ies[i], int.from_bytes(ies[i + 1:i + 3], "big")
        bloc = ies[i + 3:i + 3 + taille]
        if len(bloc) < taille:
            return False
        if ident == 0:  # WFD Device Information ; bits 0-1 : 0 = source
            return taille >= 6 and (bloc[1] & 0b11) != 0
        i += 3 + taille
    return False


def nom_sur(nom: str) -> str:
    """Nom affichable : sans caractère de contrôle, longueur bornée."""
    propre = "".join(c for c in nom if c.isprintable()).strip()
    return propre[:48] or "Écran sans nom"


class Detecteur:
    """Appelle sur_changement(list[Tele]) à chaque évolution."""

    def __init__(self, sur_changement):
        self._bus = Gio.bus_get_sync(Gio.BusType.SYSTEM)
        self._sur_changement = sur_changement
        self._appareil = None
        self._minuteries = []

    def _appel(self, chemin, interface, methode, args=None):
        return self._bus.call_sync(NM, chemin, interface, methode, args, None,
                                   Gio.DBusCallFlags.NONE, 3000, None).unpack()

    def _proprietes(self, chemin, interface):
        return self._appel(chemin, "org.freedesktop.DBus.Properties", "GetAll",
                           GLib.Variant("(s)", (interface,)))[0]

    def _trouver_appareil(self):
        for chemin in self._appel("/org/freedesktop/NetworkManager", NM, "GetAllDevices")[0]:
            if self._proprietes(chemin, NM + ".Device")["DeviceType"] == TYPE_WIFI_P2P:
                return chemin
        return None

    @property
    def actif(self):
        return bool(self._minuteries)

    def demarrer(self) -> bool:
        """Lance la recherche ; False si le PC n'a pas de Wi-Fi Direct actif."""
        self._appareil = self._trouver_appareil()
        if not self._appareil:
            return False
        self._chercher()
        self._minuteries = [GLib.timeout_add_seconds(8, self._chercher),
                            GLib.timeout_add(1000, self._relever)]
        return True

    def _chercher(self):
        try:
            self._appel(self._appareil, NM + ".Device.WifiP2P", "StartFind",
                        GLib.Variant("(a{sv})", ({"timeout": GLib.Variant("i", 30)},)))
        except GLib.Error as err:
            print("recherche refusée :", err.message)
        return True

    def _relever(self):
        teles = []
        try:
            pairs = self._proprietes(self._appareil, NM + ".Device.WifiP2P")["Peers"]
        except GLib.Error:
            pairs = []
        for chemin in pairs:
            try:
                p = self._proprietes(chemin, NM + ".WifiP2PPeer")
            except GLib.Error:
                continue  # disparu entre-temps
            if est_recepteur(bytes(p.get("WfdIEs", []))):
                teles.append(Tele(chemin, nom_sur(p["Name"]), p["HwAddress"], p["Strength"]))
        self._sur_changement(sorted(teles, key=lambda t: (t.nom, t.adresse)))
        return True

    def arreter(self):
        for m in self._minuteries:
            GLib.source_remove(m)
        self._minuteries = []
        if self._appareil:
            try:
                self._appel(self._appareil, NM + ".Device.WifiP2P", "StopFind")
            except GLib.Error:
                pass
            self._appareil = None
