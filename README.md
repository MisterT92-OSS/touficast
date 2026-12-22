# TouFiCast

> *« Salem, World! »*
>
> Tou**Fi** + Wi-**Fi** + **Cast** : le premier `Hello, World!` qui s'affiche sur la télé.

L'équivalent de **Windows+K** pour Debian (GNOME ou KDE Plasma) : étend le bureau, avec le son,
sur une TV ou un écran sans fil **Miracast**.

- Écran étendu jusqu'en 1080p à 60 images/s, sans câble ni application sur la TV
- Se connecte que le PC soit en 2,4, 5 ou 6 GHz, ou sans aucun réseau
- Son AAC ou PCM ; débit adapté à la qualité du lien

## Ce qu'il faut

- Debian 13 ou équivalent, avec **GNOME 48 ou plus**, ou **KDE Plasma 6.3
  ou plus** sous Wayland (KDE : **expérimental**, voir plus bas)
- Une carte Wi-Fi compatible Wi-Fi Direct (P2P), gérée par NetworkManager
- Un compte membre du groupe `netdev` (cas habituel du premier compte sous Debian)
- `wpa_supplicant` **2.11** conseillé : c'est la seule version essayée avec succès.
  Debian 13 fournit la 2.10, avec laquelle la connexion à la TV de test échouait.

L'encodage utilise la carte graphique (Intel, AMD ou NVIDIA) si possible, sinon le processeur.

## Installation

    sudo apt install ./touficast_VERSION_amd64.deb
    touficast --raccourci    # GNOME : ouvre le panneau avec Windows+K

Mettez l'écran en mode « Recopie d'écran » (Screen Mirroring), appuyez sur
Windows+K, puis choisissez-le. La connexion prend de 8 à 35 secondes.

Sous KDE, le paquet demande Windows+K (non vérifié) ; sinon, ajoutez le raccourci à la main.

Désinstallation : `sudo apt remove touficast`

Anciennement `ecran-tv` : le nouveau paquet le remplace en gardant les réglages.

## Compatibilité

Essayé avec **une seule TV réelle**, une Samsung S90F. Les autres types de
récepteurs (son PCM seul, formats de moniteurs, 640x480 obligatoire) ne sont
vérifiés qu'avec un récepteur simulé d'après la norme. La saisie d'un code et les
écrans déjà points d'accès n'ont pas été essayés sur un vrai appareil. Vos retours
sont bienvenus. Chromecast et AirPlay sont d'autres technologies, non gérées.

Les vidéos protégées (HDCP) ne sont pas prises en charge.

### KDE Plasma : expérimental

Essayé sur un PC (Plasma 6.3, Intel + NVIDIA) : l'écran étendu se crée et l'image
s'encode, mais la capture y est plus lente que sous GNOME (au mieux 39 images/s
mesurées au lieu de 60, parfois bien moins). La diffusion complète vers une TV
depuis KDE n'a pas encore été essayée.

### Si la TV ne répond plus

Un lien coupé pendant la connexion peut bloquer la TV quelques minutes. Débranchez-la
30 secondes, puis rallumez-la.

### Fiabilité mesurée

Sur la TV de test, sous GNOME : 28 connexions sur 28 en 5 GHz lors des deux séries
de référence. En 2,4 GHz, une série de 9 a eu deux échecs, après un lien coupé.
En 6 GHz et sans réseau, seulement deux essais chacun, réussis. Plus longue
diffusion continue observée : environ 10 minutes.

## Sécurité

- L'application n'a aucun droit administrateur. Un petit service D-Bus, limité par
  systemd et polkit à la session active, règle l'adresse et le pare-feu du lien.
- Seule la TV choisie peut joindre le PC, et seulement sur le port vidéo (7236).
  Le reste du lien est bloqué, sans transit vers le réseau. Rien ne reste après l'arrêt.
- La TV ne fournit ni route ni DNS. Ses messages sont bornés et vérifiés.
- Le nom d'un écran peut être imité : vérifiez-le à la première connexion.
- Le lien radio est chiffré (WPA2). Le flux vidéo ne l'est pas davantage.

## Développement

    python3 -m unittest discover -s tests   # tests rapides
    python3 tests/essai_kde.py              # écran étendu KDE, KWin simulé
    tests/isole.sh                          # DHCP et pare-feu, réseau isolé
    python3 tests/essai_complet.py          # chaîne entière, TV simulée
    python3 tests/essai_session.py coupure  # reprise (ou telecommande, teardown)
    python3 tests/essai_panneau.py          # panneau, diffusion simulée
    paquet/construire.sh .                  # construit le paquet
    python3 outils/diffuser.py MAC 20       # mire et mesures sur une vraie TV

## Licence et remerciements

GPL-3.0-or-later. La négociation RTSP s'appuie sur
[FluxCast](https://github.com/IlyaP358/FluxCast), d'IlyaP358 et contributeurs.
