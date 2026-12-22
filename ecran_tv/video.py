# SPDX-License-Identifier: GPL-3.0-or-later
"""Chaîne vidéo : écran virtuel -> H.264 pour Miracast."""
from gi.repository import Gst


def encodeur(ips, debit_kbits, kde=False):
    """Encodeur Intel/AMD (VA-API), sinon NVIDIA, sinon le processeur (x264)."""
    va = Gst.ElementFactory.make("vah264enc", None)
    if va:
        voulus = {"rate-control": "cbr", "bitrate": debit_kbits, "cpb-size": debit_kbits // 5,
                  "key-int-max": ips, "b-frames": 0, "ref-frames": 1, "target-usage": 6,
                  "aud": "true", "num-slices": 4}
        # Les réglages offerts dépendent du pilote : n'employer que les présents.
        return "vah264enc name=encodeur " + " ".join(
            f"{n}={v}" for n, v in voulus.items() if va.find_property(n))
    # Sous KDE, l'encodeur NVIDIA ralentit la capture (10 images/s contre 39 avec x264).
    if not kde and Gst.ElementFactory.make("nvh264enc", None):
        return ("nvh264enc name=encodeur preset=p2 tune=ultra-low-latency rc-mode=cbr zerolatency=true "
                f"bitrate={debit_kbits} vbv-buffer-size={debit_kbits // 5} gop-size={ips} bframes=0 aud=true")
    if Gst.ElementFactory.find("x264enc"):
        return ("x264enc name=encodeur speed-preset=ultrafast tune=zerolatency aud=true bframes=0 "
                f"bitrate={debit_kbits} vbv-buf-capacity=200 key-int-max={ips}")
    raise RuntimeError("aucun encodeur H.264 (installez gstreamer1.0-plugins-ugly)")


def chaine_video(node_id, largeur=1920, hauteur=1080, ips=60, debit_kbits=14000, kde=False):
    """Description GStreamer, de la capture au H.264 (constrained baseline)."""
    # GNOME 48 donne à l'écran virtuel la cadence demandée ici, puis son
    # limiteur saute des images (60 demandées : environ 36 reçues). En demander
    # le double en livre assez ; videorate ramène ensuite à la cadence voulue.
    cadence_ecran = 2 * ips
    if not kde:
        source = f"! video/x-raw,max-framerate={cadence_ecran}/1,width={largeur},height={hauteur} "
    else:  # KWin fixe la taille à la création et borne lui-même la cadence
        source = f"always-copy=true ! video/x-raw ! videoscale ! video/x-raw,width={largeur},height={hauteur} "
    return (
        f"pipewiresrc name=capture path={node_id} do-timestamp=true "
        f"keepalive-time=33 resend-last=true {source}"
        "! queue max-size-buffers=3 max-size-time=0 max-size-bytes=0 leaky=downstream "
        "! identity name=compteur silent=true "
        # Conversion par le processeur : la copie BGRx de vapostproc plafonne
        # à 15 i/s sur Meteor Lake, contre plus de 140 i/s par ce chemin.
        # Placée avant videorate pour ne pas reconvertir les images répétées.
        "! videoconvert n-threads=4 ! video/x-raw,format=NV12,colorimetry=bt709 "
        "! videorate name=cadence skip-to-first=true "
        f"! video/x-raw,framerate={ips}/1 "
        f"! {encodeur(ips, debit_kbits, kde)} "
        "! video/x-h264,profile=constrained-baseline,stream-format=byte-stream "
        "! h264parse config-interval=-1"
    )
