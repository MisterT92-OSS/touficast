# SPDX-License-Identifier: GPL-3.0-or-later
"""Débit adaptatif : baisse vite quand le Wi-Fi sature, remonte lentement."""


class Debit:
    def __init__(self, maximum=14000, minimum=2500):
        self.maximum, self.minimum = maximum, minimum
        self.actuel = maximum
        self._calme = 0
        self._mesures = []

    def observer(self, octets_en_attente):
        """À appeler 4 fois par seconde. Rend le nouveau débit, ou None."""
        # Le noyau compte ~1,75 fois la taille utile des paquets. Le minimum des
        # 3 dernières mesures ignore la pointe normale d'une image clé.
        self._mesures = [*self._mesures[-2:], octets_en_attente / 1.75]
        if len(self._mesures) < 3:
            return None
        retard_ms = min(self._mesures) * 8 / self.actuel  # kbit/s = bits par ms
        if retard_ms > 60:
            self._calme = 0
            self._mesures = []
            nouveau = max(self.minimum, int(self.actuel * 0.7))
        else:
            self._calme = self._calme + 1 if retard_ms < 15 else 0
            if self._calme < 20:  # 5 s sans file d'attente
                return None
            self._calme = 0
            nouveau = min(self.maximum, int(self.actuel * 1.12) + 1)
        if nouveau == self.actuel:
            return None
        self.actuel = nouveau
        return nouveau
