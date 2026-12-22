# SPDX-License-Identifier: GPL-3.0-or-later
"""Écran virtuel GNOME, demandé directement à Mutter (sans dialogue du portail).

L'écran existe tant que la session D-Bus existe : stop() ou la fin du
processus le font disparaître.
"""
from gi.repository import Gio, GLib

DEST = "org.gnome.Mutter.ScreenCast"
CHEMIN = "/org/gnome/Mutter/ScreenCast"
CURSEUR_INCRUSTE = 1


class EcranVirtuel:
    def __init__(self):
        self._bus = Gio.bus_get_sync(Gio.BusType.SESSION)
        self._session = None
        self._abonnements = []

    def _appel(self, chemin, interface, methode, args=None, retour=None):
        return self._bus.call_sync(
            DEST, chemin, interface, methode, args,
            GLib.VariantType(retour) if retour else None,
            Gio.DBusCallFlags.NONE, 5000, None)

    def demarrer(self, sur_flux, sur_fermeture=None):
        """Crée l'écran ; appelle sur_flux(node_id) quand PipeWire est prêt."""
        # Pas de « is-platform » : GNOME garde ainsi son témoin de partage.
        self._session, = self._appel(
            CHEMIN, DEST, "CreateSession",
            GLib.Variant("(a{sv})", ({},)), "(o)").unpack()
        flux, = self._appel(
            self._session, DEST + ".Session", "RecordVirtual",
            GLib.Variant("(a{sv})", ({
                "cursor-mode": GLib.Variant("u", CURSEUR_INCRUSTE),
            },)), "(o)").unpack()

        self._abonnements.append(self._bus.signal_subscribe(
            DEST, DEST + ".Stream", "PipeWireStreamAdded", flux, None,
            Gio.DBusSignalFlags.NONE,
            lambda *a: sur_flux(a[5].unpack()[0])))
        if sur_fermeture:
            self._abonnements.append(self._bus.signal_subscribe(
                DEST, DEST + ".Session", "Closed", self._session, None,
                Gio.DBusSignalFlags.NONE, lambda *a: sur_fermeture()))
        self._appel(self._session, DEST + ".Session", "Start")

    def arreter(self):
        for ident in self._abonnements:
            self._bus.signal_unsubscribe(ident)
        self._abonnements.clear()
        if self._session:
            session, self._session = self._session, None
            try:
                self._appel(session, DEST + ".Session", "Stop")
            except GLib.Error:
                pass  # déjà fermée par GNOME
