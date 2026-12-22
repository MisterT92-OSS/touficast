# SPDX-License-Identifier: GPL-3.0-or-later
"""Sortie son « TV » présente seulement pendant la diffusion."""
import subprocess

NOM = "ecran_tv"


def _pactl(*args):
    return subprocess.run(["pactl", *args], capture_output=True, text=True, timeout=5).stdout.strip()


def nettoyer():
    """Retire une sortie laissée par un arrêt brutal."""
    for ligne in _pactl("list", "short", "modules").splitlines():
        champs = ligne.split("\t")
        if len(champs) > 2 and f"sink_name={NOM}" in champs[2].split():
            _pactl("unload-module", champs[0])


class Son:
    def __init__(self):
        nettoyer()
        self._avant = _pactl("get-default-sink")
        self._module = _pactl("load-module", "module-null-sink", f"sink_name={NOM}",
                              "sink_properties=device.description=TV")
        self.source = f"{NOM}.monitor" if self._module.isdigit() else None
        if self.source:
            _pactl("set-default-sink", NOM)

    def arreter(self):
        if self.source:
            # Ne pas écraser un choix fait par l'utilisateur entre-temps.
            if self._avant and _pactl("get-default-sink") == NOM:
                _pactl("set-default-sink", self._avant)
            _pactl("unload-module", self._module)
            self.source = None
