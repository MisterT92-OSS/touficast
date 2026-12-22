#!/bin/sh
# Tests réseau dans un espace isolé : ni root, ni effet sur le PC.
cd "$(dirname "$0")/.." || exit 1
exec unshare --user --map-root-user --net --mount --pid --mount-proc --fork --kill-child sh -c \
  'mount -t sysfs sysfs /sys && mount -t tmpfs tmpfs /run && exec python3 tests/isole_reseau.py'
