"""Lire une fenêtre de stockage de Territory Control 2 : quel objet dans quelle case, et combien.

Les cases sont repérées par leur cadre, puis chacune est comparée aux images officielles du jeu
installé (voir objets.py), en ignorant la partie cachée par l'étiquette de la quantité.
"""
import json
from dataclasses import dataclass

from .vision import cv2
import numpy as np
from PIL import Image

from . import chiffres, sessions

COTE = 40             # intérieur d'une case à l'échelle normale du jeu, en pixels
PAS = 48              # distance entre deux cases
ICONE = (4, 5)        # coin de l'icône (32x32) dans la case
ETIQUETTE = 26        # première ligne de l'étiquette dans la case
ECART_MAXI = 10.0     # au-delà, l'objet n'est pas dans le catalogue…
AVANCE = 1.15         # le deuxième candidat doit être au moins 15 % moins ressemblant
ECART_ICONE = 4.0     # en dessous, ce morceau de case montre l'icône et non l'étiquette
ECART_ANIME = 20.0    # … sauf s'il écrase tous les autres : l'icône scintille (la monnaie)
AVANCE_ANIME = 2.0


@dataclass
class Case:
    zone: tuple              # (x, y, droite, bas) en pixels de l'image reçue
    objet: object = None     # None : objet inconnu ou pas assez sûr
    quantite: float = None
    vide: bool = False
    candidats: tuple = ()    # [(clé, écart)] les plus ressemblants


def trouver_cases(image):
    """Zones des cases du plus grand groupe visible, ligne par ligne."""
    return max(trouver_blocs(image), key=len, default=[])


def trouver_carres(image, sombre=95):
    """[(x, y, côté)] : l'intérieur de chaque case à cadre gris-vert du jeu."""
    a = np.asarray(image.convert("RGB")).astype(np.int16)
    haut = a.max(axis=2)
    cadre = (haut >= sombre) & (haut < 175) & (a[..., 1] >= a[..., 0]) & (a[..., 1] >= a[..., 2] + 5)
    _, _, infos, _ = cv2.connectedComponentsWithStats((~cadre).astype(np.uint8), connectivity=4)
    return [tuple(int(v) for v in s[:3]) for s in infos[1:]
            if COTE // 2 <= s[2] <= COTE * 4 and abs(int(s[2]) - int(s[3])) <= 2 and s[4] > 0.8 * s[2] * s[3]]


def trouver_blocs(image):
    """Groupes de cases voisines visibles à l'écran (stockage, inventaire, barre d'objets…)."""
    carres, sortie = trouver_carres(image), []
    while len(carres) >= 4:  # une taille de case à la fois : celles du panneau « Interactions » sont plus grandes
        cote = int(np.median([c[2] for c in carres]))
        sortie += _regrouper([c for c in carres if abs(c[2] - cote) <= 1], cote)
        carres = [c for c in carres if abs(c[2] - cote) > 1]
    return sortie


def _regrouper(reste, cote):
    pas, blocs = cote * PAS / COTE, []
    while reste:
        x0, y0, _ = reste.pop()
        bloc, a_voir = {(0, 0)}, [(0, 0)]
        while a_voir:
            l, c = a_voir.pop()
            for autre in list(reste):
                dl, dc = (autre[1] - y0) / pas, (autre[0] - x0) / pas
                case = round(dl), round(dc)
                if max(abs(dl - case[0]), abs(dc - case[1])) * pas < 3 and abs(case[0] - l) + abs(case[1] - c) <= 2:
                    reste.remove(autre)
                    bloc.add(case)
                    a_voir.append(case)
        blocs.append((x0, y0, bloc))
    return [_completer(*b, pas, cote) for b in blocs if len(b[2]) >= 4]


def _completer(x0, y0, bloc, pas, cote):
    # Un nombre très large déborde sur le cadre et masque sa case : ses voisines la trahissent.
    lignes, colonnes = [l for l, _ in bloc], [c for _, c in bloc]
    toutes = {(l, c) for l in range(min(lignes), max(lignes) + 1) for c in range(min(colonnes), max(colonnes) + 1)
              if (l, c) in bloc or sum(v in bloc for v in ((l, c - 1), (l, c + 1), (l - 1, c), (l + 1, c))) >= 2}
    return [(round(x0 + c * pas), round(y0 + l * pas), round(x0 + c * pas) + cote, round(y0 + l * pas) + cote)
            for l, c in sorted(toutes)]


def _largeur_etiquette(texte):
    return 5 + sum(4 if c in ".," else 6 for c in texte)


class Lecteur:
    def __init__(self, catalogue):
        self.catalogue, self.cles, images = catalogue, [], []
        for o in catalogue.objets.values():
            if o.icone is not None and o.icone.shape[:2] == (16, 16):
                self.cles.append(o)
                images.append(o.icone)
        a = np.stack(images).astype(np.float32)
        alpha = a[..., 3:] / 255
        self.dessins, self.trous = a[..., :3] * alpha, 1 - alpha

    def lire(self, image):
        return [self.lire_case(image, z) for z in trouver_cases(image)]

    def lire_case(self, image, zone):
        case = Case(zone)
        vue = image.convert("RGB").crop(zone).resize((COTE, COTE), Image.Resampling.NEAREST)
        a = np.asarray(vue).astype(np.float32)
        if np.abs(a[4:36, 4:36] - np.median(a[4:36, 4:36], axis=(0, 1))).max() < 15:  # ni icône ni étiquette
            case.vide = True
            return case
        etiquette = vue.crop((1, ETIQUETTE, COTE, COTE - 1))
        grand = etiquette.resize((etiquette.width * 4, etiquette.height * 4), Image.Resampling.NEAREST)
        texte = chiffres.lire_texte(grand)
        case.quantite = chiffres.valeur(texte)
        visible = np.ones((COTE, COTE), bool)
        visible[ETIQUETTE:, :_largeur_etiquette(texte or "0")] = False
        fond = np.median(np.concatenate([a[1:ETIQUETTE, 1:4], a[1:ETIQUETTE, -4:-1]], axis=1), axis=(0, 1))
        x, y = ICONE
        a, visible = a[y:y + 32:2, x:x + 32:2], visible[y:y + 32:2, x:x + 32:2]
        ecarts = (np.abs(self.dessins + fond * self.trous - a).mean(axis=3) * visible).sum(axis=(1, 2)) / visible.sum()
        ordre = np.argsort(ecarts)
        case.candidats = tuple((self.cles[i].cle, round(float(ecarts[i]), 1)) for i in ordre[:3])
        premier, second = ecarts[ordre[0]], ecarts[ordre[1]]
        if (premier <= ECART_MAXI and second >= AVANCE * premier) or (premier <= ECART_ANIME and second >= AVANCE_ANIME * premier):
            case.objet = self.cles[ordre[0]]
            # Un pixel clair de l'icône, collé à l'étiquette, peut se lire comme un chiffre de trop.
            dessin = np.abs(self.dessins[ordre[0]] + fond * self.trous[ordre[0]] - a).mean(axis=2)[(ETIQUETTE - y) // 2 + 1:]
            for k in range(1, len(texte)):
                gauche, droite = ((_largeur_etiquette(t) - x + 1) // 2 for t in (texte[:k], texte))
                if dessin[:, max(0, gauche):droite].size and dessin[:, max(0, gauche):droite].mean() <= ECART_ICONE:
                    case.quantite = chiffres.valeur(texte[:k])
                    break
        return case


def resumer(cases):
    """{clé de l'objet: quantité totale} des cases reconnues."""
    total = {}
    for c in cases:
        if c.objet is not None:
            total[c.objet.cle] = round(total.get(c.objet.cle, 0) + (c.quantite or 0), 2)
    return total


def _fichier(jeu):
    return sessions.dossier_jeu(jeu) / "stockages.json"


def souvenirs(jeu):
    """{nom du stockage: {clé: quantité}} vus la dernière fois."""
    try:
        d = json.loads(_fichier(jeu).read_text(encoding="utf8"))
        return {str(n): {str(k): float(q) for k, q in v.items()} for n, v in d.items()}
    except (OSError, ValueError, AttributeError, TypeError):
        return {}


def retenir(jeu, nom, contenu):
    d = souvenirs(jeu)
    d[nom] = contenu
    f = _fichier(jeu)
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(json.dumps(d, ensure_ascii=False), encoding="utf8")
