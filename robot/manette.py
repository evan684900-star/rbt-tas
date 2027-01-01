"""La manette du joueur, traduite en touches du clavier.

Le robot joue au clavier et à la souris. Il apprend donc d'une partie à la manette à condition de savoir
quelle touche fait la même chose que chaque bouton : c'est la « traduction », réglée une fois par jeu.
Windows ne montre ainsi que les manettes de type Xbox (XInput).
"""
import json
import sys
import time

from . import experts, sessions
from .touches import NOMS

BOUTONS = {"HAUT": 0x1, "BAS": 0x2, "GAUCHE": 0x4, "DROITE": 0x8, "START": 0x10, "SELECT": 0x20, "L3": 0x40, "R3": 0x80,
           "LB": 0x100, "RB": 0x200, "A": 0x1000, "B": 0x2000, "X": 0x4000, "Y": 0x8000}
# nom interne: (étiquette, touche proposée)
COMMANDES = {
    "STICK_HAUT": ("Stick gauche ↑", "Z"), "STICK_BAS": ("Stick gauche ↓", "S"),
    "STICK_GAUCHE": ("Stick gauche ←", "Q"), "STICK_DROITE": ("Stick gauche →", "D"),
    "STICK_FOND": ("Stick à fond ← →", None),
    "HAUT": ("Croix ↑", "HAUT"), "BAS": ("Croix ↓", "BAS"), "GAUCHE": ("Croix ←", "GAUCHE"), "DROITE": ("Croix →", "DROITE"),
    "A": ("A", "ESPACE"), "B": ("B", "CTRL"), "X": ("X", "E"), "Y": ("Y", "R"),
    "LB": ("LB", None), "RB": ("RB", None), "LT": ("LT (gâchette)", "CLIC_D"), "RT": ("RT (gâchette)", "CLIC_G"),
    "L3": ("Clic du stick gauche", "MAJ"), "R3": ("Clic du stick droit", None), "SELECT": ("Select", "TAB"), "START": ("Start", None),
}
STICK = 0.4      # part de la course à partir de laquelle le stick compte
STICK_Y = 0.55   # vers le haut ou le bas il en faut plus : en courant, le pouce dévie toujours un peu
A_FOND = 0.88    # beaucoup de jeux font courir quand le stick est poussé à fond
GACHETTE = 0.3
CHERCHER = 2.0   # secondes entre deux recherches : interroger une prise vide est lent


def commandes(boutons, gauche, droite, x, y):
    """Les commandes tenues, d'après l'état brut de la manette (gâchettes de 0 à 255, stick de -32768 à 32767)."""
    tenues = {n for n, b in BOUTONS.items() if boutons & b}
    seuil, seuil_y = STICK * 32767, STICK_Y * 32767
    for nom, oui in (("LT", gauche > GACHETTE * 255), ("RT", droite > GACHETTE * 255), ("STICK_GAUCHE", x < -seuil),
                     ("STICK_DROITE", x > seuil), ("STICK_BAS", y < -seuil_y), ("STICK_HAUT", y > seuil_y), ("STICK_FOND", abs(x) > A_FOND * 32767)):
        if oui:
            tenues.add(nom)
    return tenues


class Manette:
    def __init__(self):
        self._lire = self._ouvrir() if sys.platform == "win32" else lambda k: None
        self.prise, self.prochaine = None, 0.0

    @staticmethod
    def _ouvrir():
        import ctypes
        from ctypes import wintypes as w

        class Pad(ctypes.Structure):
            _fields_ = [("boutons", w.WORD), ("gauche", ctypes.c_ubyte), ("droite", ctypes.c_ubyte), ("x", ctypes.c_short),
                        ("y", ctypes.c_short), ("x2", ctypes.c_short), ("y2", ctypes.c_short)]

        class Etat(ctypes.Structure):
            _fields_ = [("paquet", w.DWORD), ("pad", Pad)]

        for nom in ("xinput1_4", "xinput9_1_0", "xinput1_3"):
            try:
                f = ctypes.WinDLL(nom).XInputGetState
            except (OSError, AttributeError):
                continue
            f.argtypes, f.restype = [w.DWORD, ctypes.POINTER(Etat)], w.DWORD

            def lire(k):
                e = Etat()
                return None if f(k, ctypes.byref(e)) else (e.pad.boutons, e.pad.gauche, e.pad.droite, e.pad.x, e.pad.y)
            return lire
        return lambda k: None

    def tenues(self):
        """Les commandes tenues, ou None si aucune manette n'est branchée."""
        if self.prise is None:
            if time.monotonic() < self.prochaine:
                return None
            self.prochaine = time.monotonic() + CHERCHER
            self.prise = next((k for k in range(4) if self._lire(k) is not None), None)
        etat = None if self.prise is None else self._lire(self.prise)
        if etat is None:
            self.prise = None
            return None
        return commandes(*etat)


def _fichier(jeu):
    return sessions.dossier_jeu(jeu) / "manette.json"


def charger(jeu):
    """{commande: touche ou None}"""
    traduction = {n: t for n, (_, t) in COMMANDES.items()} | experts.manette(jeu)
    try:
        lu = json.loads(_fichier(jeu).read_text(encoding="utf8"))
        traduction.update({n: t for n, t in lu.items() if n in COMMANDES and (t is None or t in NOMS)})
    except (OSError, ValueError, AttributeError):
        pass
    return traduction


def sauver(jeu, traduction):
    f = _fichier(jeu)
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(json.dumps(traduction, ensure_ascii=False, indent=1), encoding="utf8")


def traduire(tenues, traduction):
    return {traduction[n] for n in tenues or () if traduction.get(n)}
