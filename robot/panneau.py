"""Le panneau « Interactions » de Territory Control 2 : tout ce qui est à portée, même caché derrière autre chose.

Chaque case montre le milieu du dessin de l'objet, deux fois plus grand que nature : on la reconnaît au pixel près.
Un clic gauche sur une case ouvre l'objet, un second clic le referme.
"""
from .vision import cv2
import numpy as np
from PIL import Image

from . import chiffres, stockage

COTE = 48        # intérieur d'une case à l'échelle normale du jeu, en pixels
PAS = 56         # distance entre deux cases
SEUIL = 0.85     # 1,00 sur une vraie capture ; 0,69 pour le meilleur mauvais candidat
FOND = 23        # gris du fond des cases


class Panneau:
    def __init__(self, sprites):
        """`sprites` : [(nom, gris, masque)], en pixels du jeu."""
        self.dessins = [(nom, cv2.copyMakeBorder(np.where(m > 0, g, FOND).astype(np.float32), 12, 12, 12, 12,
                                                 cv2.BORDER_CONSTANT, value=FOND)) for nom, g, m in sprites]

    def lire(self, image):
        """[(nom, x, y)] des bâtiments listés, dans l'ordre du jeu ; x et y entre 0 et 1. None si le panneau n'est pas affiché."""
        cases = self._cases(image)
        if cases is None:
            return None
        noms = [(self._nommer(image, c), c) for c in cases]
        return [(nom, (x + cote / 2) / image.width, (y + cote / 2) / image.height) for nom, (x, y, cote) in noms if nom]

    def _cases(self, image):
        carres = sorted(stockage.trouver_carres(image, 80), key=lambda c: (c[1], c[0]))
        for x, y, cote in carres:
            e = cote / COTE
            # Première case du panneau : rien juste à gauche ni au-dessus, et le titre au-dessus d'elle.
            if any((abs(a - x) < 4 and 0 < y - b < 1.3 * PAS * e) or (abs(b - y) < 4 and 0 < x - a < 1.3 * PAS * e)
                   for a, b, c in carres if abs(c - cote) <= 2):
                continue
            titre = image.crop((round(x), round(y - 34 * e), round(x + 164 * e), round(y - 6 * e)))
            if y < 34 * e or "INTERAC" not in chiffres.lire_mots(titre).upper().replace(" ", ""):
                continue
            sortie, pas = [], PAS * e
            for a, b, c in carres:
                j, i = (a - x) / pas, (b - y) / pas
                if abs(c - cote) <= 2 and -0.1 < j < 12 and -0.1 < i and abs(j - round(j)) < 0.08 and abs(i - round(i)) < 0.08:
                    if round(i) <= (max(s[0] for s in sortie) + 1 if sortie else 0):  # pas le panneau d'en dessous
                        sortie.append((round(i), round(j), (a, b, c)))
            return [s[2] for s in sorted(sortie)]
        return None

    def _nommer(self, image, case):
        x, y, cote = case
        vue = image.convert("L").crop((x, y, x + cote, y + cote)).resize((COTE, COTE), Image.Resampling.NEAREST)
        a, notes = np.asarray(vue).astype(np.float32), []
        for d in (2, 3):  # un pixel du jeu en fait deux à l'écran : on prend l'un ou l'autre
            p = a[d:d + 42:2, d:d + 42:2]
            if p.std() < 4:
                return None
            notes += [(float(cv2.matchTemplate(s, p, cv2.TM_CCOEFF_NORMED).max()), nom) for nom, s in self.dessins]
        note, nom = max(notes)
        return nom if note >= SEUIL else None
