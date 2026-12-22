# SPDX-License-Identifier: GPL-3.0-or-later
"""Lien Wi-Fi direct avec la TV, quel que soit le Wi-Fi du PC.

Le PC est point d'accès : la TV, elle, impose son canal 5 GHz, qu'un PC relié
en 2,4 GHz n'a pas le droit d'utiliser. La TV se dit d'abord « pas prête » :
on redemande au lieu d'attendre son rappel, qui ne vient pas toujours.
"""
import fcntl
import os
import re
import socket
import subprocess
import threading
import time

from gi.repository import Gio, GLib

from .nm import CONFIG, Activation
from .wpa import MAC, WFD_SOURCE, ErreurWpa, Wpa

ASSISTANT = "io.github.ecran_tv.Assistant"
GROUPE = re.compile(r"p2p-[a-z0-9]{1,8}-[0-9]{1,4}\Z")


CLIENT = "canal de la box"
# Juste après une diffusion, la TV répond encore alors qu'elle se ferme ;
# l'appeler à ce moment la rend introuvable près d'une minute.
REPOS = 11.0
# Un lien cassé pendant sa mise en place peut bloquer la TV plusieurs minutes, et
# insister prolonge le blocage. Seul un redémarrage de la TV l'a levé aux essais.
BLOQUEE = ("La TV ne répond plus correctement. Débranchez-la 30 secondes, "
           "rallumez-la, puis réessayez.")


def tv_bloquee(silences, ecoule):
    return silences >= 2 and ecoule > 60


def _fichier_repos():
    return os.path.join(GLib.get_user_runtime_dir(), "ecran-tv.fin")


def noter_fin(mac):
    try:
        with open(_fichier_repos(), "w", encoding="ascii") as f:
            f.write(f"{time.clock_gettime(time.CLOCK_BOOTTIME)} {mac}")
    except OSError:
        pass


def repos_restant(mac):
    try:
        with open(_fichier_repos(), encoding="ascii") as f:
            quand, qui = f.read(60).split()
        ecoule = time.clock_gettime(time.CLOCK_BOOTTIME) - float(quand)
    except (OSError, ValueError):
        return 0.0
    return REPOS - ecoule if qui == mac and 0 <= ecoule < REPOS else 0.0


class EchecLien(Exception):
    pass


def _iw(*args):
    return subprocess.run(["/usr/sbin/iw", *args], capture_output=True, text=True, timeout=5).stdout


def frequence_wifi():
    m = re.search(r"freq: (\d+)", "".join(
        _iw("dev", i, "link") for i in os.listdir("/sys/class/net")
        if os.path.isdir(f"/sys/class/net/{i}/phy80211") and not i.startswith("p2p-")))
    return int(m[1]) if m else None


def tele_point_d_acces(actuelle):
    """Vrai si mieux vaut que la TV soit point d'accès, sur son canal 5 GHz.

    Box sur ce canal : la radio ne saute pas. Aucun réseau : rien ne la gêne.
    Box en 6 GHz : elle saute de toute façon, autant éviter le 2,4 GHz."""
    return actuelle is None or 5180 <= actuelle <= 5240 or actuelle > 5950


def frequences_possibles(actuelle):
    """Canaux à essayer, le même que la box d'abord : la radio ne saute pas."""
    secours = [2437, 2412, 2462]
    if tele_point_d_acces(actuelle):
        # Idéal : la TV point d'accès sur ce même canal (CLIENT). Sinon,
        # imposer ce canal est refusé (émission permise seulement grâce à la
        # box) ; laissé libre, wpa_supplicant le choisit de lui-même.
        return [CLIENT, None if actuelle and actuelle < 5950 else secours[1], secours[0]]
    if actuelle and (actuelle < 2473 or 5745 <= actuelle <= 5825):
        return [actuelle] + [f for f in secours if f != actuelle][:2] + [CLIENT]
    # 5 GHz partagé avec les radars. CLIENT en dernier :
    # certains écrans tiennent à être point d'accès.
    return [*secours, CLIENT]


def appel_assistant(methode, args=None):
    bus = Gio.bus_get_sync(Gio.BusType.SYSTEM)
    try:
        return bus.call_sync(ASSISTANT, "/io/github/ecran_tv/Assistant", ASSISTANT, methode, args,
                             None, Gio.DBusCallFlags.NONE, 20000, None).unpack()
    except GLib.Error as err:
        raise EchecLien(Gio.DBusError.get_remote_error(err) and
                        err.message.split(": ", 1)[-1] or err.message) from err


class Lien:
    """demander_code() : appelé hors du fil principal, rend les 4 ou 8 chiffres
    affichés par l'écran, ou None si la personne renonce."""

    def __init__(self, mac, journal=print, demander_code=None):
        self.mac = mac.lower()
        if not MAC.match(self.mac):
            raise EchecLien("adresse de TV invalide")
        debut = time.monotonic()
        self.journal = lambda t: journal(f"  [{time.monotonic() - debut:.1f}s] {t}")
        self.interface = self.ip_pc = self.ip_tv = None
        self.wpa = self.nm = self.ecoute = None
        self._verrou = None
        self.client = False  # rôle obtenu : True si la TV est point d'accès
        self._annule = threading.Event()
        self._demander_code, self._methode, self._rejoindre = demander_code, "pbc", False

    def annuler(self):
        self._annule.set()

    def ouvrir(self):
        """Bloquant (à lancer dans un thread). Rend (ip_pc, ip_tv)."""
        self._verrouiller()
        try:
            appel_assistant("Nettoyer")
            self.wpa = Wpa(next(i for i in os.listdir("/run/wpa_supplicant")
                                if i.startswith("p2p-dev-")))
            self.wpa.commande("SET wifi_display 1")
            self.wpa.commande("WFD_SUBELEM_SET 0 " + WFD_SOURCE)
            repos = repos_restant(self.mac)
            if repos:
                self.journal(f"la TV termine la diffusion précédente ({repos:.0f} s)")
                if self._annule.wait(repos):
                    raise EchecLien("Connexion annulée.")
            if not self._trouver(encore=bool(repos)):
                raise EchecLien("TV introuvable. Est-elle en mode Recopie d'écran ?")
            # Même fiche, précédée de son numéro (0) : NetworkManager la veut complète.
            self.nm = Activation(self.mac, bytes.fromhex("00" + WFD_SOURCE))
            self.journal("TV trouvée")
            self._etudier()
            for freq in [CLIENT] if self._rejoindre else frequences_possibles(frequence_wifi()):
                self.journal(f"essai sur {freq or 'canal libre'}")
                self._role_client(freq is CLIENT)
                if not self.nm.demarrer(freq is CLIENT) and not (
                        self._trouver(encore=True) and self.nm.demarrer(freq is CLIENT)):
                    raise EchecLien("NetworkManager n'a pas accepté la connexion.")
                mac_tv = self._negocier(freq)
                if mac_tv and self.nm.attendre_active(sans_ip=freq is CLIENT and not self.client) \
                        and self._adresser(mac_tv, self.client):
                    self._role_client(False)
                    m = re.search(r"channel .*", _iw("dev", self.interface, "info"))
                    self.journal(f"lien établi : {self.interface}, {m[0] if m else '?'}")
                    return self.ip_pc, self.ip_tv
                self._defaire()
            raise EchecLien("La TV n'a pas accepté la connexion.")
        except (ErreurWpa, OSError, StopIteration, GLib.Error) as err:
            self.fermer()
            raise EchecLien(f"Wi-Fi Direct indisponible ({err})") from err
        except EchecLien:
            self.fermer()
            raise

    def _verrouiller(self):
        """Une seule diffusion à la fois : deux se couperaient l'une l'autre."""
        self._verrou = open(os.path.join(GLib.get_user_runtime_dir(), "ecran-tv.verrou"), "w")
        try:
            fcntl.flock(self._verrou, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as err:
            self._deverrouiller()
            raise EchecLien("Une autre diffusion est déjà en cours.") from err

    def _deverrouiller(self):
        if self._verrou:
            self._verrou.close()
            self._verrou = None

    def _etudier(self):
        """Adapte la connexion à ce que l'écran annonce."""
        fiche = self.wpa.commande("P2P_PEER " + self.mac, False)
        lire = lambda nom: int((re.search(rf"^{nom}=0x([0-9a-f]{{1,4}})$", fiche, re.M) or "00")[1], 16)
        # Déjà point d'accès (certains adaptateurs) : on le rejoint.
        self._rejoindre = bool(lire("group_capab") & 1)
        methodes = lire("config_methods")
        if methodes & 0x08 and not methodes & 0x80:  # écran affichant un code, sans bouton
            self._demander_pin()

    def _demander_pin(self):
        self.wpa.commande(f"P2P_PROV_DISC {self.mac} display" + (" join" if self._rejoindre else ""), False)
        self.journal("l'écran demande un code")
        code = self._demander_code() if self._demander_code else None
        if not code or not re.fullmatch(r"[0-9]{4}|[0-9]{8}", code):
            raise EchecLien("Connexion annulée : cet écran demande un code.")
        self._methode = f"{code} keypad"

    def _ecouter(self):
        """Écoute au plus tôt, mais sur la seule interface du lien direct.

        La TV appelle dès qu'elle est reliée et tarde à rappeler. Rien n'est
        accepté avant que serveur.py ne vérifie son adresse.
        """
        self._fermer_ecoute()
        prise = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        prise.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        prise.setsockopt(socket.SOL_SOCKET, socket.SO_BINDTODEVICE, self.interface.encode())
        prise.bind(("0.0.0.0", 7236))
        prise.listen(2)
        self.ecoute = prise

    def _fermer_ecoute(self):
        if self.ecoute:
            self.ecoute.close()
            self.ecoute = None

    def _role_client(self, actif):
        """N'offre que le 5 GHz, où seule la TV peut émettre d'abord.

        Avec une box en 5 GHz, un lien en 2,4 GHz dégrade l'image. Avec une
        box en 2,4 GHz, CLIENT est un dernier recours : rien n'est exclu."""
        self.wpa.commande(f"SET p2p_add_cli_chan {int(actif)}", False)
        self.wpa.commande("P2P_SET disallow_freq " + ("2400-2500" if actif and tele_point_d_acces(frequence_wifi()) else ""), False)

    def _adresser(self, mac_tv, client=False):
        """Ouvre DHCP et pare-feu ; à refaire si NetworkManager a vidé l'interface."""
        if client:
            self.ip_pc, self.ip_tv = appel_assistant("Proteger", GLib.Variant(
                "(ss)", (self.interface, self.nm.adresse_tv())))
            return True
        adresses = subprocess.run(["ip", "-4", "-br", "addr", "show", "dev", self.interface],
                                  capture_output=True, text=True, timeout=5).stdout
        if not self.ip_pc or self.ip_pc not in adresses:
            self.ip_pc, self.ip_tv = appel_assistant(
                "Preparer", GLib.Variant("(ss)", (self.interface, mac_tv)))
        return True

    def reproteger(self):
        """Repose le pare-feu si l'assistant a été arrêté. Faux si impossible."""
        if not (self.client and self.interface and self.ip_tv):
            return False  # PC point d'accès : le DHCP est perdu aussi, tout refaire
        try:
            appel_assistant("Proteger", GLib.Variant("(ss)", (self.interface, self.ip_tv)))
            return True
        except EchecLien as err:
            self.journal(f"protection : {err}")
            return False

    def _evenements(self, duree):
        for e in self.wpa.evenements(duree):
            if self._annule.is_set():
                raise EchecLien("Connexion annulée.")
            yield e
        if self._annule.is_set():
            raise EchecLien("Connexion annulée.")

    def _trouver(self, encore=False, duree=36):
        """« encore » : la chercher même si elle est connue."""
        connue = self.wpa.commande("P2P_PEER " + self.mac, False)
        if not encore and connue.startswith(self.mac):
            return True
        # Une recherche complète voit mal une TV qui n'écoute qu'en 5 GHz. La
        # viser sur son canal (à défaut le 36, le plus courant) répond en 0,2 s.
        m = re.search(r"listen_freq=(\d{4})\b", connue)
        cible = m[1] if m else "5180"
        fin, tour = time.monotonic() + duree, 0
        while time.monotonic() < fin:
            tour += 1
            complete = tour % 4 == 0
            self.wpa.commande("P2P_STOP_FIND", False)
            if self.wpa.commande("P2P_FIND 10" + ("" if complete else f" freq={cible}"),
                                 False).startswith("FAIL"):
                self.wpa.commande("P2P_FIND 10", False)
            for e in self._evenements(3.5 if complete else 1.0):
                if e.startswith("P2P-DEVICE-FOUND " + self.mac):
                    self.wpa.commande("P2P_STOP_FIND", False)
                    return True
        self.wpa.commande("P2P_STOP_FIND", False)
        return False

    def _negocier(self, freq, limite=25, pas=3.0):
        client = freq is CLIENT
        if client:
            freq, limite = None, 20
        # En mode CLIENT, la TV demande elle aussi à ne pas décider : un tirage
        # au sort désigne l'un ou l'autre. S'il tombe sur le PC, qui ne peut pas
        # l'être sur le 5 GHz de la box, l'échange échoue (statut 7) ; la TV
        # s'absente une dizaine de secondes et le tirage suivant la désigne.
        priorite = 0 if client else 15
        self.client = False
        # La TV refuse la première demande (« pas prête »), puis rappelle en
        # double ~0,4 s après. La réponse automatique de wpa_supplicant à ce
        # doublon fait échouer l'échange : on se retire donc avant le rappel,
        # et on redemande dès qu'il arrive, moment où la TV accepte.
        fin, relance, mac_tv = time.monotonic() + limite, 0.0, None
        retrait, premiere, rappel, muette = None, True, 0.0, False
        debut, silences = time.monotonic(), 0
        while time.monotonic() < fin:
            if mac_tv is None and self.nm.etat() < CONFIG and not self.nm.demarrer(client):
                return None
            if mac_tv is None and time.monotonic() >= relance:
                self.wpa.commande("P2P_CANCEL", False)
                if muette:
                    # Après une diffusion, la TV disparaît un moment : guetter
                    # son retour vaut mieux que l'appeler dans le vide.
                    t = time.monotonic()
                    if not self._trouver(encore=True, duree=60):
                        return None
                    self.journal(f"TV muette, revue après {time.monotonic() - t:.1f} s")
                    fin += time.monotonic() - t
                    silences += 1
                    if tv_bloquee(silences, time.monotonic() - debut):
                        raise EchecLien(BLOQUEE)
                    premiere = True
                muette = True
                r = self.wpa.commande(f"P2P_CONNECT {self.mac} {self._methode} " + ("join" if self._rejoindre else f"go_intent={priorite}") + (f" freq={freq}" if freq else ""), False)
                if r == "FAIL":  # TV sortie de la mémoire de wpa_supplicant
                    self.journal("TV perdue de vue, nouvelle recherche")
                    if not self._trouver():
                        return None
                    relance, premiere = 0.0, True
                    continue
                if r.startswith("FAIL"):
                    self.journal(f"canal refusé par le pilote : {r}")
                    return None
                relance = time.monotonic() + pas
                retrait = time.monotonic() + (0.2 if premiere else 1.5)
                premiere = not premiere
                if client:
                    # Ici, répondre au rappel réussit.
                    retrait = None
            if mac_tv is None and retrait and time.monotonic() >= retrait:
                self.wpa.commande("P2P_CANCEL", False)
                retrait = None
            for e in self._evenements(0.05):
                if e.startswith("P2P-GO-NEG-SUCCESS"):
                    m = re.search(r"peer_iface=(\S+)", e)
                    self.client = "role=client" in e
                    if self.client and not client or not m or not MAC.match(m[1]):
                        return None
                    mac_tv = m[1]
                    self.journal(f"TV d'accord ({'TV' if self.client else 'PC'} point d'accès)")
                    fin = time.monotonic() + 25
                elif client and e.startswith("P2P-GO-NEG-FAILURE status=7"):
                    self.journal("tirage défavorable, nouvelle demande au retour de la TV")
                    retrait, muette, relance = None, True, time.monotonic() + 1
                    fin = max(fin, relance + 15)
                elif self._methode == "pbc" and re.match(
                        r"P2P-GO-NEG-FAILURE status=10\b|P2P-PROV-DISC-SHOW-PIN|P2P-PROV-DISC-ENTER-PIN", e):
                    # Bouton refusé (récepteur Windows réglé sur « code », par ex.)
                    t = time.monotonic()
                    self._demander_pin()
                    fin += time.monotonic() - t
                    relance, muette = 0.0, False
                elif e.startswith("P2P-GO-NEG-REQUEST " + self.mac):
                    m = re.search(r"dev_passwd_id=(\d+)", e)
                    if m and m[1] in ("1", "5") and self._methode == "pbc":
                        self.wpa.commande("P2P_CANCEL", False)
                        t = time.monotonic()
                        self._demander_pin()
                        fin += time.monotonic() - t
                    if time.monotonic() - rappel > 0.5:  # ignorer le doublon
                        rappel, relance, premiere, muette = time.monotonic(), 0.0, False, False
                elif e.startswith("P2P-GROUP-STARTED"):
                    nom = e.split()[1]
                    if not GROUPE.match(nom):
                        return None
                    self.interface = nom
                    if self._rejoindre:  # aucune négociation : le groupe existait
                        self.client, mac_tv = True, self.mac
                    self.journal("groupe démarré")
                    try:
                        self._ecouter()
                    except OSError as err:  # groupe déjà retombé
                        self.journal(f"groupe perdu ({err.strerror})")
                        return None
                    if mac_tv and not self.client:
                        # Avant même que la TV soit associée : elle demande son
                        # adresse aussitôt, et tarde à insister sans réponse.
                        self._adresser(mac_tv)
                elif e.startswith(("P2P-GROUP-FORMATION-FAILURE", "P2P-GROUP-REMOVED")) and mac_tv:
                    self.journal(e.strip()[:80])
                    return None
            if mac_tv:
                if self.client and self.interface:
                    return mac_tv  # le groupe démarre une fois la TV rejointe
                if self.interface and re.search(
                        rf"Station {mac_tv}.*?authorized:\s*yes",
                        _iw("dev", self.interface, "station", "dump"), re.S):
                    return mac_tv
        return None

    def _defaire(self):
        self._fermer_ecoute()
        if self.nm:
            self.nm.arreter()
        if self.ip_pc:
            self.ip_pc = None
            try:
                appel_assistant("Liberer")
            except EchecLien as err:
                self.journal(f"libération : {err}")
        if self.interface:
            noter_fin(self.mac)
            self.wpa.commande("P2P_GROUP_REMOVE " + self.interface, False)
            self.interface = None
        self.wpa.commande("P2P_CANCEL", False)
        time.sleep(0.5)
        try:
            appel_assistant("Nettoyer")
        except EchecLien as err:
            self.journal(f"nettoyage : {err}")

    def fermer(self):
        if self.wpa:
            try:
                self.wpa.commande("P2P_STOP_FIND", False)
                self._defaire()
                self._role_client(False)
                self.wpa.commande("WFD_SUBELEM_SET 0 ", False)
            except (ErreurWpa, OSError):
                pass
            self.wpa.fermer()
            self.wpa = None
        self._deverrouiller()
