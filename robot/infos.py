"""Les infos que le joueur a entourées à l'écran : sa vie, ses munitions, son score…"""
import json
from dataclasses import asdict, dataclass

import numpy as np

from . import chiffres, experts, sessions
from .vie import Jauge

ROLES = {
    "vie": "Ma vie : si ça baisse, j'ai raté",
    "info": "Une info utile pour décider quoi faire",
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
        return [Zone(**{**z, "zone": tuple(z["zone"])}) for z in json.loads(_fichier(jeu).read_text(encoding="utf8"))]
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
