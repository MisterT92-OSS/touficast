# SPDX-License-Identifier: GPL-3.0-or-later
"""Fausse TV Samsung : mêmes réponses que la S90F, enregistre le flux reçu."""
import re, socket, struct, sys, threading, time
CAPS = ("wfd_content_protection: HDCP2.1 port=9999\r\n"
        "wfd_video_formats: 40 00 01 10 000001e3 0f3fffff 00000fff 00 0000 00c8 01 none none\r\n"
        "wfd_audio_codecs: LPCM 00000003 00, AAC 00000001 00\r\n"
        "wfd_client_rtp_ports: RTP/AVP/UDP;unicast 19000 0 mode=play\r\n")

PROFILS = {  # construits d'après la norme, et non relevés sur de vrais appareils
    "samsung": CAPS,
    "adaptateur": CAPS.replace("1e3 0f3fffff 00000fff", "1e3 00000000 00000000").replace("LPCM 00000003 00, AAC 00000001 00", "LPCM 00000002 00"),
    "projecteur": "wfd_video_formats: 41 00 01 02 00000001 00000200 00000000 00 0000 0000 00 none none\r\nwfd_audio_codecs: LPCM 00000002 00\r\nwfd_client_rtp_ports: RTP/AVP/UDP;unicast 19000 0 mode=play\r\n",
    "minimal": "wfd_video_formats: 00 00 01 01 00000001 00000000 00000000 00 0000 0000 00 none none\r\nwfd_audio_codecs: none\r\nwfd_client_rtp_ports: RTP/AVP/UDP;unicast 19000 0 mode=play\r\n"}


def tv(pc, moi, duree, fichier, fin="teardown", port=7236, profil="samsung"):
    r = {"paquets": 0, "perdus": 0, "m4": "", "veilles": 0, "octets": 0, "premier": None}
    udp = socket.socket(socket.AF_INET, socket.SOCK_DGRAM); udp.bind((moi, 19000)); udp.settimeout(.5)
    stop = threading.Event()
    def rtp():
        seq = None
        with open(fichier, "wb") as f:
            while not stop.is_set():
                try: d = udp.recv(2048)
                except TimeoutError: continue
                n = int.from_bytes(d[2:4], "big")
                if seq is not None: r["perdus"] += (n - seq - 1) % 65536
                seq = n; r["paquets"] += 1; r["octets"] += len(d); r["premier"] = r["premier"] or time.monotonic(); f.write(d[12:])
    th = threading.Thread(target=rtp); th.start()
    s = socket.create_connection((pc, port), 5, (moi, 0)); s.settimeout(.5); t0 = time.monotonic()
    buf = b""; cs = 0; joue = None; idr = 0
    def req(m, corps=""):
        nonlocal cs; cs += 1
        s.sendall(f"{m} rtsp://{pc}:7236/wfd1.0/streamid=0 RTSP/1.0\r\nCSeq: {cs}\r\nContent-Length: {len(corps)}\r\nContent-Length: {len(corps)}\r\n\r\n{corps}".encode())
    try:
        while True:
            if joue and time.monotonic() - joue > duree:
                if fin == "teardown": req("TEARDOWN"); time.sleep(.5)
                if fin == "coupure":  # Wi-Fi perdu : erreur réseau, sans fermeture propre
                    s.setsockopt(socket.SOL_SOCKET, socket.SO_LINGER, struct.pack("ii", 1, 0))
                break
            if joue and time.monotonic() - joue > 2 * (idr + 1): idr += 1; req("SET_PARAMETER", "wfd_idr_request\r\n")
            try: d = s.recv(8192)
            except TimeoutError: continue
            if not d: r["ferme"] = True; break
            buf += d
            while b"\r\n\r\n" in buf:
                h, reste = buf.split(b"\r\n\r\n", 1); h = h.decode()
                n = int((re.search(r"Content-Length: (\d+)", h) or [0, 0])[1])
                if len(reste) < n: break
                corps, buf = reste[:n].decode(), reste[n:]
                if h.startswith("RTSP"):
                    if "Transport:" in h: req("PLAY")
                    elif "Range:" in h: joue = time.monotonic()
                    continue
                c = re.search(r"CSeq: (\d+)", h)[1]
                rep = PROFILS[profil] if "wfd_video_formats\r\n" in corps else ""
                s.sendall(f"RTSP/1.0 200 OK\r\nCSeq: {c}\r\nContent-Length: {len(rep)}\r\n\r\n{rep}".encode())
                if h.startswith("OPTIONS"): req("OPTIONS")
                if "wfd_presentation_URL" in corps: r["m4"] = corps
                if "SETUP" in corps: req("SETUP")
                if "TEARDOWN" in corps: r["arret_pc"] = True; req("TEARDOWN")
                if h.startswith("GET_PARAMETER") and not corps: r["veilles"] += 1
    finally:
        stop.set(); th.join(); s.close(); udp.close()
    r["delai_image"] = round(r["premier"] - t0, 2) if r["premier"] else None
    return r
