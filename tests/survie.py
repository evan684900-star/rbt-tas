"""Un petit jeu de survie sans fenêtre, pour comparer vite des robots : monstres, munitions, potions et un coffre."""
import numpy as np

IPS, L = 15, 84
MONDE = 400         # largeur du monde, en pixels de l'image 84x84


class Survie:
    """Flèches : marcher. J : tirer. R : recharger. E tenu 2 s : potion. L : esquiver. B près du coffre : l'ouvrir, puis le fermer."""

    def __init__(self, graine=0):
        self.h = np.random.default_rng(graine)
        decor = np.kron(self.h.integers(30, 90, (14, MONDE // 6 + 1)), np.ones((6, 6)))[:L, :MONDE]
        self.decor = decor.astype(np.uint8)
        self.bilan = dict(tues=0, morts=0, coups=0, potions_perdues=0, recharges_inutiles=0, coffre=0, butin=0, tirs_vides=0)
        self.avant, self.t, self.plein_le = set(), 0, 0
        self.renaitre()

    def renaitre(self):
        self.x, self.sens, self.vie, self.muni, self.potions = MONDE / 2, 1, 1.0, 8, 4
        self.monstres, self.soin, self.occupe, self.intouchable, self.ouvert = [], 0, 0, 0, False

    @property
    def pres_du_coffre(self):
        return abs(self.x - 60) < 12

    def pas(self, touches):
        """Avance d'une image avec ces touches enfoncées."""
        neuves, self.avant = touches - self.avant, set(touches)
        self.t += 1
        b, h = self.bilan, self.h
        self.occupe, self.intouchable = max(0, self.occupe - 1), max(0, self.intouchable - 1)
        if "B" in neuves and (self.pres_du_coffre or self.ouvert):
            self.ouvert = not self.ouvert
            b["coffre"] += self.ouvert
            if self.ouvert and self.t >= self.plein_le:
                b["butin"] += 1
                self.potions, self.plein_le = min(6, self.potions + 2), self.t + 40 * IPS
        if self.ouvert:
            return          # le menu met le jeu en pause
        self.soin = self.soin + 1 if "E" in touches and self.potions and not self.occupe else 0
        if self.soin == 2 * IPS:
            b["potions_perdues"] += self.vie > 0.8
            self.vie, self.potions, self.soin, self.occupe = min(1.0, self.vie + 0.5), self.potions - 1, 0, 5
        if not self.soin and not self.occupe:
            d = ("DROITE" in touches) - ("GAUCHE" in touches)
            self.sens = d or self.sens
            self.x = float(np.clip(self.x + 2 * d, 10, MONDE - 10))
            if "R" in neuves:
                b["recharges_inutiles"] += self.muni > 5
                self.muni, self.occupe = 8, 12
            elif "J" in neuves:
                if self.muni:
                    self.muni -= 1
                    vises = [m for m in self.monstres if 0 < (m[0] - self.x) * self.sens < 34]
                    if vises:
                        self.monstres.remove(min(vises, key=lambda m: abs(m[0] - self.x)))
                        b["tues"] += 1
                else:
                    b["tirs_vides"] += 1
        if "L" in neuves:
            self.intouchable = max(self.intouchable, 12)
        if h.random() < 0.025 and len(self.monstres) < 4:
            self.monstres.append([self.x + h.choice([-1, 1]) * 45, h.uniform(0.7, 1.4)])
        for m in self.monstres:
            m[0] += np.sign(self.x - m[0]) * m[1]
            if abs(m[0] - self.x) < 4 and not self.intouchable:
                self.vie -= 0.14
                self.intouchable = 5
                b["coups"] += 1
        if self.vie <= 0:
            b["morts"] += 1
            self.renaitre()

    def image(self):
        g = int(np.clip(self.x - L / 2, 0, MONDE - L))
        im = self.decor[:, g: g + L].copy()

        def bloc(x, y, l, h, c):
            x = int(x - g)
            im[y: y + h, max(0, x - l // 2): max(0, x + l // 2)] = c
        bloc(60, 52, 12, 14, 200 if self.t >= self.plein_le else 130)
        for m in self.monstres:
            bloc(m[0], 54, 8, 12, 10)
        bloc(self.x, 50, 8, 16, 255 if not self.intouchable else 170)
        bloc(self.x + 5 * self.sens, 56, 4, 3, 255)
        if self.soin:
            bloc(self.x, 42, 2 + self.soin // 2, 3, 255)
        if self.ouvert:
            im[20:64, 14:70] = 220
        im[2:6, 3:3 + int(40 * self.vie)] = 230
        for k in range(self.muni):
            im[2:6, 80 - 4 * k: 82 - 4 * k] = 240
        return im

    def infos(self):
        return {"Ma vie": None if self.ouvert else float(self.vie), "Munitions": float(self.muni)}


class Joueur:
    """Un joueur correct, avec un temps de réaction et des raisons claires."""

    def __init__(self, jeu, graine=0):
        self.j, self.h, self.prevu, self.soigne, self.but, self.coups, self.dernier = jeu, np.random.default_rng(graine + 99), {}, 0, 1, 0, -99

    def prevoir(self, touche, bas, haut):
        self.prevu.setdefault(touche, self.j.t + self.h.integers(bas, haut))

    def jouer(self):
        j, h, t = self.j, self.h, set()
        if j.ouvert:
            self.prevoir("B", 10, 20)
        else:
            if j.bilan["coups"] > self.coups:
                self.coups = j.bilan["coups"]
                self.prevoir("L", 2, 5)
            if j.vie < 0.45 and j.potions and not self.soigne and "E" not in self.prevu:
                self.prevoir("E", 3, 12)
            if j.muni <= 1 and not j.occupe:
                self.prevoir("R", 2, 8)
            if j.pres_du_coffre and j.t >= j.plein_le and not self.soigne:
                self.prevoir("B", 2, 5)
            vises = [m for m in j.monstres if abs(m[0] - j.x) < 32]
            if vises and not self.soigne:
                m = min(vises, key=lambda m: abs(m[0] - j.x))
                self.but = 1 if m[0] > j.x else -1
                if self.but == j.sens and j.muni and j.t - self.dernier > 6:
                    self.prevoir("J", 1, 4)
            elif j.x < 30 or j.x > MONDE - 30:
                self.but = 1 if j.x < 30 else -1
            elif h.random() < 0.004:
                self.but = -self.but
            if not self.soigne:
                t.add("DROITE" if self.but > 0 else "GAUCHE")
        for n, quand in list(self.prevu.items()):
            if j.t >= quand or (j.ouvert and h.random() < 0.08):
                if n == "E":
                    self.soigne = 32
                    del self.prevu[n]
                    continue
                t.add(n)
                self.dernier = j.t if n == "J" else self.dernier
                if j.t >= quand + 2 or j.ouvert:
                    del self.prevu[n]
        if self.soigne:
            self.soigne -= 1
            t = {"E"}
        return t
