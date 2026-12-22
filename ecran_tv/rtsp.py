# SPDX-License-Identifier: GPL-3.0-or-later
"""Négociation Miracast côté PC (messages M1 à M16), sans réseau ni thread.

Séquence et particularités reprises de FluxCast (GPL-3.0-or-later,
IlyaP358 et contributeurs). Tout ce qui arrive de la TV est borné.
"""
import re
import secrets
from dataclasses import dataclass, replace

MAX_ENTETES = 16384
MAX_CORPS = 32768


class ErreurRtsp(Exception):
    pass


@dataclass(frozen=True)
class Mode:
    largeur: int
    hauteur: int
    ips: int
    bit: int       # position dans la table
    table: int = 0  # 0 : CEA (téléviseurs), 1 : VESA (moniteurs, projecteurs)
    profil: int = 1  # 1 : baseline, 2 : high (le flux baseline y est lisible)

    @property
    def niveau(self):
        """Niveau H.264 nécessaire, codage WFD."""
        blocs = -(-self.largeur // 16) * -(-self.hauteur // 16)
        for code, debit, image in ((1, 108000, 3600), (2, 216000, 5120),
                                   (4, 245760, 8192), (16, 522240, 8704)):
            if blocs <= image and blocs * self.ips <= debit:
                return code
        return 255

    @property
    def rang(self):
        return (min(self.largeur * self.hauteur, 1920 * 1080), self.ips, -self.table, self.largeur)


# Les modes entrelacés sont écartés ; 640x480 est imposé à tous les récepteurs.
_CEA = {0: (640, 480, 60), 1: (720, 480, 60), 3: (720, 576, 50), 5: (1280, 720, 30),
        6: (1280, 720, 60), 7: (1920, 1080, 30), 8: (1920, 1080, 60), 10: (1280, 720, 25),
        11: (1280, 720, 50), 12: (1920, 1080, 25), 13: (1920, 1080, 50),
        15: (1280, 720, 24), 16: (1920, 1080, 24)}
_VESA = [(800, 600), (1024, 768), (1152, 864), (1280, 768), (1280, 800), (1360, 768),
         (1366, 768), (1280, 1024), (1400, 1050), (1440, 900), (1600, 900), (1600, 1200),
         (1680, 1024), (1680, 1050), (1920, 1200)]
MODES = [Mode(*m, b) for b, m in _CEA.items()] + [
    Mode(*t, ips, 2 * i + j, 1) for i, t in enumerate(_VESA) for j, ips in enumerate((30, 60))]
MODES = [m for m in MODES if m.niveau < 255]


def modes_acceptes(formats: str, ips_max=60) -> list:
    """Modes annoncés dans wfd_video_formats, du meilleur au plus modeste."""
    surs, douteux = {}, {}
    for i, bloc in enumerate(formats.split(",")[:8]):
        champs = bloc.split()
        champs = champs[2:] if i == 0 else champs
        try:
            profil, niveau, cea = (int(c, 16) for c in champs[:3])
            vesa = int(champs[3], 16) if len(champs) > 3 else 0
        except ValueError:
            continue
        for m in MODES:
            if (vesa if m.table else cea) >> m.bit & 1 and m.ips <= ips_max:
                # Certains récepteurs annoncent un niveau trop bas pour leurs
                # propres modes : gardés, mais après les autres.
                ou = surs if m.niveau <= niveau else douteux
                if (m.table, m.bit) not in ou or profil & 1:
                    ou[m.table, m.bit] = replace(m, profil=1 if profil & 1 or not profil else 2)
    tri = lambda d: sorted(d.values(), key=lambda m: m.rang, reverse=True)
    surs, douteux = tri(surs), tri({c: m for c, m in douteux.items() if c not in surs})
    # Un niveau qui ne laisserait qu'une petite image est sûrement mal annoncé.
    if douteux and (not surs or surs[0].hauteur < 720):
        return douteux + surs
    return surs + douteux


def choisir_mode(formats: str, ips_max=60) -> Mode:
    modes = modes_acceptes(formats, ips_max)
    if not modes:
        raise ErreurRtsp("l'écran n'annonce aucun format vidéo connu")
    return modes[0]


def choisir_son(codecs: str):
    """« aac », « lpcm » (obligatoire pour tout récepteur sonore) ou None."""
    def bits(nom):
        m = re.search(rf"\b{nom}\s+([0-9a-fA-F]{{1,8}})\b", codecs, re.I)
        return int(m[1], 16) if m else 0
    if bits("AAC") & 1:
        return "aac"
    return "lpcm" if bits("LPCM") & 2 else None


class Negociation:
    """envoyer(octets), sur_lecture(mode, port, son), sur_image_cle(), sur_arret()"""

    def __init__(self, ip_pc, envoyer, sur_lecture, sur_image_cle, sur_arret,
                 port_source=19002, ips_max=60):
        self._ip, self._envoyer_octets = ip_pc, envoyer
        self._sur_lecture, self._sur_cle, self._sur_arret = sur_lecture, sur_image_cle, sur_arret
        self._port_source, self._ips_max = port_source, ips_max
        self._tampon = b""
        self._cseq = 0
        self._attente = {}
        self._session = str(secrets.randbelow(9 * 10**8) + 10**8)
        self._m3_envoye = False
        self.mode = self.port_tv = None
        self.son = None  # None, "aac" ou "lpcm"
        self._replis = []
        self.en_lecture = False
        self.veilles_sans_reponse = 0
        self._veille_connue = False

    # --- envoi
    def _demander(self, nom, methode, uri, corps="", entetes=()):
        self._cseq += 1
        self._attente[str(self._cseq)] = nom
        lignes = [f"{methode} {uri} RTSP/1.0", f"CSeq: {self._cseq}", *entetes]
        self._emettre(lignes, corps)

    def _repondre(self, cseq, corps="", entetes=(), statut="200 OK"):
        self._emettre([f"RTSP/1.0 {statut}", f"CSeq: {cseq}", *entetes], corps, True)

    def _emettre(self, lignes, corps, toujours=False):
        octets = corps.encode()
        if corps:
            lignes = [*lignes, "Content-Type: text/parameters"]
        if corps or toujours:
            lignes = [*lignes, f"Content-Length: {len(octets)}"]
        self._envoyer_octets("\r\n".join([*lignes, "", ""]).encode() + octets)

    def commencer(self):
        self._demander("M1", "OPTIONS", "*", entetes=["Require: org.wfa.wfd1.0"])

    def veille(self):
        """Message de maintien ; compte ceux que la TV laisse sans réponse."""
        for cseq in [c for c, n in self._attente.items() if n == "M16"]:
            del self._attente[cseq]
        # Un écran qui n'a jamais répondu à ce message l'ignore sans doute : la
        # rupture du lien est alors détectée par TCP (voir serveur.py).
        self.veilles_sans_reponse += self._veille_connue
        self._demander("M16", "GET_PARAMETER", f"rtsp://{self._ip}:7236/wfd1.0",
                       entetes=[f"Session: {self._session}"])

    def demander_arret(self):
        self._demander("M8", "SET_PARAMETER", "rtsp://localhost/wfd1.0",
                       "wfd_trigger_method: TEARDOWN\r\n")

    # --- réception
    def recevoir(self, octets):
        self._tampon += octets
        while True:
            self._tampon = self._tampon.lstrip(b"\r\n")  # lignes vides tolérées
            fin = self._tampon.find(b"\r\n\r\n")
            if fin < 0:
                if len(self._tampon) > MAX_ENTETES:
                    raise ErreurRtsp("en-têtes trop longs")
                return
            if fin > MAX_ENTETES:
                raise ErreurRtsp("en-têtes trop longs")
            lignes = self._tampon[:fin].decode("ascii", "replace").split("\r\n")
            entetes = {}
            for ligne in lignes[1:]:
                cle, sep, valeur = ligne.partition(":")
                cle, valeur = cle.strip().lower(), valeur.strip()
                # Samsung répète Content-Length : seul un doublon identique passe.
                # Les champs qui délimitent les messages ne souffrent aucun doute ;
                # les autres, propres à chaque marque, sont tolérés.
                if not sep:
                    continue
                if cle in ("content-length", "cseq") and entetes.get(cle, valeur) != valeur:
                    raise ErreurRtsp("en-tête invalide")
                entetes.setdefault(cle, valeur)
            taille = entetes.get("content-length", "0")
            if not re.fullmatch(r"[0-9]{1,5}", taille) or int(taille) > MAX_CORPS:
                raise ErreurRtsp("taille de corps invalide")
            total = fin + 4 + int(taille)
            if len(self._tampon) < total:
                return
            corps = self._tampon[fin + 4:total].decode("ascii", "replace")
            self._tampon = self._tampon[total:]
            if lignes[0].startswith("RTSP/1.0 "):
                self._reponse(lignes[0], entetes, corps)
            else:
                self._requete(lignes[0], entetes, corps)

    def _reponse(self, debut, entetes, corps):
        nom = self._attente.pop(entetes.get("cseq", ""), None)
        if nom is None:
            return  # réponse à rien : ignorée
        if nom == "M16":
            self._veille_connue = True
            self.veilles_sans_reponse = 0  # même un refus prouve qu'elle est là
            return
        if debut.split()[1:2] != ["200"]:
            if nom == "M4" and self._replis:  # format refusé : un plus modeste
                self.mode = self._replis.pop(0)
                self._proposer()
                return
            raise ErreurRtsp(f"la TV a refusé l'étape {nom}")
        if nom == "M3":
            self._capacites(corps)
        elif nom == "M4":
            self._demander("M5", "SET_PARAMETER", "rtsp://localhost/wfd1.0",
                           "wfd_trigger_method: SETUP\r\n")

    def _capacites(self, corps):
        valeurs = {}
        for ligne in corps.splitlines():
            cle, sep, valeur = ligne.partition(":")
            if sep:
                valeurs[cle.strip().lower()] = valeur.strip()
        formats = valeurs.get("wfd_video_formats", "")
        self.mode = choisir_mode(formats, self._ips_max)
        autres = [m for m in modes_acceptes(formats, self._ips_max) if m.rang < self.mode.rang]
        self._replis = [m for m in (
            next((a for a in autres if a.ips <= 30), None),
            next((a for a in autres if a.hauteur <= 720), None),
            next((a for a in autres if a.hauteur <= 480), None)) if m]
        ports = re.match(r"RTP/AVP/UDP;\s*unicast\s+([0-9]{1,5})\b",
                         valeurs.get("wfd_client_rtp_ports", ""), re.I)
        # Absent ici, il doit être donné au SETUP.
        self.port_tv = int(ports[1]) if ports else 0
        if self.port_tv and not 1024 <= self.port_tv <= 65534:
            raise ErreurRtsp("port vidéo de l'écran invalide")
        self.son = choisir_son(valeurs.get("wfd_audio_codecs", ""))
        self._proposer()

    def _proposer(self):
        self._demander("M4", "SET_PARAMETER", "rtsp://localhost/wfd1.0", (
            "wfd_content_protection: none\r\n" + self._formats() +
            f"wfd_presentation_URL: rtsp://{self._ip}:7236/wfd1.0/streamid=0 none\r\n"
            f"wfd_client_rtp_ports: RTP/AVP/UDP;unicast {self.port_tv or 19000} 0 mode=play\r\n"))

    def _formats(self):
        m = self.mode
        bits = [0, 0]
        bits[m.table] = 1 << m.bit
        son = {"aac": "AAC 00000001 00", "lpcm": "LPCM 00000002 00"}.get(self.son, "none")
        return (f"wfd_video_formats: {m.bit << 3 | m.table:02x} 00 {m.profil:02x} {m.niveau:02x} "
                f"{bits[0]:08x} {bits[1]:08x} 00000000 00 0000 0000 00 none none\r\n"
                f"wfd_audio_codecs: {son}\r\n")

    def _requete(self, debut, entetes, corps):
        methode = debut.split(" ", 1)[0]
        cseq = entetes.get("cseq", "")
        if not re.fullmatch(r"[0-9]{1,10}", cseq):
            raise ErreurRtsp("CSeq invalide")
        session = [f"Session: {self._session};timeout=30"]
        if methode == "OPTIONS":
            self._repondre(cseq, entetes=["Public: org.wfa.wfd1.0, SETUP, TEARDOWN, PLAY, "
                                          "PAUSE, GET_PARAMETER, SET_PARAMETER"])
            if not self._m3_envoye:
                self._m3_envoye = True
                self._demander("M3", "GET_PARAMETER", "rtsp://localhost/wfd1.0",
                               "wfd_content_protection\r\nwfd_video_formats\r\n"
                               "wfd_audio_codecs\r\nwfd_client_rtp_ports\r\n")
        elif methode == "SETUP":
            if not self.mode:
                raise ErreurRtsp("SETUP avant l'accord sur les formats")
            # Le port demandé ici fait foi ; une paire appelle une paire.
            demande = re.search(r"client_port=([0-9]{1,5})(-[0-9]{1,5})?(?:;|$)",
                                entetes.get("transport", ""))
            paire = False
            if demande:
                if not 1024 <= int(demande[1]) <= 65534:
                    raise ErreurRtsp("port vidéo de la TV invalide")
                self.port_tv, paire = int(demande[1]), bool(demande[2])
            if not self.port_tv:
                raise ErreurRtsp("l'écran n'a pas donné de port vidéo")
            tv, pc = self.port_tv, self._port_source
            ports = (f"client_port={tv}-{tv + 1};server_port={pc}-{pc + 1}" if paire else
                     f"client_port={tv};server_port={pc}")
            self._repondre(cseq, entetes=[f"Transport: RTP/AVP/UDP;unicast;{ports}", *session])
        elif methode == "PLAY":
            if not self.mode or not self.port_tv:
                raise ErreurRtsp("PLAY avant l'accord sur les formats")
            self._repondre(cseq, entetes=[*session, "Range: npt=now-"])
            if not self.en_lecture:
                self.en_lecture = True
                self._sur_lecture(self.mode, self.port_tv, self.son)
        elif methode == "SET_PARAMETER":
            self._repondre(cseq, entetes=session)
            if "wfd_idr_request" in corps:
                self._sur_cle()
        elif methode == "GET_PARAMETER":
            self._repondre(cseq, self._formats() if self.mode and "wfd_video" in corps else "",
                           session)
        elif methode in ("TEARDOWN", "PAUSE"):
            self._repondre(cseq, entetes=session)
            if methode == "TEARDOWN":
                self.en_lecture = False
                self._sur_arret()
        else:
            self._repondre(cseq, statut="405 Method Not Allowed")
