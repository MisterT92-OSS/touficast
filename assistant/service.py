# SPDX-License-Identifier: GPL-3.0-or-later
"""Service D-Bus système : prépare le lien PC-TV pour la session active.

Lancé à la demande, il s'arrête après une minute d'inactivité et défait
tout si l'application disparaît. Droits vérifiés par polkit.
"""
import signal
import sys

from gi.repository import Gio, GLib

from .reseau import Lien, Refus, retirer_parefeu, supprimer_orphelines

NOM = "io.github.ecran_tv.Assistant"
CHEMIN = "/io/github/ecran_tv/Assistant"
ACTION = "io.github.ecran_tv.diffuser"
XML = f"""<node><interface name="{NOM}">
<method name="Preparer"><arg type="s" direction="in"/><arg type="s" direction="in"/>
<arg type="s" direction="out"/><arg type="s" direction="out"/></method>
<method name="Proteger"><arg type="s" direction="in"/><arg type="s" direction="in"/>
<arg type="s" direction="out"/><arg type="s" direction="out"/></method>
<method name="Liberer"/>
<method name="Nettoyer"><arg type="as" direction="out"/></method>
</interface></node>"""


class Service:
    def __init__(self):
        self.boucle = GLib.MainLoop()
        self.bus = Gio.bus_get_sync(Gio.BusType.SYSTEM)
        self.lien = self.proprietaire = self.guet = None
        self.repos = 0
        retirer_parefeu()  # restes d'un arrêt brutal
        self.bus.register_object(CHEMIN, Gio.DBusNodeInfo.new_for_xml(XML).interfaces[0],
                                 self.appel, None, None)
        Gio.bus_own_name_on_connection(self.bus, NOM, Gio.BusNameOwnerFlags.NONE, None,
                                       lambda *_: self.boucle.quit())
        GLib.timeout_add_seconds(10, self.surveiller)
        for s in (signal.SIGTERM, signal.SIGINT):
            GLib.unix_signal_add(GLib.PRIORITY_HIGH, s, self.boucle.quit)

    def autorise(self, expediteur):
        r = self.bus.call_sync(
            "org.freedesktop.PolicyKit1", "/org/freedesktop/PolicyKit1/Authority",
            "org.freedesktop.PolicyKit1.Authority", "CheckAuthorization",
            GLib.Variant("((sa{sv})sa{ss}us)", (
                ("system-bus-name", {"name": GLib.Variant("s", expediteur)}), ACTION, {}, 0, "")),
            None, Gio.DBusCallFlags.NONE, 5000, None).unpack()
        return r[0][0] is True

    def appel(self, _bus, expediteur, _chemin, _interface, methode, args, retour):
        self.repos = 0
        try:
            if not self.autorise(expediteur):
                raise Refus("non autorisé")
            if self.proprietaire not in (None, expediteur):
                raise Refus("une diffusion est déjà en cours")
            if methode in ("Preparer", "Proteger"):
                self.liberer()
                self.lien = (Lien if methode == "Preparer" else Lien.client)(*args.unpack())
                adresses = self.lien.ouvrir()
                self.proprietaire = expediteur
                self.guet = Gio.bus_watch_name_on_connection(
                    self.bus, expediteur, Gio.BusNameWatcherFlags.NONE, None,
                    lambda *_: self.liberer())
                retour.return_value(GLib.Variant("(ss)", adresses))
            elif methode == "Liberer":
                self.liberer()
                retour.return_value(None)
            elif methode == "Nettoyer":
                faites = [] if self.lien else supprimer_orphelines(self.suivies())
                retour.return_value(GLib.Variant("(as)", (faites,)))
        except Exception as err:  # toujours répondre, délai dépassé compris
            if self.lien and not self.proprietaire:
                self.lien = None
            if not isinstance(err, Refus):
                print(f"{methode} : {err!r}", file=sys.stderr)
            retour.return_dbus_error(NOM + ".Refus", str(err))

    def suivies(self):
        """Interfaces encore gérées par wpa_supplicant : on n'y touche pas."""
        wpa = "fi.w1.wpa_supplicant1"
        prop = lambda c, i, p: self.bus.call_sync(
            wpa, c, "org.freedesktop.DBus.Properties", "Get", GLib.Variant("(ss)", (i, p)),
            None, Gio.DBusCallFlags.NONE, 3000, None).unpack()[0]
        return {prop(c, wpa + ".Interface", "Ifname")
                for c in prop("/fi/w1/wpa_supplicant1", wpa, "Interfaces")}

    def liberer(self):
        if self.guet:
            Gio.bus_unwatch_name(self.guet)
        lien, self.lien, self.proprietaire, self.guet = self.lien, None, None, None
        if lien:
            lien.fermer()

    def surveiller(self):
        if self.lien:
            if self.lien.dhcp and self.lien.dhcp.poll() is not None:
                print("serveur DHCP arrêté", file=sys.stderr)
                self.liberer()
            return True
        self.repos += 1
        if self.repos >= 6:
            self.boucle.quit()
        return True

    def executer(self):
        try:
            self.boucle.run()
        finally:
            self.liberer()


if __name__ == "__main__":
    Service().executer()
