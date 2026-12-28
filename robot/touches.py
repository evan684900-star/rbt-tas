"""Les touches suivies par le robot : nom interne, code Windows, nom X11, étiquette."""

TOUCHE_ARRET = "F8"
TOUCHE_REPRISE = "F9"
TOUCHE_OUPS = "F2"

_SPECIALES = {
    "GAUCHE": (0x25, "Left", "←"),
    "HAUT": (0x26, "Up", "↑"),
    "DROITE": (0x27, "Right", "→"),
    "BAS": (0x28, "Down", "↓"),
    "ESPACE": (0x20, "space", "Espace"),
    "ENTREE": (0x0D, "Return", "Entrée"),
    "MAJ": (0xA0, "Shift_L", "Maj"),
    "CTRL": (0xA2, "Control_L", "Ctrl"),
    "TAB": (0x09, "Tab", "Tab"),
    "CLIC_G": (0x01, None, "Clic gauche"),
    "CLIC_D": (0x02, None, "Clic droit"),
}

TOUCHES = dict(_SPECIALES)
for _c in "ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789":
    TOUCHES[_c] = (ord(_c), _c.lower(), _c)

NOMS = list(TOUCHES)
CLICS = {"CLIC_G", "CLIC_D"}
FLECHES = {"GAUCHE", "HAUT", "DROITE", "BAS"}

# Appuyer sur les deux à la fois n'a pas de sens : on garde la plus probable.
OPPOSEES = [("GAUCHE", "DROITE"), ("HAUT", "BAS"), ("Q", "D"), ("A", "D"), ("Z", "S"), ("W", "S")]


def etiquette(nom):
    return TOUCHES[nom][2] if nom in TOUCHES else nom
