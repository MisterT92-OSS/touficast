# SPDX-License-Identifier: GPL-3.0-or-later
"""Écran virtuel + son -> MPEG-TS/RTP vers la TV, avec débit adaptatif."""
import fcntl
import struct
import termios

import gi
gi.require_version("Gst", "1.0")
gi.require_version("GstVideo", "1.0")
from gi.repository import GLib, Gst, GstVideo

from .debit import Debit
from .ecran import nouvel_ecran
from .ecran_kde import EcranKde
from .son_pcm import CAPTURE, SonPcm
from .video import chaine_video


class Diffusion:
    def __init__(self, mode, ip_pc, ip_tv, port_tv, port_source, sur_erreur,
                 source_son=None, codec=None):
        Gst.init(None)
        self._mode, self._sur_erreur, self._son = mode, sur_erreur, source_son if codec else None
        self._codec = codec
        self._adresses = (ip_pc, port_source, ip_tv, port_tv)
        self._debit = Debit(max(4000, round(14000 * min(1, mode.largeur * mode.hauteur * mode.ips
                                                     / (1920 * 1080 * 60)) ** 0.75)))
        self._ecran = nouvel_ecran()
        self._pipeline = self._minuterie = None
        self.attentes = []

    def demarrer(self):
        self._ecran.demarrer(self._sur_flux,
                             lambda texte="Le bureau a arrêté le partage.": self._sur_erreur(texte))

    def _sur_flux(self, node):
        m = self._mode
        ip_pc, port_pc, ip_tv, port_tv = self._adresses
        carte = "program_map,sink_4113=1" + (",sink_4352=1" if self._son else "")
        texte = (
            f"mpegtsmux name=mux alignment=7 prog-map={carte} pat-interval=9000 "
            "pmt-interval=9000 pcr-interval=3600 "
            "! rtpmp2tpay pt=33 mtu=1328 ! udpsink name=sortie sync=false async=false "
            f"host={ip_tv} port={port_tv} bind-address={ip_pc} bind-port={port_pc} "
            + chaine_video(node, m.largeur, m.hauteur, m.ips, self._debit.actuel, isinstance(self._ecran, EcranKde)) +
            " ! video/x-h264,stream-format=byte-stream,alignment=au ! queue ! mux.sink_4113 ")
        if self._son:
            texte += (
                f"pulsesrc device={self._son} do-timestamp=true buffer-time=60000 latency-time=10000 "
                "! audioconvert ! audioresample ! "
                + (CAPTURE if self._codec == "lpcm" else
                   "audio/x-raw,rate=48000,channels=2 ! avenc_aac bitrate=128000 ! aacparse")
                + " ! queue ! mux.sink_4352")
        self._pipeline = Gst.parse_launch(texte)
        if self._son and self._codec == "lpcm":
            self._pcm = SonPcm(self._pipeline)
        bus = self._pipeline.get_bus()
        bus.add_signal_watch()
        bus.connect("message::error", self._erreur)
        self._pipeline.set_state(Gst.State.PLAYING)
        self._minuterie = GLib.timeout_add(250, self._regler)

    def _erreur(self, _bus, message):
        erreur, detail = message.parse_error()
        print("GStreamer :", erreur.message, detail)
        self._sur_erreur("la capture ou l'encodage s'est arrêté")

    def image_cle(self):
        if self._pipeline:
            self._pipeline.get_by_name("encodeur").get_static_pad("src").send_event(
                GstVideo.video_event_new_upstream_force_key_unit(Gst.CLOCK_TIME_NONE, True, 0))

    def _regler(self):
        prise = self._pipeline.get_by_name("sortie").get_property("used-socket")
        if prise:
            attente = struct.unpack("i", fcntl.ioctl(prise.get_fd(), termios.TIOCOUTQ, b"\0" * 4))[0]
            self.attentes = [*self.attentes[-40:], attente]
            nouveau = self._debit.observer(attente)
            if nouveau:
                self._pipeline.get_by_name("encodeur").set_property("bitrate", nouveau)
                print(f"débit réglé à {nouveau} kbit/s")
        return True

    @property
    def octets_envoyes(self):
        return self._pipeline.get_by_name("sortie").get_property("bytes-served") if self._pipeline else 0

    def arreter(self):
        if self._minuterie:
            GLib.source_remove(self._minuterie)
            self._minuterie = None
        if self._pipeline:
            self._pipeline.get_bus().remove_signal_watch()
            self._pipeline.set_state(Gst.State.NULL)
            self._pipeline = None
        self._ecran.arreter()
