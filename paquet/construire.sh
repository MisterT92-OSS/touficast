#!/bin/sh
# Construit touficast_VERSION_amd64.deb dans le dossier donné (sans root).
set -eu
cd "$(dirname "$0")/.."; V=0.2.0; SORTIE=$(realpath "${1:-.}"); R=$(mktemp -d); trap 'rm -rf "$R"' EXIT
umask 022; chmod 755 "$R"
L=$R/usr/lib/ecran-tv; mkdir -p "$L/ecran_tv" "$L/assistant" "$R/usr/bin" "$R/DEBIAN" "$R/usr/lib/systemd/system" \
 "$R/usr/share/applications" "$R/usr/share/dbus-1/system-services" "$R/usr/share/dbus-1/system.d" "$R/usr/share/polkit-1/actions" "$R/usr/share/doc/touficast"
install -m644 ecran_tv/*.py "$L/ecran_tv/"; install -m644 assistant/*.py "$L/assistant/"
cat > "$R/usr/bin/touficast" <<'X'
#!/bin/sh
cd / && PYTHONPATH=/usr/lib/ecran-tv PYTHONNOUSERSITE=1 exec /usr/bin/python3 -u -P -m ecran_tv "$@"
X
chmod 755 "$R/usr/bin/touficast"
ln -s touficast "$R/usr/bin/ecran-tv"  # ancien nom, pour les raccourcis existants
cat > "$R/usr/share/applications/io.github.ecran_tv.EcranTv.desktop" <<'X'
[Desktop Entry]
Type=Application
Name=TouFiCast
GenericName=Écran sans fil Miracast
Comment=Étendre l'écran sur une TV sans fil
Exec=touficast
Icon=video-display
Categories=AudioVideo;
Keywords=miracast;cast;tv;diffuser;
X-KDE-Shortcuts=Meta+K
X
gcc -O2 -Wall -Wextra -Werror -D_FORTIFY_SOURCE=2 -fstack-protector-strong -fPIE -pie -Wl,-z,relro,-z,now \
    "kde/ecran-kde.c" -s -o "$R/usr/lib/ecran-tv/ecran-kde"
chmod 755 "$R/usr/lib/ecran-tv/ecran-kde"
# KWin n'ouvre la création d'écran qu'au programme désigné ici.
cat > "$R/usr/share/applications/io.github.ecran_tv.kde.desktop" <<'X'
[Desktop Entry]
Type=Application
Name=TouFiCast (écran virtuel KDE)
Exec=/usr/lib/ecran-tv/ecran-kde
NoDisplay=true
X-KDE-Wayland-Interfaces=zkde_screencast_unstable_v1
X
cat > "$R/usr/share/dbus-1/system-services/io.github.ecran_tv.Assistant.service" <<'X'
[D-BUS Service]
Name=io.github.ecran_tv.Assistant
Exec=/bin/false
User=root
SystemdService=ecran-tv-assistant.service
X
cat > "$R/usr/share/dbus-1/system.d/io.github.ecran_tv.Assistant.conf" <<'X'
<!DOCTYPE busconfig PUBLIC "-//freedesktop//DTD D-BUS Bus Configuration 1.0//EN" "http://www.freedesktop.org/standards/dbus/1.0/busconfig.dtd">
<busconfig>
  <policy user="root"><allow own="io.github.ecran_tv.Assistant"/></policy>
  <policy context="default"><allow send_destination="io.github.ecran_tv.Assistant"/></policy>
</busconfig>
X
cat > "$R/usr/share/polkit-1/actions/io.github.ecran_tv.policy" <<'X'
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE policyconfig PUBLIC "-//freedesktop//DTD PolicyKit Policy Configuration 1.0//EN" "http://www.freedesktop.org/standards/PolicyKit/1.0/policyconfig.dtd">
<policyconfig><action id="io.github.ecran_tv.diffuser">
  <description>Préparer le lien direct avec la TV</description>
  <message>Autorisation nécessaire pour diffuser sur la TV</message>
  <defaults><allow_any>no</allow_any><allow_inactive>no</allow_inactive><allow_active>yes</allow_active></defaults>
</action></policyconfig>
X
cat > "$R/usr/lib/systemd/system/ecran-tv-assistant.service" <<'X'
[Unit]
Description=Lien direct avec la TV (TouFiCast)

[Service]
Type=dbus
BusName=io.github.ecran_tv.Assistant
Environment=PYTHONPATH=/usr/lib/ecran-tv
WorkingDirectory=/
ExecStart=/usr/bin/python3 -P -m assistant.service
CapabilityBoundingSet=CAP_NET_ADMIN CAP_NET_RAW CAP_NET_BIND_SERVICE CAP_SETUID CAP_SETGID CAP_SETPCAP CAP_KILL
NoNewPrivileges=yes
ProtectSystem=strict
ProtectHome=yes
PrivateTmp=yes
PrivateDevices=yes
ProtectKernelModules=yes
ProtectKernelLogs=yes
ProtectControlGroups=yes
ProtectClock=yes
ProtectHostname=yes
ProtectProc=invisible
RuntimeDirectory=ecran-tv
RestrictAddressFamilies=AF_UNIX AF_INET AF_INET6 AF_NETLINK AF_PACKET
RestrictNamespaces=yes
RestrictRealtime=yes
RestrictSUIDSGID=yes
LockPersonality=yes
MemoryDenyWriteExecute=yes
SystemCallArchitectures=native
SystemCallFilter=@system-service
MemoryMax=128M
TasksMax=16
X
cp README.md "$R/usr/share/doc/touficast/"
cat > "$R/usr/share/doc/touficast/copyright" <<'X'
Format: https://www.debian.org/doc/packaging-manuals/copyright-format/1.0/
Files: *
Copyright: 2026 les auteurs de TouFiCast ; négociation RTSP reprise de FluxCast, 2025 IlyaP358 et contributeurs
License: GPL-3.0-or-later
 Texte complet : /usr/share/common-licenses/GPL-3
X
cat > "$R/DEBIAN/control" <<X
Package: touficast
Conflicts: ecran-tv
Replaces: ecran-tv
Provides: ecran-tv
Version: $V
Architecture: amd64
Maintainer: MisterT92-OSS <MisterT92-OSS@users.noreply.github.com>
Homepage: https://github.com/MisterT92-OSS/touficast
Depends: libc6, python3 (>= 3.13), python3-gi, gir1.2-gtk-4.0, gir1.2-adw-1 (>= 1.6), gir1.2-gstreamer-1.0, gir1.2-gst-plugins-base-1.0, gstreamer1.0-pipewire, gstreamer1.0-plugins-base, gstreamer1.0-plugins-good, gstreamer1.0-plugins-bad, gstreamer1.0-libav, gstreamer1.0-plugins-ugly, pulseaudio-utils, network-manager, wpasupplicant, iw, iproute2, iptables, dnsmasq-base, polkitd, gnome-shell (>= 48) | kwin-wayland (>= 4:6.3)
Section: video
Priority: optional
Description: TouFiCast, écran étendu sans fil sur une TV Miracast (GNOME ; KDE expérimental)
 Équivalent de Windows+K : 1080p60, son, sur tout Wi-Fi.
X
cat > "$R/DEBIAN/postinst" <<'X'
#!/bin/sh
set -e
[ ! -d /run/systemd/system ] || systemctl daemon-reload || true
dbus-send --system --type=method_call --dest=org.freedesktop.DBus / org.freedesktop.DBus.ReloadConfig || true
X
cat > "$R/DEBIAN/prerm" <<'X'
#!/bin/sh
set -e
[ ! -d /run/systemd/system ] || systemctl stop ecran-tv-assistant.service || true
X
chmod 755 "$R/DEBIAN/postinst" "$R/DEBIAN/prerm"
dpkg-deb --root-owner-group -Zxz -b "$R" "$SORTIE/touficast_${V}_amd64.deb"
X=$(cd "$SORTIE" && sha256sum "touficast_${V}_amd64.deb"); echo "$X"
