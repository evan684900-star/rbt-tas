"""« Est-ce que j'ai déjà vu ça ? » : compare l'écran à tout ce que le joueur a montré.

Un réseau de neurones répond toujours quelque chose, même devant un écran inconnu : il invente. Ici, on
garde un résumé de chaque écran montré, et on regarde si celui de maintenant ressemble à l'un d'eux.
"""
import numpy as np

from . import sessions

CASES = 12          # un écran 84x84 devient 12x12
MAXI = 4000         # écrans retenus
MINI = 300          # avec moins d'écrans montrés, tout paraîtrait inconnu
SEUILS = (0.3, 0.55)    # bornes de l'écart à partir duquel un écran est inconnu
PAS = 5             # une image regardée sur 5
PRUDENCE = 6.0      # secondes de prudence avant de tout retenter : sinon il resterait coincé dans un menu inconnu
PERDU = 1.5         # secondes d'inconnu avant de se dire perdu : une explosion ou un fondu ne compte pas


def resumer(images):
    """(n, 84, 84) -> (n, 144) : les formes de l'écran, sans tenir compte de sa luminosité."""
    s = images.reshape(-1, CASES, 7, CASES, 7).mean(axis=(2, 4), dtype=np.float32).reshape(len(images), -1)
    s -= s.mean(axis=1, keepdims=True)
    return s / (np.linalg.norm(s, axis=1, keepdims=True) + 20)


def _ecarts(a, b):
    """Écart de chaque écran de `a` avec le plus proche de `b` : 0 identique, 1 rien à voir."""
    return np.concatenate([1 - (a[i:i + 512] @ b.T).max(axis=1) for i in range(0, len(a), 512)]) if len(a) else np.zeros(0, np.float32)


class Souvenirs:
    def __init__(self, images, blocs):
        """blocs : numéro de passage de chaque image. Des passages mis de côté disent quel écart est normal dans ce jeu."""
        r, temoin = resumer(images), blocs % 7 == 3
        self.vus, self.seuil = r, SEUILS[0]
        if temoin.any() and not temoin.all():
            self.seuil = float(np.clip(np.percentile(_ecarts(r[temoin], r[~temoin]), 98), *SEUILS))
        self.reprendre()

    @classmethod
    def du_jeu(cls, jeu):
        """Les écrans des parties où le joueur tenait les touches, ou None s'il en a trop peu montré."""
        images, blocs, n = [], [], 0
        for s in sessions.lister(jeu):
            if s["images_humaines"]:
                d = sessions.charger_donnees(s["dossier"])
                i = np.flatnonzero(d["humain"])
                images.append(d["images"][i])
                blocs.append(n + i // 150)
                n = blocs[-1][-1] + 1
        if sum(map(len, images)) < MINI:
            return None
        images, blocs = np.concatenate(images), np.concatenate(blocs)
        g = np.linspace(0, len(images) - 1, min(MAXI, len(images))).astype(int)
        return cls(images[g], blocs[g])

    def reprendre(self):
        """La partie a repris : on oublie ce qu'on pensait."""
        self.n, self.depuis, self.perdu = 0, None, False

    def regarder(self, image, t):
        """À appeler à chaque image. True si le robot est perdu depuis un moment."""
        if self.n % PAS == 0:
            if _ecarts(resumer(image[None]), self.vus)[0] <= self.seuil:
                self.depuis, self.perdu = None, False
            else:
                self.depuis = t if self.depuis is None else self.depuis
                self.perdu = t - self.depuis >= PERDU
        self.n += 1
        return self.perdu

    def prudent(self, t):
        return self.perdu and t - self.depuis < PRUDENCE

    def moments_perdus(self, images, ips):
        """Dans une partie enregistrée, vrai pour chaque image où le robot était perdu."""
        inconnu = np.repeat(_ecarts(resumer(images[::PAS]), self.vus) > self.seuil, PAS)[:len(images)]
        bords = np.flatnonzero(np.diff(np.concatenate([[0], inconnu.astype(np.int8), [0]])))
        for a, b in zip(bords[::2], bords[1::2]):
            if b - a < PERDU * ips:
                inconnu[a:b] = False
        return inconnu
