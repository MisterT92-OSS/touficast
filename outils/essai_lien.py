#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Établit seulement le lien direct (PC point d'accès), l'observe, le défait."""
import os, subprocess, sys, time
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from ecran_tv.wpa import MAC, WFD_SOURCE, ErreurWpa, Wpa

tv, freq = sys.argv[1].lower(), int(sys.argv[2])
assert MAC.match(tv)
w = Wpa("p2p-dev-wlo1"); t0 = time.monotonic(); groupe = None
dire = lambda *a: print(f"[{time.monotonic()-t0:5.1f}s]", *a, flush=True)
try:
    if os.environ.get("DETAIL"):
        w._evt.send(b"LEVEL 2")  # journal P2P détaillé, pour cet abonné seulement
    ancien = w.commande("WFD_SUBELEM_GET 0", False), w.commande("GET wifi_display", False)
    w.commande("SET wifi_display 1"); w.commande("WFD_SUBELEM_SET 0 " + WFD_SOURCE)
    w.commande("P2P_FIND 15")
    for e in w.evenements(15):
        if e.startswith("P2P-DEVICE-FOUND " + tv): dire("TV trouvée"); break
    else: sys.exit("TV introuvable : est-elle en mode Recopie d'écran ?")
    w.commande("P2P_STOP_FIND")
    w.commande(f"P2P_CONNECT {tv} pbc go_intent=15 freq={freq}")
    def flux(limite, pas=2.0):
        """Redemande tant que la TV se dit « pas prête » et que rien n'a commencé."""
        fin = time.monotonic() + limite; relance = time.monotonic() + pas; essais = 1
        while time.monotonic() < fin:
            for e in w.evenements(0.3):
                if e.startswith(("P2P-GO-NEG-SUCCESS", "P2P-GROUP")): relance = fin
                yield e
            if time.monotonic() >= relance and relance != fin:
                w.commande("P2P_CANCEL", False); essais += 1
                w.commande(f"P2P_CONNECT {tv} pbc go_intent=15 freq={freq}", False)
                dire("nouvelle demande", essais); relance = time.monotonic() + pas
    for e in flux(32):
        if e.startswith(("CTRL-EVENT-SCAN", "P2P-DEVICE-", "CTRL-EVENT-BSS")): continue
        dire(e[:200] if "psk=" not in e and "passphrase" not in e else " ".join(e.split()[:4]))
        if e.startswith("P2P-GROUP-STARTED"):
            groupe = e.split()[1]
            print(subprocess.run(["/usr/sbin/iw", "dev", groupe, "info"], capture_output=True, text=True).stdout)
        if e.startswith("AP-STA-CONNECTED"):
            time.sleep(4)
            print(subprocess.run(["/usr/sbin/iw", "dev", groupe or "wlo1", "station", "dump"], capture_output=True, text=True).stdout[:600])
            print("LIEN ÉTABLI"); break
        if e.startswith(("P2P-GO-NEG-FAILURE", "P2P-GROUP-FORMATION-FAILURE")): break
finally:
    if groupe: dire("retrait du groupe", w.commande("P2P_GROUP_REMOVE " + groupe, False))
    dire("annulation", w.commande("P2P_CANCEL", False))
    w.commande("WFD_SUBELEM_SET 0 " + ("" if ancien[0].startswith(("FAIL", "UNKNOWN")) else ancien[0]), False)
    if ancien[1] in ("0", "1"): w.commande("SET wifi_display " + ancien[1], False)
    w.fermer(); time.sleep(1)
    print(subprocess.run("/usr/sbin/iw dev | grep Interface", shell=True, capture_output=True, text=True).stdout)
