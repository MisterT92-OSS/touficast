#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Journal détaillé de toutes les interfaces wpa_supplicant : FICHIER DURÉE"""
import os, re, select, sys, time
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from ecran_tv.wpa import DOSSIER, ErreurWpa, Wpa
os.umask(0o077); vus, t0 = {}, time.monotonic()
with open(sys.argv[1], "w") as f:
    while time.monotonic() - t0 < float(sys.argv[2]):
        for n in os.listdir(DOSSIER):
            if n not in vus and n != "wlo1":
                try: vus[n] = Wpa(n); vus[n]._evt.send(b"LEVEL 2"); f.write(f"### {n}\n")
                except (OSError, ErreurWpa): pass
        prises = {w._evt: n for n, w in vus.items() if w}
        for p in select.select(list(prises), [], [], .05)[0]:
            try: d = p.recv(8192).decode(errors="replace")
            except OSError: vus[prises[p]] = None; continue
            d = re.sub(r"(?i)(psk|passphrase|key|pin)([^ ]*=)\S+", r"\1\2***", re.sub(r"^<\d>", "", d))
            f.write(f"{time.time():.2f} {prises[p][:12]} {d}\n"); f.flush()
