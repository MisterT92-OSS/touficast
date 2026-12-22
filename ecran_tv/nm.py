# SPDX-License-Identifier: GPL-3.0-or-later
"""Activation temporaire annoncée à NetworkManager.

NetworkManager supprime tout groupe Wi-Fi Direct qu'il n'attend pas. On lui
fait donc activer une connexion volatile (jamais enregistrée) vers la TV ;
la négociation, elle, est menée par lien.py.
"""
import time
import uuid

from gi.repository import Gio, GLib

NM = "org.freedesktop.NetworkManager"
RACINE = "/org/freedesktop/NetworkManager"
CONFIG, ACTIVE, ECHEC = 50, 100, 120


class Activation:
    def __init__(self, mac, wfd):
        self._bus = Gio.bus_get_sync(Gio.BusType.SYSTEM)
        self._mac, self._wfd = mac.upper(), wfd
        self._actif = None
        self._appareil = next(
            c for c in self._appel(RACINE, NM, "GetAllDevices")[0]
            if self._lire(c, NM + ".Device", "DeviceType") == 30)

    def _appel(self, chemin, interface, methode, args=None):
        return self._bus.call_sync(NM, chemin, interface, methode, args, None,
                                   Gio.DBusCallFlags.NONE, 5000, None).unpack()

    def _lire(self, chemin, interface, nom):
        return self._appel(chemin, "org.freedesktop.DBus.Properties", "Get",
                           GLib.Variant("(ss)", (interface, nom)))[0]

    def etat(self):
        try:
            return self._lire(self._appareil, NM + ".Device", "State")
        except GLib.Error:
            return 0

    def _pair(self):
        for c in self._lire(self._appareil, NM + ".Device.WifiP2P", "Peers"):
            try:
                if self._lire(c, NM + ".WifiP2PPeer", "HwAddress").upper() == self._mac:
                    return c
            except GLib.Error:
                pass
        return None

    def demarrer(self, client=False, attente=6):
        """« client » : la TV est point d'accès et donne l'adresse. Rend True quand NetworkManager attend le groupe."""
        self.arreter()
        fin = time.monotonic() + attente
        while not (pair := self._pair()):
            if time.monotonic() > fin:
                return False
            time.sleep(0.2)
        v = GLib.Variant
        rien = {"method": v("s", "disabled")}  # l'adresse vient de l'assistant
        # Ni route, ni DNS : la TV ne doit rien pouvoir détourner.
        ipv4 = {"method": v("s", "auto"), "never-default": v("b", True),
                "ignore-auto-dns": v("b", True), "ignore-auto-routes": v("b", True),
                "dhcp-timeout": v("i", 2**31 - 1)} if client else rien
        reglages = {
            "connection": {"id": v("s", "TouFiCast (temporaire)"), "type": v("s", "wifi-p2p"),
                           "uuid": v("s", str(uuid.uuid4())), "autoconnect": v("b", False)},
            "wifi-p2p": {"peer": v("s", self._mac), "wfd-ies": v("ay", self._wfd)},
            "ipv4": ipv4, "ipv6": rien}
        options = {"persist": v("s", "volatile"), "bind-activation": v("s", "dbus-client")}
        self._actif = self._appel(RACINE, NM, "AddAndActivateConnection2", v(
            "(a{sa{sv}}ooa{sv})", (reglages, self._appareil, pair, options)))[1]
        while time.monotonic() < fin:
            if self.etat() in (CONFIG, 60, 70, 80, 90, ACTIVE):
                return True
            time.sleep(0.05)
        return False

    def attendre_active(self, duree=8, sans_ip=False):
        """« sans_ip » : l'assistant, et non NetworkManager, donne l'adresse."""
        fin = time.monotonic() + duree
        while time.monotonic() < fin:
            if self.etat() in ((70, 80, 90, ACTIVE) if sans_ip else (ACTIVE,)):
                return True
            time.sleep(0.1)
        return False

    def adresse_tv(self):
        """Adresse du serveur DHCP, donc de la TV quand elle est point d'accès."""
        dhcp = self._lire(self._actif, NM + ".Connection.Active", "Dhcp4Config")
        options = self._lire(dhcp, NM + ".DHCP4Config", "Options")
        return options.get("dhcp_server_identifier") or options.get("routers", "").split(" ")[0]

    def arreter(self):
        actif, self._actif = self._actif, None
        if actif:
            try:
                self._appel(RACINE, NM, "DeactivateConnection", GLib.Variant("(o)", (actif,)))
            except GLib.Error:
                pass  # déjà arrêtée
