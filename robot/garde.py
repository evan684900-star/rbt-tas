"""Le garde : surveille une zone et tire sur les monstres que le joueur lui a montrés.

Pas d'apprentissage : on cherche à l'écran des morceaux d'image qui ressemblent aux
exemples entourés par le joueur (dans les deux sens, car un monstre se retourne).
"""
import json
from dataclasses import dataclass

from .vision import cv2
import numpy as np
from PIL import Image

from . import sessions

COTE = 18           # taille à laquelle on ramène le petit côté d'un exemple : assez fin, et rapide
SEUIL_MINI = 0.6
CONFIRMER = 2       # images d'affilée avant de tirer
PATIENCE = 8        # images sans cible avant de baisser l'arme
TIR_MAXI = 45       # 3 s de tir sans que la cible disparaisse : elle est sans doute derrière un mur
RAFALE = 8          # images de tir d'affilée avant de relâcher : certaines armes veulent un clic par balle
OUBLI = 120         # images (8 s) pendant lesquelles on ignore une cible intouchable
MAXI = 8            # exemples
SOUVENIR = 10       # images pendant lesquelles un ami perdu de vue est censé être encore là, caché derrière la cible


@dataclass
class Exemple:
    nom: str
    image: Image.Image
    hauteur: int        # hauteur de la fenêtre lors de la capture
    seuil: float
    bloque: bool = False    # signe affiché par le jeu quand le tir ne passe pas, au lieu d'un monstre
    ami: bool = False       # à ne jamais toucher


def _tableau(image):
    return np.ascontiguousarray(np.asarray(image.convert("RGB")))


def _carte(vue, modele):
    c = cv2.matchTemplate(vue, modele, cv2.TM_CCOEFF_NORMED)
    return np.where(np.isfinite(c), c, 0)


def _reduire(a, k):
    return cv2.resize(a, (max(6, round(a.shape[1] * k)), max(6, round(a.shape[0] * k))), interpolation=cv2.INTER_AREA)


def nouvel_exemple(image, zone, nom, bloque=False, ami=False):
    """Exemple pris sur une capture. Le décor de la même capture sert à régler la sévérité."""
    l, h = image.size
    x, y, d, b = round(zone[0] * l), round(zone[1] * h), round(zone[2] * l), round(zone[3] * h)
    if d - x < 8 or b - y < 8:
        raise ValueError("Trop petit : entoure le monstre en entier.")
    a = _tableau(image)
    if a[y:b, x:d].std(axis=(0, 1)).max() < 8:
        raise ValueError("Je ne vois rien de précis ici. Entoure bien un monstre.")
    k = min(1.0, COTE / min(d - x, b - y))
    modele = _reduire(a[y:b, x:d], k)
    carte = _carte(_reduire(a, k), modele)
    mh, ml = modele.shape[:2]
    cx, cy = round(x * k), round(y * k)
    carte[max(0, cy - mh): cy + mh, max(0, cx - ml): cx + ml] = 0
    ailleurs = float(carte.max())
    if ailleurs > 0.9:
        raise ValueError("Il y a la même chose ailleurs à l'écran : je risquerais de tirer sur le décor. "
                         "Entoure un détail plus reconnaissable, ou cadre un seul monstre.")
    return Exemple(nom, image.crop((x, y, d, b)), h, round(max(SEUIL_MINI, (1 + ailleurs) / 2 - 0.1), 3),
                   bloque, ami)


@dataclass
class Reglage:
    zone: tuple = (0.0, 0.0, 1.0, 1.0)
    arme: str = ""      # touche qui sort l'arme, vide s'il l'a déjà en main
    exemples: list = None

    def __post_init__(self):
        self.exemples = self.exemples or []


def _dossier(jeu):
    return sessions.dossier_jeu(jeu) / "garde"


def charger(jeu):
    d = _dossier(jeu)
    try:
        r = json.loads((d / "reglage.json").read_text(encoding="utf8"))
        exemples = [Exemple(e["nom"], Image.open(d / e["image"]).convert("RGB"), e["hauteur"], e["seuil"],
                            e["bloque"], e.get("ami", False))
                    for e in r["exemples"]]
        return Reglage(tuple(r["zone"]), r["arme"], exemples)
    except (OSError, ValueError, KeyError, TypeError):
        return Reglage()


def sauver(jeu, reglage):
    d = _dossier(jeu)
    d.mkdir(parents=True, exist_ok=True)
    for vieux in d.glob("exemple_*.png"):
        vieux.unlink()
    liste = []
    for k, e in enumerate(reglage.exemples):
        e.image.save(d / f"exemple_{k}.png")
        liste.append({"nom": e.nom, "image": f"exemple_{k}.png", "hauteur": e.hauteur, "seuil": e.seuil,
                      "bloque": e.bloque, "ami": e.ami})
    (d / "reglage.json").write_text(json.dumps({"zone": reglage.zone, "arme": reglage.arme, "exemples": liste},
                                               ensure_ascii=False), encoding="utf8")


def pret(jeu):
    return any(not e.bloque and not e.ami for e in charger(jeu).exemples)


class Detecteur:
    def __init__(self, reglage):
        self.reglage, self.prets = reglage, None

    def _preparer(self, hauteur):
        """Exemples ramenés à la taille actuelle de la fenêtre, regroupés par facteur de réduction."""
        self.prets, self.hauteur = {}, hauteur
        for e in self.reglage.exemples:
            a = _tableau(e.image)
            taille = hauteur / e.hauteur
            k = min(1.0, COTE / (min(a.shape[:2]) * taille))
            k = max(kk for kk in (1.0, 0.75, 0.5, 0.375, 0.25, 0.1875, 0.125) if kk <= max(k, 0.125))
            m = _reduire(a, k * taille)
            self.prets.setdefault(k, []).extend((e, x) for x in (m, np.ascontiguousarray(m[:, ::-1])))

    def chercher(self, image, bloque=False, ignorer=()):
        """Le meilleur monstre de la zone : (nom, (x, y) en fractions de la fenêtre, ressemblance), ou None.

        bloque : cherche plutôt, dans tout l'écran, le signe « tir impossible ».
        ignorer : positions à éviter, en fractions de la fenêtre.
        """
        l, h = image.size
        if self.prets is None or self.hauteur != h:
            self._preparer(h)
        g, t, d, b = (0, 0, 1, 1) if bloque else self.reglage.zone
        x0, y0 = int(g * l), int(t * h)
        vue = _tableau(image.crop((x0, y0, max(int(d * l), x0 + 1), max(int(b * h), y0 + 1))))
        meilleur = None
        for k, modeles in self.prets.items():
            modeles = [(e, m) for e, m in modeles if e.bloque == bloque and not e.ami]
            if not modeles:
                continue
            petite = _reduire(vue, k) if k < 1 else vue
            for e, m in modeles:
                if m.shape[0] > petite.shape[0] or m.shape[1] > petite.shape[1]:
                    continue
                c = _carte(petite, m)
                for px, py in ignorer:
                    cx, cy = (px * l - x0) * k - m.shape[1] / 2, (py * h - y0) * k - m.shape[0] / 2
                    c[max(0, int(cy - m.shape[0])): max(0, int(cy + m.shape[0])),
                      max(0, int(cx - m.shape[1])): max(0, int(cx + m.shape[1]))] = -1
                j = int(c.argmax())
                note = float(c.flat[j]) - e.seuil
                if note >= 0 and (meilleur is None or note > meilleur[2]):
                    y, x = divmod(j, c.shape[1])
                    meilleur = (e.nom, ((x0 + (x + m.shape[1] / 2) / k) / l, (y0 + (y + m.shape[0] / 2) / k) / h), note)
        return meilleur


    def amis(self, image, point):
        """Les amis aux environs de ce point : [((x, y), (demi-largeur, demi-hauteur))], en fractions de la fenêtre."""
        l, h = image.size
        if self.prets is None or self.hauteur != h:
            self._preparer(h)
        r = []
        for k, modeles in self.prets.items():
            for e, m in modeles:
                if not e.ami:
                    continue
                ml, mh = m.shape[1] / k, m.shape[0] / k
                x0, y0 = max(0, int(point[0] * l - 2.5 * ml)), max(0, int(point[1] * h - 2.5 * mh))
                vue = _tableau(image.crop((x0, y0, min(l, int(point[0] * l + 2.5 * ml)), min(h, int(point[1] * h + 2.5 * mh)))))
                petite = _reduire(vue, k) if k < 1 else vue
                if m.shape[0] > petite.shape[0] or m.shape[1] > petite.shape[1]:
                    continue
                c = _carte(petite, m)
                while c.max() >= e.seuil and len(r) < 20:
                    y, x = divmod(int(c.argmax()), c.shape[1])
                    r.append((((x0 + (x + m.shape[1] / 2) / k) / l, (y0 + (y + m.shape[0] / 2) / k) / h), (ml / 2 / l, mh / 2 / h)))
                    c[max(0, y - m.shape[0] // 2): y + m.shape[0] // 2 + 1, max(0, x - m.shape[1] // 2): x + m.shape[1] // 2 + 1] = -1
        return r


class Garde:
    """Décide à chaque image : renvoie (touches, None, visée)."""

    def __init__(self, reglage):
        self.reglage, self.detecteur = reglage, Detecteur(reglage)
        self.vues = self.absent = 0
        self.sortie = 0         # images pendant lesquelles on tient encore la touche de l'arme
        self.en_alerte = False
        self.visee = None
        self.alertes = {}       # nom -> nombre de fois repéré
        self.temps = self.debut_tir = self.rafale = 0
        self.empeche = 0        # images d'affilée où le jeu dit que le tir est bloqué
        self.intouchables = []  # [(position, jusqu'à quand)]
        self.a_un_signe = any(e.bloque for e in reglage.exemples)
        self.a_des_amis = any(e.ami for e in reglage.exemples)
        self.amis = []          # [(position, vitesse, demi-taille, dernière fois vu)]
        self.retenu = 0         # images d'affilée où un ami est dans la ligne de mire
        self.epargnes = 0       # tirs retenus pour un ami

    def _ami_en_danger(self, image):
        """Un ami est-il là où je vais tirer, ou juste à côté ? Le temps que le clic parte, il aura bougé."""
        suivis = []
        for p, taille in self.detecteur.amis(image, self.visee):
            vitesse = (0.0, 0.0)
            for a in self.amis:
                q, v, _, vu = a
                dt = self.temps - vu
                if abs(q[0] + v[0] * dt - p[0]) < taille[0] and abs(q[1] + v[1] * dt - p[1]) < taille[1]:
                    vitesse = ((p[0] - q[0]) / max(dt, 1), (p[1] - q[1]) / max(dt, 1))
                    self.amis.remove(a)
                    break
            suivis.append((p, vitesse, taille, self.temps))
        # Un ami perdu de vue continue sans doute sur sa lancée, caché derrière la cible.
        self.amis = suivis + [a for a in self.amis if self.temps - a[3] <= SOUVENIR]
        x, y = self.visee
        # Où il est maintenant, et où il sera quand le clic partira.
        return any(abs(q[0] + v[0] * (self.temps - vu + d) - x) < 1.3 * t[0] and abs(q[1] + v[1] * (self.temps - vu + d) - y) < 1.3 * t[1]
                   for q, v, t, vu in self.amis for d in (0, 1))

    def decider(self, image, reprise=False):
        if reprise:
            self.vues, self.en_alerte, self.visee = 0, False, None
        self.temps += 1
        self.intouchables = [(p, fin) for p, fin in self.intouchables if fin > self.temps]
        trouve = self.detecteur.chercher(image, ignorer=[p for p, _ in self.intouchables])
        if trouve and self.visee and np.hypot(trouve[1][0] - self.visee[0], trouve[1][1] - self.visee[1]) > 0.1:
            self.debut_tir = self.empeche = 0  # nouvelle cible, donc nouveau clic
            self.rafale = RAFALE
        if trouve:
            self.vues, self.absent = self.vues + 1, 0
            self.visee = trouve[1]
            if self.vues >= CONFIRMER and not self.en_alerte:
                self.en_alerte, self.sortie = True, 3 if self.reglage.arme else 0
                self.alertes[trouve[0]] = self.alertes.get(trouve[0], 0) + 1
        else:
            self.vues, self.absent = 0, self.absent + 1
            if self.absent >= PATIENCE:
                self.en_alerte, self.visee, self.debut_tir, self.empeche = False, None, 0, 0
        if not self.en_alerte:
            return set(), None, None
        if self.sortie:
            self.sortie -= 1
            return {self.reglage.arme}, None, self.visee
        if not trouve:  # on ne tire pas dans le vide
            return set(), None, self.visee
        if self.a_des_amis and self._ami_en_danger(image):
            self.epargnes += not self.retenu
            self.retenu += 1
            self.rafale, self.debut_tir = RAFALE, 0     # il faudra un nouveau clic
            if self.retenu >= 8:        # il reste devant, ou c'est lui que je prends pour un monstre : cherchons ailleurs
                self.intouchables.append((self.visee, self.temps + 15))
                self.retenu = 0
            return set(), None, self.visee
        self.retenu = 0
        # On vise d'abord, puis on regarde si le jeu dit qu'un mur gêne.
        mur = self.a_un_signe and self.detecteur.chercher(image, bloque=True) is not None
        self.empeche = self.empeche + 1 if mur else 0
        self.debut_tir = self.debut_tir or self.temps
        if self.empeche >= 15 or self.temps - self.debut_tir > TIR_MAXI:
            self.intouchables.append((self.visee, self.temps + OUBLI))
            self.debut_tir = self.empeche = 0
            return set(), None, self.visee
        if mur or self.a_un_signe and self.temps - self.debut_tir < 3 or self.rafale >= RAFALE:
            self.rafale = 0
            return set(), None, self.visee
        self.rafale += 1
        return {"CLIC_G"}, None, self.visee
