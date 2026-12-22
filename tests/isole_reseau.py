# SPDX-License-Identifier: GPL-3.0-or-later
"""À lancer par tests/isole.sh, dans un réseau jetable (pas le vrai)."""
import os, subprocess, sys, time
os.environ["PATH"] = "/usr/sbin:/sbin:" + os.environ["PATH"]
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from assistant.reseau import *
sh = lambda c, v=True: subprocess.run(c, shell=True, check=v, capture_output=True, text=True).stdout
Lien.options_dhcp = ("--no-daemon",)
TV = "02:00:00:00:00:01"
assert not os.path.exists("/sys/class/net/wlo1"), "pas dans le réseau isolé !"
sh("ip link set lo up")
sh(f"ip link add p2p-wlo1-0 type veth peer name tv0; ip link set tv0 address {TV}; ip link set p2p-wlo1-0 up")
for mauvais in (("wlo1", TV), ("p2p-wlo1-0;id", TV), ("p2p-wlo1-0", "x"), ("p2p-wlo1-9", TV), ("p2p-wlo1-0\n", TV)):
    try: Lien(*mauvais, verifier_type=False); sys.exit(f"ACCEPTÉ : {mauvais}")
    except Refus: pass
try: Lien("p2p-wlo1-0", TV); sys.exit("type non vérifié")
except Refus: print("ok entrées hostiles refusées")
sh("iptables -A INPUT -s 10.42.0.0/24 -j ACCEPT")
avant = sh("iptables -S; ip6tables -S")
l = Lien("p2p-wlo1-0", TV, verifier_type=False); pc, tv = l.ouvrir()
print("adresses", pc, tv); print(sh("iptables -S"))
tvpid = subprocess.Popen(["unshare", "-n", "sleep", "60"]); time.sleep(.3)
sh(f"ip link set tv0 netns {tvpid.pid}")
dans = lambda c, v=False: subprocess.run(["nsenter", "-t", str(tvpid.pid), "-n", "sh", "-c", c], capture_output=True, text=True)
dans("ip link set lo up; ip link set tv0 up"); time.sleep(.5)
sonde = r'''
import socket,struct,os,sys
mac=bytes.fromhex(sys.argv[1]); x=os.urandom(4)
def q(t,extra=b""):
    return struct.pack("!BBBB4sHH4s4s4s4s16s64s128s",1,1,6,0,x,0,0x8000,b"",b"",b"",b"",mac,b"",b"")+b"\x63\x82\x53\x63\x35\x01"+bytes([t])+extra+b"\xff"
s=socket.socket(socket.AF_INET,socket.SOCK_DGRAM);s.setsockopt(1,6,1);s.setsockopt(1,25,b"tv0");s.bind(("",68));r=socket.socket(socket.AF_PACKET,socket.SOCK_DGRAM,socket.htons(0x0800));r.bind(("tv0",0));r.settimeout(3)
s.sendto(q(1),("255.255.255.255",67))
try:
    while True:
        d=r.recv(2000)[28:]
        if d[:1]==b"\x02": break
    print("offre",socket.inet_ntoa(d[16:20]), "passerelle" if b"\x03\x04" in d[240:] else "sans passerelle")
except TimeoutError: print("aucune offre")
'''
r = lambda mac: subprocess.run(["nsenter", "-t", str(tvpid.pid), "-n", sys.executable, "-I", "-c", sonde, mac.replace(":", "")], capture_output=True, text=True)
a = r(TV); print("DHCP TV :", a.stdout.strip(), a.stderr[-200:]); assert tv in a.stdout and "sans" in a.stdout
b = r("aa:bb:cc:dd:ee:ff"); print("DHCP inconnu :", b.stdout.strip()); assert "aucune" in b.stdout
srv = [subprocess.Popen([sys.executable, "-I", "-m", "http.server", str(p)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL) for p in (7236, 1716)]; time.sleep(1)
con = lambda ip, p: "ok" in dans(f"timeout 2 bash -c 'exec 3<>/dev/tcp/{pc}/{p}' && echo ok").stdout
dans(f"ip addr add {tv}/24 dev tv0")
x = con(tv, 7236), con(tv, 1716); print("TV -> 7236 :", x[0], " TV -> 1716 :", x[1]); assert x == (True, False)
dans(f"ip addr flush dev tv0; ip addr add 192.168.49.77/24 dev tv0"); y = con(0, 7236); print("autre adresse -> 7236 :", y); assert not y
for s in srv: s.kill()
l.fermer(); tvpid.kill()
assert sh("iptables -S; ip6tables -S") == avant; print("ok pare-feu rendu à l'identique")
# Rôle inverse : la TV est point d'accès
sh("ip link del p2p-wlo1-0", False); sh("ip link add p2p-wlo1-0 type veth peer name tv1; ip link set p2p-wlo1-0 up")
sh("ip addr add 192.168.49.20/24 dev p2p-wlo1-0")
for ip in ("192.168.49.20", "8.8.8.8", "192.168.1.1", "1;id", ""):
    try: Lien.client("p2p-wlo1-0", ip, verifier_type=False); sys.exit(f"ACCEPTÉ : {ip}")
    except Refus: pass
try: Lien.client("p2p-wlo1-0", "192.168.49.1"); sys.exit("type non vérifié")
except Refus: pass
l = Lien.client("p2p-wlo1-0", "192.168.49.1", verifier_type=False); assert l.ouvrir() == ("192.168.49.20", "192.168.49.1")
r2 = sh("iptables -S"); assert "-s 192.168.49.1/32 -p udp -m udp --sport 67 --dport 68" in r2 and "-A ECRANTV -j DROP" in r2
l.fermer(); assert "192.168.49.20" in sh("ip addr") and sh("iptables -S; ip6tables -S") == avant; print("ok rôle client")
print("RÉUSSI")
