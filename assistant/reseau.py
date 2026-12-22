# SPDX-License-Identifier: GPL-3.0-or-later
"""Partie privilégiée : adresse, DHCP et pare-feu du seul lien PC-TV.

Rien n'est persistant. Aucune commande ne passe par un shell, et toute
valeur reçue est validée avant usage.
"""
import ipaddress
import json
import os
import re
import subprocess
import time

INTERFACE = re.compile(r"p2p-[a-z0-9]{1,8}-[0-9]{1,4}\Z")
MAC = re.compile(r"[0-9a-f]{2}(:[0-9a-f]{2}){5}\Z")
RESEAUX = ("192.168.49.0/24", "192.168.249.0/24", "172.31.249.0/24")
CHAINE = "ECRANTV"
PORT_RTSP = 7236
ENV = {"PATH": "/usr/sbin:/usr/bin:/sbin:/bin", "LC_ALL": "C"}


class Refus(Exception):
    pass


def lancer(*cmd, verifier=True):
    r = subprocess.run(cmd, capture_output=True, text=True, timeout=10, env=ENV)
    if verifier and r.returncode:
        raise Refus(f"{os.path.basename(cmd[0])} : {r.stderr.strip()[:200]}")
    return r


def type_interface(interface):
    r = lancer("iw", "dev", interface, "info", verifier=False)
    m = re.search(r"^\s*type (\S+)", r.stdout, re.M)
    return m.group(1) if m else None


def choisir_reseau():
    occupes = []
    for route in json.loads(lancer("ip", "-j", "-4", "route", "show", "table", "all").stdout or "[]"):
        try:
            occupes.append(ipaddress.ip_network(route["dst"], strict=False))
        except (KeyError, ValueError):
            pass  # « default »
    for texte in RESEAUX:
        reseau = ipaddress.ip_network(texte)
        if not any(reseau.overlaps(o) for o in occupes if o.prefixlen):
            return reseau
    raise Refus("aucun réseau libre pour la TV")


class Lien:
    options_dhcp = ()  # utilisé seulement par les tests isolés

    def __init__(self, interface, mac, verifier_type=True):
        if not INTERFACE.match(interface) or not os.path.isdir(f"/sys/class/net/{interface}"):
            raise Refus("interface refusée")
        if not MAC.match(mac):
            raise Refus("adresse de TV refusée")
        if verifier_type and type_interface(interface) != "P2P-GO":
            raise Refus("ce n'est pas un lien direct dont ce PC est le point d'accès")
        self.interface, self.mac = interface, mac
        reseau = choisir_reseau()
        self.ip_pc, self.ip_tv = str(reseau[1]), str(reseau[2])
        self.dhcp = None

    @classmethod
    def client(cls, interface, ip_tv, verifier_type=True):
        """La TV est point d'accès : pare-feu seul, l'adresse vient d'elle."""
        if not INTERFACE.match(interface) or not os.path.isdir(f"/sys/class/net/{interface}"):
            raise Refus("interface refusée")
        if verifier_type and type_interface(interface) != "P2P-client":
            raise Refus("ce n'est pas un lien direct vers une TV")
        donnees = json.loads(lancer("ip", "-j", "-4", "addr", "show", "dev", interface).stdout)
        locales = [a for d in donnees for a in d.get("addr_info", [])]
        try:
            tv = ipaddress.IPv4Address(ip_tv)
            reseau = ipaddress.ip_interface(f"{locales[0]['local']}/{locales[0]['prefixlen']}")
        except (ValueError, IndexError, KeyError) as err:
            raise Refus("adresses du lien invalides") from err
        if tv not in reseau.network or tv == reseau.ip or not tv.is_private or reseau.network.prefixlen < 16:
            raise Refus("adresse de TV hors du lien direct")
        lien = cls.__new__(cls)
        lien.interface, lien.dhcp, lien.role_client = interface, None, True
        lien.ip_pc, lien.ip_tv = str(reseau.ip), str(tv)
        return lien

    role_client = False

    def ouvrir(self):
        if self.role_client:
            try:
                self._parefeu()
            except Exception:
                retirer_parefeu()
                raise
            return self.ip_pc, self.ip_tv
        try:
            self._parefeu()
            lancer("ip", "addr", "replace", f"{self.ip_pc}/24", "dev", self.interface)
            lancer("ip", "link", "set", self.interface, "up")
            self._dhcp()
        except Exception:
            self.fermer()
            raise
        return self.ip_pc, self.ip_tv

    def _parefeu(self):
        """Seule la TV, et seulement DHCP + RTSP + réponses ; aucun transit."""
        i = self.interface
        retirer_parefeu()
        ports = ("67", "68") if self.role_client else ("68", "67")
        source = ("-s", self.ip_tv) if self.role_client else ()
        regles = [
            (*source, "-p", "udp", "--sport", ports[0], "--dport", ports[1], "-j", "ACCEPT"),
            ("-s", self.ip_tv, "-m", "conntrack", "--ctstate", "ESTABLISHED,RELATED", "-j", "ACCEPT"),
            ("-s", self.ip_tv, "-p", "tcp", "--dport", str(PORT_RTSP), "-j", "ACCEPT"),
            ("-j", "DROP"),
        ]
        for outil in ("iptables", "ip6tables"):
            lancer(outil, "-w", "5", "-N", CHAINE)
            # IPv6 n'est pas utilisé sur ce lien : tout y est refusé.
            for regle in (regles if outil == "iptables" else regles[-1:]):
                lancer(outil, "-w", "5", "-A", CHAINE, *regle)
            lancer(outil, "-w", "5", "-I", "INPUT", "1", "-i", i, "-j", CHAINE)
            lancer(outil, "-w", "5", "-I", "FORWARD", "1", "-i", i, "-m", "comment",
                   "--comment", CHAINE, "-j", "DROP")

    def _dhcp(self):
        # Une seule adresse, pour la seule TV ; ni passerelle, ni DNS.
        self.dhcp = subprocess.Popen(
            ["dnsmasq", "--keep-in-foreground", "--conf-file=/dev/null", "--port=0",
             "--bind-interfaces", f"--interface={self.interface}", "--except-interface=lo",
             f"--dhcp-range={self.ip_tv},{self.ip_tv},255.255.255.0,1h",
             f"--dhcp-host={self.mac},{self.ip_tv}", "--dhcp-ignore=tag:!known",
             "--dhcp-option=3", "--dhcp-option=6", "--dhcp-authoritative", "--no-ping",
             "--leasefile-ro", "--log-facility=-", "--pid-file=", *self.options_dhcp],
            stdin=subprocess.DEVNULL, env=ENV)
        time.sleep(0.3)
        if self.dhcp.poll() is not None:
            raise Refus("le serveur DHCP n'a pas démarré")

    def fermer(self):
        dhcp, self.dhcp = self.dhcp, None
        try:
            if dhcp and dhcp.poll() is None:
                dhcp.terminate()
                try:
                    dhcp.wait(3)
                except subprocess.TimeoutExpired:
                    dhcp.kill()
                    dhcp.wait()
        finally:  # quoi qu'il arrive, l'adresse et les règles disparaissent
            if not self.role_client:  # sinon NetworkManager s'en charge
                lancer("ip", "addr", "flush", "dev", self.interface, verifier=False)
            retirer_parefeu()


def retirer_parefeu():
    """Retire nos règles, et elles seules, même après un arrêt brutal."""
    for outil in ("iptables", "ip6tables"):
        for parent in ("INPUT", "FORWARD"):
            for ligne in lancer(outil, "-w", "5", "-S", parent, verifier=False).stdout.splitlines():
                mots = ligne.split()
                if CHAINE in mots and mots[:2] == ["-A", parent]:
                    lancer(outil, "-w", "5", "-D", *mots[1:], verifier=False)
        lancer(outil, "-w", "5", "-F", CHAINE, verifier=False)
        lancer(outil, "-w", "5", "-X", CHAINE, verifier=False)


def supprimer_orphelines(suivies):
    """Supprime les interfaces p2p-* éteintes que wpa_supplicant a oubliées."""
    faites = []
    for nom in sorted(os.listdir("/sys/class/net")):
        if not INTERFACE.match(nom) or nom in suivies:
            continue
        with open(f"/sys/class/net/{nom}/flags", encoding="ascii") as f:
            allumee = int(f.read(), 16) & 1
        if not allumee and type_interface(nom) in ("P2P-GO", "P2P-client"):
            lancer("iw", "dev", nom, "del")
            faites.append(nom)
    return faites
