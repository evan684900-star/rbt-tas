"""Les infos que le joueur a entourées à l'écran : sa vie, ses munitions, son score…"""
import json
from dataclasses import asdict, dataclass

import numpy as np

from . import chiffres, experts, sessions
from .vie import VIDE, Jauge

ROLES = {
    "vie": "Ma vie : si ça baisse, j'ai raté",
    "info": "Une info utile pour décider quoi faire",
    "ennemi": "La vie de l'adversaire : pour le bilan des combats",
    "score": "Un résultat : à montrer dans les analyses",
}
VIE = "Ma vie"
MAXI = 12           # zones par jeu
MEMOIRE = 45        # images (3 s) pendant lesquelles un nombre caché est supposé inchangé


@dataclass
class Zone:
    nom: str
    role: str
    type: str       # nombre ou barre
    zone: tuple     # gauche, haut, droite, bas en fractions de la fenêtre
    vivacite: float = 0.0
    clarte: float = 0.0

    def decouper(self, image):
        l, h = image.size
        g, t, d, b = self.zone
        x, y = int(g * l), int(t * h)
        return image.crop((x, y, max(round(d * l), x + 2), max(round(b * h), y + 2)))

    def lire(self, image):
        if self.type == "nombre":
            return chiffres.lire_nombre(self.decouper(image))
        return Jauge(self.zone, self.vivacite, self.clarte).lire(image)


def reperer(image, zone, nom="", role="info", type_=None):
    """Zone prête à lire. Sans `type_`, un nombre est cherché d'abord, puis une barre."""
    if type_ != "barre":
        z = Zone(nom, role, "nombre", tuple(zone))
        if z.lire(image) is not None:
            return z
        if type_:
            raise ValueError("Je ne vois pas de nombre ici. Entoure-le de près.")
    try:
        j = Jauge.etalonner(image, zone)
    except ValueError:
        raise ValueError("Je ne vois ni nombre ni barre ici. Entoure de près, avec la barre bien remplie.") from None
    return Zone(nom, role, "barre", j.zone, j.vivacite, j.clarte)


def _fichier(jeu):
    return sessions.dossier_jeu(jeu) / "infos.json"


def charger(jeu):
    try:
        zones = [Zone(**{**z, "zone": tuple(z["zone"])}) for z in json.loads(_fichier(jeu).read_text(encoding="utf8"))]
        for z in zones:     # réglée avant que le bilan des combats existe
            if z.nom == "Vie de l'adversaire" and z.role == "info" and not any(a.role == "ennemi" for a in zones):
                z.role = "ennemi"
        return zones
    except (OSError, ValueError, TypeError, KeyError):
        pass
    j = Jauge.charger(sessions.fichier_vie(jeu))  # réglage d'une version plus ancienne de l'appli
    return [Zone(VIE, "vie", "barre", j.zone, j.vivacite, j.clarte)] if j else []


def sauver(jeu, zones):
    f = _fichier(jeu)
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(json.dumps([asdict(z) for z in zones], ensure_ascii=False), encoding="utf8")


def a_surveiller(jeu, taille):
    """Zones du joueur, plus la barre de vie si un bot expert la connaît déjà."""
    zones = charger(jeu)
    if not any(z.role == "vie" for z in zones):
        j = experts.jauge_vie(jeu, taille)
        if j:
            zones.append(Zone(VIE, "vie", "barre", j.zone, j.vivacite, j.clarte))
    return zones


class Echelle:
    """Vraie part de vie restante : 1 quand la barre est pleine, None quand elle est cachée.

    Une barre pleine n'allume jamais toute la zone entourée, et un menu ou un écran d'histoire
    la fait disparaître. On retient donc la plus grande valeur vue, d'une partie à l'autre, et
    on lisse sur un tiers de seconde pour ignorer fondus et clignotements.
    """
    LISSAGE = 5
    MEMOIRE = 15    # images pendant lesquelles une barre qui clignote garde sa dernière valeur

    def __init__(self, jeu, zones):
        self.nom = next((z.nom for z in zones if z.role == "vie" and z.type == "barre"), None)
        self.fichier = sessions.dossier_jeu(jeu) / "vie_pleine.json"
        self.vues, self.juste, self.absente = [], None, 0
        try:
            self.plein = float(json.loads(self.fichier.read_text(encoding="utf8")))
        except (OSError, ValueError, TypeError):
            self.plein = experts.vie_pleine(jeu)

    @classmethod
    def neuve(cls, nom, plein):
        """Une échelle déjà réglée, qui n'écrit rien : pour relire une partie enregistrée."""
        e = cls.__new__(cls)
        e.nom, e.plein, e.fichier, e.vues, e.juste, e.absente = nom, plein, None, [], None, 0
        return e

    def appliquer(self, lues):
        v = lues.get(self.nom)
        if self.nom is None or v is None:
            return lues
        if v <= VIDE:
            self.vues, self.absente = [], self.absente + 1
            # Vide juste après une vie très basse : c'est une vraie mort. Sinon, un menu.
            if self.absente > self.MEMOIRE:
                self.juste = None
            return {**lues, self.nom: 0.0 if self.juste is not None and self.juste < 0.15 else self.juste}
        self.absente = 0
        self.vues = (self.vues + [v])[-self.LISSAGE:]
        if len(self.vues) < self.LISSAGE:
            return {**lues, self.nom: self.juste}
        milieu = sorted(self.vues)[self.LISSAGE // 2]
        if milieu > self.plein * 1.01 and self.fichier:
            self.plein = milieu
            try:
                self.fichier.parent.mkdir(parents=True, exist_ok=True)
                self.fichier.write_text(json.dumps(round(milieu, 4)), encoding="utf8")
            except OSError:
                pass
        self.juste = min(1.0, milieu / self.plein)
        return {**lues, self.nom: self.juste}


def noms_utiles(jeu):
    """Infos dont le robot se sert pour décider. Un score ne dit pas quoi faire : il n'y est pas."""
    zones = charger(jeu)
    noms = [z.nom for z in zones if z.role != "score"]
    if not any(z.role == "vie" for z in zones) and experts.connait_la_vie(jeu):
        noms.append(VIE)
    return noms


class Lecteur:
    """Lit toutes les zones à chaque image, sans ralentir le jeu.

    Lire un nombre prend une quinzaine de millisecondes : on ne relit que si ses
    pixels ont changé, et un seul nombre par image en plus de la vie.
    """

    def __init__(self, zones):
        self.zones = zones
        self.vu, self.valeurs, self.tour = {}, {}, 0
        self.cachees = {}  # nom -> nombre d'images depuis que le nombre n'est plus lisible

    def _relire(self, z, image):
        """Relit le nombre si ses pixels ont changé. Renvoie True si la lecture a eu lieu."""
        a = np.asarray(z.decouper(image).convert("L"), np.int16)
        avant = self.vu.get(z.nom)
        if avant is not None and avant.shape == a.shape and np.abs(a - avant).max() <= 30:
            return False
        self.vu[z.nom] = a
        v = z.lire(image)
        if v is None:
            self.cachees.setdefault(z.nom, 0)
        else:
            self.valeurs[z.nom] = v
            self.cachees.pop(z.nom, None)
        return True

    def lire(self, image):
        """Dernière valeur connue de chaque zone, None si elle est illisible depuis un moment."""
        for z in self.zones:
            if z.type == "barre":
                self.valeurs[z.nom] = z.lire(image)
            elif z.role == "vie":
                self._relire(z, image)
        autres = [z for z in self.zones if z.type == "nombre" and z.role != "vie"]
        for k in range(len(autres)):  # chacun son tour, en sautant ceux qui n'ont pas bougé
            z = autres[(self.tour + k) % len(autres)]
            if self._relire(z, image):
                self.tour = (self.tour + k + 1) % len(autres)
                break
        for nom in self.cachees:
            self.cachees[nom] += 1
            if self.cachees[nom] > MEMOIRE:
                self.valeurs[nom] = None
        return {z.nom: self.valeurs.get(z.nom) for z in self.zones}
