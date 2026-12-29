"""Bot expert pour Nétherion (https://netherion.vercel.app).

Il ne voit que l'écran et ne se sert que du clavier : il repère Eon à ses couleurs,
estime ses déplacements d'après le défilement du décor, lit la barre de vie, et explore.
Les flèches remplacent A/D, qui changent de place sur un clavier AZERTY.
"""
import random
import time

import numpy as np
from PIL import Image

NOM = "Nétherion"
# Les commandes d'origine du jeu : chaque bouton Xbox et la touche qui fait la même chose.
# Vision est sur la touche physique Q d'un clavier américain, donc A sur un clavier français.
MANETTE = {"STICK_GAUCHE": "GAUCHE", "STICK_DROITE": "DROITE", "STICK_HAUT": "HAUT", "STICK_BAS": "BAS", "STICK_FOND": "MAJ",
           "A": "ESPACE", "B": "L", "X": "J", "Y": "E", "LB": "F", "RB": "R", "LT": "C", "RT": "A",
           "L3": "MAJ", "R3": "G", "SELECT": "TAB", "START": None}
# Le nom des actions, pour les consignes écrites. Se soigner : garder E enfoncé sans bouger.
ACTIONS = {"attaquer": "J", "frapper": "J", "taper": "J", "esquiver": "L", "dash": "L", "parer": "F", "soigner": ("E", 2.6), "interagir": "E",
           "parler": "E", "sauter": "ESPACE", "courir": "MAJ", "onde": "R", "griffe": "C", "vision": "A", "suspens": "X"}


def echelles(h, l):
    """(zoom du décor, taille du texte), tels que le jeu les calcule pour une fenêtre h x l."""
    zoom = max(1, min(int((h * l / (480 * 270)) ** 0.5 + 0.5), l // 280))
    return zoom, min(34.0, max(18.0, 0.007 * l + 0.009 * h + 6))


def proche(a, couleur, ecart):
    return (np.abs(a - np.array(couleur)) <= ecart).all(axis=-1)


def compter(masque, h, l):
    """Nombre de pixels vrais dans une fenêtre h x l centrée sur chaque point."""
    s = np.pad(np.cumsum(np.cumsum(masque, axis=0, dtype=np.int32), axis=1), ((1, 0), (1, 0)))
    H, L = masque.shape
    y0, y1 = np.clip(np.arange(H) - h // 2, 0, H), np.clip(np.arange(H) + h // 2 + 1, 0, H)
    x0, x1 = np.clip(np.arange(L) - l // 2, 0, L), np.clip(np.arange(L) + l // 2 + 1, 0, L)
    return s[y1][:, x1] - s[y0][:, x1] - s[y1][:, x0] + s[y0][:, x0]


VIE_PLEINE = 0.7    # au début de l'aventure ; le ruban s'allonge ensuite avec la vie maximale


def jauge_vie(l, h):
    """Place et couleur du ruban de vie, pour que l'appli compte les coups toute seule."""
    texte = echelles(h, l)[1]
    zone = 5.45 * texte / l, 1.1 * texte / h, 17.2 * texte / l, 2.45 * texte / h
    return zone, 156.0, 236.0


def trouver_eon(a, pres_de=None, jauges=(95, 320)):
    """(x, y) d'Eon, ou None. Il réunit rouge vif, or et bleu-gris sur une petite surface.

    `pres_de` limite la recherche autour d'une position : d'autres personnages lui ressemblent.
    """
    p = a[::2, ::2]
    r, v, b = p[..., 0], p[..., 1], p[..., 2]
    rouge = (r > 185) & (v < 150) & (b < 125) & (r - v > 85)
    dore = (r > 225) & (v > 165) & (b < 185) & (r - b > 70)
    bleu = (b > 130) & (b - r > 25) & (r > 70) & (b - v > 12)
    for m in (rouge, dore, bleu):
        m[: jauges[0] // 2, : jauges[1] // 2] = False  # barre de vie, cœur, touche E
    n = [np.minimum(compter(m, 28, 18), 14) for m in (rouge, dore, bleu)]
    note = n[0] * n[1] * n[2]
    if pres_de is not None:
        x, y = int(pres_de[0] / 2), int(pres_de[1] / 2)
        garde = np.zeros(note.shape, bool)
        garde[max(0, y - 40): max(0, y + 40), max(0, x - 40): max(0, x + 40)] = True
        note = note * garde
    if note.max() < 5 * 5 * 6:
        return None
    ys, xs = np.nonzero(note >= note.max() * 0.9)
    return float(xs.mean() * 2), float(ys.mean() * 2)


def plateformes(a):
    """Petites plateformes flottantes : liste de (x du centre, y du dessus).

    Un bandeau moussu de 40 à 75 pixels, d'une autre couleur que ce qu'il y a
    au-dessus et en dessous (mur sombre ou fenêtre claire).
    """
    s = np.pad(np.cumsum(a, axis=0, dtype=np.int32), ((1, 0), (0, 0), (0, 0)))
    H = len(a)
    y = np.arange(20, H - 20)
    haut, bande, bas = (s[y - 2] - s[y - 7]) / 5, (s[y + 5] - s[y]) / 5, (s[y + 18] - s[y + 13]) / 5
    bon = (np.abs(bande - haut).sum(axis=2) > 36) & (np.abs(bande - bas).sum(axis=2) > 36)
    vert = (a[..., 1] > a[..., 0] + 4) & (a[..., 1] > a[..., 2] + 12) & (a[..., 1] > 55)
    # Part des colonnes conformes sur 44 pixels de large, et mousse sur les deux premières lignes
    c = np.pad(np.cumsum(bon, axis=1), ((0, 0), (1, 0)))
    v = np.pad(np.cumsum(vert, axis=1), ((0, 0), (1, 0)))
    v = v[y] + v[y + 1] + v[y + 2]
    plein = (c[:, 44:] - c[:, :-44] >= 36) & (v[:, 44:] - v[:, :-44] >= 12)
    trouvees = []
    for i in np.flatnonzero(plein.any(axis=1)):
        xs = np.flatnonzero(plein[i])
        for bloc in np.split(xs, np.flatnonzero(np.diff(xs) > 8) + 1):
            if bloc[-1] - bloc[0] > 34:  # trop long : c'est du sol
                continue
            x, h = float(bloc.mean() + 22), int(y[i])
            if not any(abs(x - q[0]) < 30 and abs(h - q[1]) < 14 for q in trouvees):
                trouvees.append((x, h))
    return trouvees


def longueur_vie(a):
    """Longueur du ruban de vie sur l'interface : environ 200 quand il est plein."""
    return int(proche(a, (236, 113, 80), 28).sum(axis=1).max())


def puce_e(a):
    """Vrai si une petite étiquette de touche carrée (« E ») est affichée en bas."""
    m = proche(a, (159, 176, 200), 14)
    lignes = m.sum(axis=1)
    if lignes.max() < 12:
        return False
    xs = np.flatnonzero(m[lignes.argmax()])
    return 14 <= xs[-1] - xs[0] <= 34


def cinematique(a):
    """Bandes noires en haut et en bas."""
    n = len(a) // 10
    return a[: n // 2].max() < 12 and a[-n:].max() < 12


def decalage(avant, maintenant):
    """Défilement (dx, dy) du décor entre deux images, par corrélation de phase."""
    f = np.fft.rfft2(avant) * np.conj(np.fft.rfft2(maintenant))
    c = np.fft.irfft2(f / (np.abs(f) + 1e-3), avant.shape)
    y, x = np.unravel_index(c.argmax(), c.shape)
    H, L = c.shape
    return (x - L if x > L // 2 else x), (y - H if y > H // 2 else y)


class Bot:
    def __init__(self, horloge=time.monotonic, graine=None):
        self.t = horloge
        self.h = random.Random(graine)
        self.sens = 1
        self.camera = np.zeros(2)
        self.gris = None
        self.trace = []            # (temps, x, y) dans le monde
        self.vie_max, self.vie = 200, 0
        self.lieux = []            # (temps, x) des dernières actions E
        self.vies = []             # la barre clignote quand on est touché : on lisse
        self.record, self.record_t = None, 0.0
        self.marche = 0.0          # temps passé à avancer, sans compter soins, dialogues et escalade
        self.t_image = self.t()
        self.touche_a = -99.0      # dernier coup reçu
        self.saut_fin = self.prochain_saut = self.pause_e = self.soin = 0.0
        self.blocages = 0
        self.grimpe = False        # activé quand foncer tout droit ne suffit plus
        self.etages = self.rates = 0
        self.niveau = 0.0
        self.cible_depuis = self.sans_grimper = 0.0
        self.saut_vers = None
        self.vue_t = self.sommet_t = -99.0
        self.pose = 0              # images passées posé sur une plateforme
        self.eon, self.eon_t = (0.0, 0.0), -99.0
        self.info = ""

    def decider(self, image):
        t = self.t()
        duree, self.t_image = t - self.t_image, t
        h, l = image.shape[:2]
        zoom, texte = echelles(h, l)
        # Le décor à sa taille d'origine (un pixel du jeu = un pixel), quelle que soit la fenêtre
        a = image[zoom // 2::zoom, zoom // 2::zoom]
        gris = a[len(a) // 5: len(a) * 17 // 20: 2, ::2].mean(axis=2)
        a = a.astype(np.int16)
        # L'interface a sa propre échelle : on la ramène à un texte de 18 pixels
        k = texte / 18
        jauges = self._interface(image[: int(80 * k), : min(int(330 * k), l // 2)], k)
        invite = self._interface(image[int(h * 0.84): int(h * 0.95)], k)
        coin = int(95 * k / zoom), int(320 * k / zoom)

        if cinematique(a):
            self.gris = None
            self.trace.clear()
            self.info = "cinématique"
            return {"ENTREE"} if t % 0.8 < 0.2 else set()

        if self.gris is not None and self.gris.shape == gris.shape:
            dx, dy = decalage(self.gris, gris)
            if abs(dx) < 40 and abs(dy) < 40:
                self.camera += (2 * dx, 2 * dy)
        self.gris = gris
        # Caché (effet, bord d'écran) ? On le suppose là où on l'a vu en dernier.
        vu = trouver_eon(a, self.eon if t - self.eon_t < 0.6 else None, coin)
        if vu:
            self.eon, self.eon_t = vu, t
        x, y = self.camera + self.eon
        self.trace.append((t, x, y))
        self.trace = [p for p in self.trace if p[0] > t - 1.2]

        self.vies = (self.vies + [longueur_vie(jauges)])[-5:]
        v = sorted(self.vies)[len(self.vies) // 2]
        self.vie_max = max(self.vie_max, v)
        if v < self.vie - 5:
            self.touche_a = t
        self.vie = v

        self.lieux = [p for p in self.lieux if p[0] > t - 45]
        # Deux essais par endroit, sinon il papote en boucle avec les personnages
        if t > self.pause_e and sum(abs(p[1] - x) < 110 for p in self.lieux) < 2 and puce_e(invite):
            self.pause_e = t + 2.5
            self.lieux.append((t, x))
            if self.etages >= 3 or t - self.sommet_t < 6:  # trouvé quelque chose là-haut : retour vers la porte
                self.grimpe, self.etages, self.sens, self.record = False, 0, 1, None
        if self.pause_e - t > 2.3:
            self.info = "agir"
            return {"E"}
        if self.vie_max and v < 0.6 * self.vie_max and t - self.touche_a > 1.5 and t > self.soin:
            self.soin = t + 5  # il faut garder E appuyé, sans bouger
        if self.soin - t > 2.6 and t - self.touche_a > 0.4:
            self.info = "soin"
            return {"E"}
        if self.grimpe and t > self.sans_grimper:
            touches = self._grimper(t, a, coin)
            if touches is not None:
                return touches
        self.marche += min(duree, 0.3)
        return self._bouger(t)

    @staticmethod
    def _interface(morceau, k):
        h, l = morceau.shape[:2]
        taille = max(1, round(l / k)), max(1, round(h / k))
        return np.asarray(Image.fromarray(morceau).resize(taille, Image.Resampling.BOX)).astype(np.int16)

    def _grimper(self, t, a, coin):
        """Monte de plateforme en plateforme. None s'il n'y a rien à escalader."""
        x, pieds = self.eon[0], self.eon[1] + 24
        if t < self.saut_fin and self.saut_vers is not None:
            dx = self.saut_vers - (self.camera[0] - self.saut_camera) - x
            self.info = f"grimpe {dx:+.0f}"
            return self._vers(dx) | {"ESPACE"}

        plats = [p for p in plateformes(a) if p[1] > coin[0] or p[0] > coin[1]]
        dessus = [px for px, y in plats if abs(y - pieds) < 9 and abs(px - x) < 40]
        self.pose = self.pose + 1 if dessus else 0
        recents = [p[2] for p in self.trace if p[0] > t - 0.28]
        au_sol = self.pose >= 2 or (len(recents) >= 3 and max(recents) - min(recents) < 7)
        choix = [(y, px) for px, y in plats if 26 < pieds - y < 64 and abs(px - x) < 125]
        if not choix and dessus and au_sol and self.etages >= 3:
            # Le sommet : grand saut vers la suite, sans se raviser en plein vol.
            self.grimpe, self.etages, self.rates = False, 0, 0
            self.record, self.saut_vers, self.saut_fin, self.sommet_t = None, None, 0.0, t
            self.prochain_saut = t                        # Espace est relâché sur cette image
            self.info = "sommet"
            return set()
        if not choix:
            sous = [px for px, y in plats if 0 <= y - pieds < 70 and abs(px - x) < 60]
            if not au_sol and sous and self.etages:       # en l'air : on vise ce qu'il y a dessous
                self.info = "grimpe retombe"
                return self._vers(min(sous, key=lambda px: abs(px - x)) - x)
            if t - self.vue_t < 0.8:                      # cible masquée un instant
                self.info = "grimpe attend"
                return set()
            return None
        self.vue_t = t
        if not self.cible_depuis:
            self.cible_depuis = t
        if t - self.cible_depuis > 7:                     # n'y arrive pas : on va voir ailleurs
            self.sans_grimper, self.cible_depuis, self.etages = t + 5, 0.0, 0
            return None
        y, cible = min(choix)
        dx = cible - x
        self.info = f"grimpe {dx:+.0f}"
        if not au_sol:
            return self._vers((dessus[0] - x) if dessus else dx)
        if not dessus and abs(dx) > 40:                   # au sol : d'abord se placer dessous
            return self._vers(dx)
        # Départ du saut. Cette image-ci sans Espace : il faut le relâcher entre deux sauts.
        self.saut_fin, self.saut_vers, self.saut_camera = t + 0.7, cible, self.camera[0]
        self.pose = 0
        hauteur = self.trace[-1][2]
        if not dessus:
            self.etages = self.rates = 0
        elif self.etages and hauteur > self.niveau - 22:  # pas plus haut qu'au saut d'avant
            self.rates += 1
            if hauteur > self.niveau + 22:
                self.etages -= 1
            if self.etages >= 3 and self.rates >= 2:      # le sommet : on explore à côté
                self.sans_grimper, self.saut_fin = t + 6, 0.0
                self.record, self.rates = None, 0
                self.info = "sommet"
        else:
            self.etages, self.rates, self.cible_depuis = self.etages + 1, 0, t
        self.niveau = hauteur
        return set()

    @staticmethod
    def _vers(dx):
        return {"DROITE"} if dx > 7 else {"GAUCHE"} if dx < -7 else set()

    def _bloque(self, t):
        if len(self.trace) < 8 or t - self.trace[0][0] < 0.9:
            return False
        xs = [p[1] for p in self.trace]
        return max(xs) - min(xs) < 14

    def _bouger(self, t):
        fleche = "DROITE" if self.sens > 0 else "GAUCHE"
        frappe = {"J"} if t % 0.36 < 0.14 else set()
        combat = t - self.touche_a < 1.6
        # Pas de nouveau record de distance depuis 5 s : c'est un cul-de-sac.
        avancee = self.trace[-1][1] * self.sens
        if self.record is None or avancee > self.record + 30:
            self.record, self.record_t = avancee, self.marche
        elif self.marche - self.record_t > 5:
            self.sens *= -1
            self.grimpe = self.sens < 0   # l'aller au sol, le retour en grimpant
            self.record = None
            return set()
        self.blocages = self._bloque(t)

        if t > self.prochain_saut:
            self.saut_fin = t + 0.5
            self.prochain_saut = t + (0.95 if self.blocages else self.h.uniform(1.0, 1.6))
        saut = {"ESPACE"} if t < self.saut_fin else set()
        self.info = f"{'combat' if combat else 'bloqué' if self.blocages else 'avance'} {fleche}"
        if combat:
            return {fleche} | frappe | saut
        if self.blocages:
            return {fleche} | frappe | saut
        return {fleche, "MAJ"} | saut


_bot = Bot()


def decider(image):
    return _bot.decider(image)
