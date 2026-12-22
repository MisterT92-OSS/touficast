# SPDX-License-Identifier: GPL-3.0-or-later
import sys

if sys.argv[1:] == ["--raccourci"]:
    import os
    if "KDE" in os.environ.get("XDG_CURRENT_DESKTOP", ""):
        sys.exit("Sous KDE, Windows+K est proposé d'office. Sinon : Configuration du système >\n"
                 "Raccourcis clavier > Ajouter > Application > TouFiCast.")
    from .raccourci import activer
    reussi, message = activer()
    print(message)
    sys.exit(not reussi)
if sys.argv[1:]:
    sys.exit("TouFiCast – Salem, World!\nUsage : touficast [--raccourci]\n"
             "Sans option : panneau de diffusion. --raccourci : l'associer à Windows+K.")
from .panneau import Application
sys.exit(Application().run(sys.argv[:1]))
