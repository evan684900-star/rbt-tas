"""Lecture de la barre de vie : repère quand un coup a été reçu, pour ne pas le reprendre.

Le joueur entoure sa barre de vie une seule fois par jeu. On y compte ensuite les pixels
« allumés » (vifs, ou clairs si la barre est blanche) : ça marche pour une barre comme
pour des cœurs. Une vie écrite en chiffres est lue par chiffres.py.
"""
import json

import numpy as np
from PIL import Image

LARGEUR = 160       # la zone est ramenée à cette largeur au maximum
AVANT_COUP = 15     # images (1 s) avant un coup : ce qui l'a provoqué
PERTE_MINI = 0.025  # part de la vie totale
VIDE = 0.04         # en dessous, la barre est vide ou cachée (fondu compris)


def _vif(a):
    return a.max(axis=-1) - a.min(axis=-1)


class Jauge:
    """zone : (gauche, haut, droite, bas) en fractions de la fenêtre du jeu."""

    def __init__(self, zone, vivacite, clarte):
        self.zone, self.vivacite, self.clarte = tuple(zone), vivacite, clarte

    @classmethod
    def etalonner(cls, image, zone):
        """Apprend l'aspect de la barre d'après une capture où elle est bien remplie."""
        a = cls._decouper(image, zone)
        vif, clair = _vif(a), a.max(axis=-1)
        fort = float(np.percentile(vif, 95))
        if fort >= 60:
            return cls(zone, fort, float(np.median(clair[vif >= 0.6 * fort])))
        clarte = float(np.percentile(clair, 95))
        if clarte - np.percentile(clair, 5) < 40:
            raise ValueError("Je ne vois pas de barre de vie ici. Entoure-la bien, avec de la vie dedans.")
        return cls(zone, 0.0, clarte)

    @staticmethod
    def _decouper(image, zone):
        l, h = image.size
        g, t, d, b = zone
        boite = int(g * l), int(t * h), max(int(d * l), int(g * l) + 2), max(int(b * h), int(t * h) + 2)
        m = image.crop(boite)
        if m.width > LARGEUR:
            m = m.resize((LARGEUR, max(1, round(m.height * LARGEUR / m.width))), Image.Resampling.BOX)
        return np.asarray(m.convert("RGB")).astype(np.int16)

    def lire(self, image):
        """Part de la zone qui est allumée, de 0 à 1."""
        a = self._decouper(image, self.zone)
        clair = a.max(axis=-1)
        allume = clair >= 0.6 * self.clarte
        if self.vivacite:
            allume &= _vif(a) >= 0.5 * self.vivacite
        return float(allume.mean())

    def sauver(self, f):
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(json.dumps([self.zone, self.vivacite, self.clarte]), encoding="utf8")

    @classmethod
    def charger(cls, f):
        try:
            return cls(*json.loads(f.read_text(encoding="utf8")))
        except (OSError, ValueError, TypeError):
            return None


def _boucher(v):
    """Remplace les valeurs illisibles (NaN) par la dernière connue."""
    connus = np.flatnonzero(np.isfinite(v))
    return v[connus[np.maximum(np.searchsorted(connus, np.arange(len(v)), side="right") - 1, 0)]] if len(connus) else v


def coups(vie, nombre=False):
    """Images où un coup a été reçu, avec la part de vie perdue : liste de (indice, perte).

    nombre : la vie est écrite en chiffres. Zéro veut alors dire mort, et caché vaut NaN.
    """
    v = _boucher(np.asarray(vie, float))
    if len(v) < 12 or not np.isfinite(v).any() or np.nanmax(v) <= 0:
        return []
    plein = np.nanpercentile(v, 98)
    if plein <= 0:      # barre presque toujours cachée
        return []
    v = np.nan_to_num(v / plein)
    # Barre disparue (menu, cinématique), parfois en fondu : on garde la valeur d'avant,
    # sauf si la vie était déjà basse, car c'est alors une vraie mort.
    tenu, garde = v.copy(), None
    for i, x in enumerate(v):
        if x > VIDE or nombre:
            garde = None
            continue
        if garde is None and i:
            k = max(0, i - 6)
            j = k + int(np.argmax(v[k:i]))
            garde = v[j] if v[j] > 0.45 else 0.0
            if garde:
                while j < i and v[j] > garde - 0.1:
                    j += 1
                tenu[j:i] = garde
        tenu[i] = garde or 0.0
    # Médiane glissante : la barre clignote souvent quand on est touché.
    large = np.pad(tenu, 3, mode="edge")
    lisse = np.median(np.lib.stride_tricks.sliding_window_view(large, 7), axis=1)
    trouves, i = [], 1
    while i < len(lisse):
        if lisse[i] < lisse[i - 1] - 0.004:
            debut = lisse[max(0, i - 4): i].max()
            j = i
            while j + 1 < len(lisse) and lisse[j + 1] <= lisse[j] and j - i < 12:
                j += 1
            # La perte doit durer, sinon ce n'était qu'un effet visuel
            apres = lisse[j: j + 8].max()
            if debut - apres >= PERTE_MINI:
                trouves.append((i, float(debut - apres)))
                i = j + 1
                continue
        i += 1
    return trouves


def avant_un_coup(n, indices, segments=None, marge=AVANT_COUP):
    """Masque des images qui mènent à un coup, sans remonter au-delà d'une pause."""
    m = np.zeros(n, bool)
    for i in indices:
        k = max(0, i - marge)
        if segments is not None:
            while k < i and segments[k] != segments[i]:
                k += 1
        m[k: i + 1] = True
    return m
