# SPDX-License-Identifier: GPL-3.0-or-later
"""Associe Windows+K au panneau dans GNOME, sans toucher aux autres raccourcis."""
from gi.repository import Gio

SCHEMA = "org.gnome.settings-daemon.plugins.media-keys"
CHEMIN = "/org/gnome/settings-daemon/plugins/media-keys/custom-keybindings/ecran-tv/"
TOUCHE = "<Super>k"


def activer(reglages=None, ouvrir=None):
    """Rend un message ; ne remplace jamais un raccourci existant."""
    reglages = reglages or Gio.Settings.new(SCHEMA)
    ouvrir = ouvrir or (lambda c: Gio.Settings.new_with_path(SCHEMA + ".custom-keybinding", c))
    liste = list(reglages.get_strv("custom-keybindings"))
    for chemin in liste:
        autre = ouvrir(chemin)
        if chemin != CHEMIN and autre.get_string("binding").lower() == TOUCHE.lower():
            return False, f"Windows+K sert déjà à « {autre.get_string('name')} » : rien n'a été changé."
    notre = ouvrir(CHEMIN)
    notre.set_string("name", "TouFiCast : diffuser sur un écran sans fil")
    notre.set_string("command", "touficast")
    notre.set_string("binding", TOUCHE)
    if CHEMIN not in liste:
        reglages.set_strv("custom-keybindings", [*liste, CHEMIN])
    Gio.Settings.sync()
    return True, "Windows+K ouvre maintenant le panneau de diffusion."
