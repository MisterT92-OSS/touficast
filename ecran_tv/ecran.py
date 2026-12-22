# SPDX-License-Identifier: GPL-3.0-or-later
"""Choix de l'écran virtuel selon le bureau : GNOME ou KDE Plasma."""
from gi.repository import Gio, GLib

from . import ecran_kde, ecran_virtuel


def _present(nom):
    return Gio.bus_get_sync(Gio.BusType.SESSION).call_sync(
        "org.freedesktop.DBus", "/org/freedesktop/DBus", "org.freedesktop.DBus", "NameHasOwner",
        GLib.Variant("(s)", (nom,)), None, Gio.DBusCallFlags.NONE, 3000, None).unpack()[0]


def nouvel_ecran(largeur=1920, hauteur=1080):
    if _present(ecran_virtuel.DEST):
        return ecran_virtuel.EcranVirtuel()
    if _present(ecran_kde.DEST):
        return ecran_kde.EcranKde(largeur, hauteur)
    raise RuntimeError("Ce bureau ne sait pas créer d'écran étendu (GNOME 48 ou KDE Plasma 6 requis).")
