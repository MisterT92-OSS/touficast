/* SPDX-License-Identifier: GPL-3.0-or-later
 * Crée un écran virtuel KDE (KWin) et le garde tant que l'entrée standard est ouverte.
 * KWin réserve ce protocole aux programmes déclarés par un fichier .desktop : ce
 * programme minuscule évite d'accorder ce droit à tout Python.
 * Écrit « flux N » (nœud PipeWire), ou « erreur TEXTE ». */
#include <errno.h>
#include <poll.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/socket.h>
#include <sys/un.h>
#include <unistd.h>

#define INTERFACE "zkde_screencast_unstable_v1"
enum { AFFICHAGE = 1, REGISTRE, FIN_LISTE, CAPTURE, FLUX };
static int s;
static uint32_t msg[256];
static size_t n; /* mots */

static void echec(const char *t) { printf("erreur %s\n", t); exit(1); }
static void debut(void) { n = 2; }
static void mot(uint32_t v) { msg[n++] = v; }
static void texte(const char *t) {
    uint32_t l = strlen(t) + 1;
    mot(l); msg[n + (l - 1) / 4] = 0; memcpy(msg + n, t, l); n += (l + 3) / 4;
}
static void envoyer(uint32_t objet, uint32_t op) {
    msg[0] = objet; msg[1] = (uint32_t)(n * 4) << 16 | op;
    if (send(s, msg, n * 4, MSG_NOSIGNAL) != (ssize_t)(n * 4)) echec("bureau injoignable");
}

int main(int argc, char **argv) {
    int l = argc == 3 ? atoi(argv[1]) : 0, h = argc == 3 ? atoi(argv[2]) : 0;
    if (l < 320 || l > 7680 || h < 240 || h > 4320) { fprintf(stderr, "usage : ecran-kde LARGEUR HAUTEUR\n"); return 2; }
    setvbuf(stdout, NULL, _IOLBF, 0);
    const char *nom = getenv("WAYLAND_DISPLAY"), *dossier = getenv("XDG_RUNTIME_DIR");
    struct sockaddr_un a = { .sun_family = AF_UNIX };
    if (!nom) nom = "wayland-0";
    int t = nom[0] == '/' ? snprintf(a.sun_path, sizeof a.sun_path, "%s", nom)
                          : snprintf(a.sun_path, sizeof a.sun_path, "%s/%s", dossier ? dossier : "", nom);
    if (t < 0 || (size_t)t >= sizeof a.sun_path) echec("adresse du bureau trop longue");
    s = socket(AF_UNIX, SOCK_STREAM | SOCK_CLOEXEC, 0);
    if (s < 0 || connect(s, (void *)&a, sizeof a)) echec("bureau injoignable");
    debut(); mot(REGISTRE); envoyer(AFFICHAGE, 1);
    debut(); mot(FIN_LISTE); envoyer(AFFICHAGE, 0);

    static union { char o[65536]; uint32_t m[16384]; } r;
    size_t recu = 0; int trouve = 0;
    for (;;) {
        struct pollfd p[2] = { { s, POLLIN, 0 }, { 0, POLLIN, 0 } };
        if (poll(p, 2, -1) < 0) { if (errno == EINTR) continue; return 1; }
        if (p[1].revents) { char c[64]; if (read(0, c, sizeof c) <= 0) return 0; }
        if (!p[0].revents) continue;
        ssize_t k = recv(s, r.o + recu, sizeof r.o - recu, 0);
        if (k <= 0) echec("le bureau a fermé la connexion");
        recu += k;
        while (recu >= 8) {
            uint32_t objet = r.m[0], op = r.m[1] & 0xffff, taille = r.m[1] >> 16, *arg = r.m + 2;
            if (taille < 8 || taille % 4) echec("réponse incorrecte du bureau");
            if (recu < taille) break;
            uint32_t mots = taille / 4 - 2;
            if (objet == AFFICHAGE && op == 0) echec("demande refusée par le bureau");
            if (objet == REGISTRE && op == 0 && mots >= 3) {
                uint32_t lt = arg[1], m = (lt + 3) / 4;
                if (lt && lt <= taille && mots >= m + 3 && lt == sizeof INTERFACE
                    && !memcmp(arg + 2, INTERFACE, lt) && !trouve) {
                    if (arg[2 + m] < 2) echec("version de KDE trop ancienne");
                    trouve = 1;
                    uint32_t numero = arg[0];
                    debut(); mot(numero); texte(INTERFACE); mot(2); mot(CAPTURE); envoyer(REGISTRE, 0);
                    debut(); mot(FLUX); texte("EcranTV"); mot(l); mot(h); mot(256 /* échelle 1 */);
                    mot(2 /* curseur incrusté */); envoyer(CAPTURE, 3);
                }
            }
            if (objet == FIN_LISTE && !trouve) echec("KDE n'autorise pas la création d'écran");
            if (objet == FLUX && op == 0) echec("KDE a arrêté le partage");
            if (objet == FLUX && op == 1 && mots >= 1) printf("flux %u\n", arg[0]);
            if (objet == FLUX && op == 2) echec("KDE n'a pas pu créer l'écran");
            memmove(r.o, r.o + taille, recu -= taille);
        }
        if (recu == sizeof r.o) echec("réponse incorrecte du bureau");
    }
}
