# SPDX-License-Identifier: GPL-3.0-or-later
"""Son PCM (LPCM), le format que tout récepteur Miracast doit accepter.

mpegtsmux ne sait pas le décrire comme Miracast l'exige (type 0x83) : on lui
donne donc des blocs déjà formés, et on réécrit la table des programmes (PMT).
"""
from gi.repository import Gst

BLOC = 1920  # 6 trames de 80 échantillons stéréo 16 bits, soit 10 ms
ENTETE = bytes((0xA0, 6, 0x00, 0x09))  # 6 trames ; 16 bits, 48 kHz, stéréo
PID_PMT, PID_VIDEO, PID_SON = 0x20, 0x1011, 0x1100
CAPTURE = ("audio/x-raw,format=S16BE,rate=48000,channels=2,layout=interleaved "
           f"! audiobuffersplit output-buffer-duration=1/100 ! appsink name=pcm "
           "emit-signals=true sync=false max-buffers=20 drop=true "
           # Un type que le multiplexeur transporte tel quel ; corrigé dans la PMT.
           "appsrc name=lpcm format=time is-live=true "
           "caps=audio/x-ac3,framed=true,rate=48000,channels=2")


def crc32_mpeg(octets):
    crc = 0xFFFFFFFF
    for o in octets:
        crc ^= o << 24
        for _ in range(8):
            crc = (crc << 1 ^ 0x04C11DB7 if crc & 0x80000000 else crc << 1) & 0xFFFFFFFF
    return crc


def section_pmt(version=0):
    flux = b"".join(bytes((t, 0xE0 | pid >> 8, pid & 255, 0xF0, 0))
                    for t, pid in ((0x1B, PID_VIDEO), (0x83, PID_SON)))
    corps = bytes((0, 1, 0xC1 | version << 1, 0, 0,
                   0xE0 | PID_VIDEO >> 8, PID_VIDEO & 255, 0xF0, 0)) + flux
    section = bytes((2, 0xB0, len(corps) + 4)) + corps
    return section + crc32_mpeg(section).to_bytes(4, "big")


class SonPcm:
    def __init__(self, pipeline):
        self._pmt = b"\0" + section_pmt()
        self._pmt += b"\xff" * (184 - len(self._pmt))
        self._source = pipeline.get_by_name("lpcm")
        pipeline.get_by_name("pcm").connect("new-sample", self._bloc)
        pipeline.get_by_name("mux").get_static_pad("src").add_probe(
            Gst.PadProbeType.BUFFER | Gst.PadProbeType.BUFFER_LIST, self._corriger)

    def _bloc(self, puits):
        entree = puits.emit("pull-sample").get_buffer()
        donnees = entree.extract_dup(0, entree.get_size())
        if len(donnees) == BLOC:
            sortie = Gst.Buffer.new_wrapped(ENTETE + donnees)
            sortie.pts = sortie.dts = entree.pts
            sortie.duration = entree.duration
            self._source.emit("push-buffer", sortie)
        return Gst.FlowReturn.OK

    def _reecrire(self, tampon):
        """Rend un tampon corrigé, ou None s'il n'y a rien à corriger."""
        octets = bytearray(tampon.extract_dup(0, tampon.get_size()))
        change = False
        for d in range(0, len(octets), 188):
            if not octets[d + 1] & 64:
                continue
            pid = (octets[d + 1] & 31) << 8 | octets[d + 2]
            if pid == PID_PMT and octets[d + 4:d + 188] != self._pmt:
                octets[d + 3] = 0x10 | octets[d + 3] & 15  # sans adaptation
                octets[d + 4:d + 188] = self._pmt
                change = True
            elif pid == PID_SON:
                p = d + 4 + (1 + octets[d + 4] if octets[d + 3] & 0x20 else 0)
                if octets[p + 3:p + 4] == b"\xfd":  # identifiant étendu -> privé 1
                    octets[p + 3] = 0xBD
                    octets[p + 7] &= 0xFE
                    fin = p + 9 + octets[p + 8]
                    octets[p + 14:fin] = b"\xff" * (fin - p - 14)
                    change = True
        if not change:
            return None
        neuf = Gst.Buffer.new_wrapped(bytes(octets))
        neuf.pts, neuf.dts, neuf.duration = tampon.pts, tampon.dts, tampon.duration
        return neuf

    def _corriger(self, pad, info):
        if info.type & Gst.PadProbeType.BUFFER_LIST:
            liste = info.get_buffer_list()
            tampons = [liste.get(i) for i in range(liste.length())]
        else:
            tampons = [info.get_buffer()]
        neufs = [self._reecrire(t) for t in tampons]
        if not any(neufs):
            return Gst.PadProbeReturn.OK
        for ancien, neuf in zip(tampons, neufs):  # directement au voisin : la sonde n'est pas rappelée
            if pad.get_peer().chain(neuf or ancien) != Gst.FlowReturn.OK:
                break
        return Gst.PadProbeReturn.DROP
