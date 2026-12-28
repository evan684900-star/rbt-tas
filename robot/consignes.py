"""Les consignes écrites par le joueur : « n'appuie jamais sur E », « si ma vie passe sous 30, recule ».

Le robot ne comprend pas le français : il reconnaît quelques tournures, une par ligne, et dit
clairement ce qu'il a compris ou non. Les consignes corrigent ses décisions pendant qu'il joue.
"""
import re
from dataclasses import dataclass

from . import infos, missions, sessions
from .objets import _simple
from .touches import TOUCHES, etiquette

EXEMPLES = """n'appuie jamais sur E
pas plus d'un E toutes les 10 secondes
appuie sur R toutes les 30 secondes
si ma vie passe sous 30, recule
si munitions = 0, appuie sur R"""

_NOMMEES = {
    "clic gauche": "CLIC_G", "clic droit": "CLIC_D", "fleche gauche": "GAUCHE", "fleche droite": "DROITE",
    "fleche du haut": "HAUT", "fleche haut": "HAUT", "fleche du bas": "BAS", "fleche bas": "BAS",
    "barre d'espace": "ESPACE", "espace": "ESPACE", "entree": "ENTREE", "maj": "MAJ", "shift": "MAJ", "ctrl": "CTRL",
    "control": "CTRL", "tab": "TAB",
}
_APPUI = 3            # images pendant lesquelles une touche demandée reste enfoncée
_ENTRE_APPUIS = 1.0   # secondes entre deux appuis tant que la condition dure
_DUREE = r"(\d+(?:[.,]\d+)?)\s*(secondes?|sec|s|minutes?|min|mn)\b"
_POURQUOI = re.compile(r"\s*[,;:(]?\s*\b(?:parce qu|car\b|puisqu|sinon\b|comme ca\b|pour (?:pas|ne|eviter|que)\b|afin\b).*$")


@dataclass
class Regle:
    genre: str                # interdire, espacer, repeter ou si
    touche: str = None
    delai: float = 0.0
    info: str = None          # nom de la zone surveillée
    signe: str = "<"
    seuil: float = 0.0
    action: str = None        # touche, reculer ou arreter
    barre: bool = False       # une barre se lit en pour cent

    def __str__(self):
        t = etiquette(self.touche) if self.touche else ""
        if self.genre == "interdire":
            return f"Je n'utiliserai jamais {t}."
        if self.genre == "espacer":
            return f"{t} : pas plus d'une fois toutes les {self.delai:g} secondes."
        if self.genre == "repeter":
            return f"J'appuierai sur {t} toutes les {self.delai:g} secondes."
        quoi = {"touche": f"j'appuie sur {t}", "reculer": "je pars dans l'autre sens", "arreter": "je m'arrête"}[self.action]
        sens = {"<": "sous", ">": "au-dessus de", "=": "à"}[self.signe]
        return f"Si « {self.info} » est {sens} {self.seuil:g}{' %' if self.barre else ''}, {quoi}."


def _touche(t):
    """La touche nommée dans ce bout de phrase, ou None."""
    for nom, cle in _NOMMEES.items():
        if re.search(rf"\b{re.escape(nom)}\b", t):
            return cle
    if re.search(r"\b(?:ne )?(?:clique|cliquer|tire|tirer)\b", t):
        return "CLIC_G"
    if re.search(r"\bsaut(?:e|er)\b", t):
        return "ESPACE"
    # Une lettre seule n'est une touche qu'après un mot qui l'annonce : « il y a » ne parle pas de la touche A.
    m = re.search(r"\b(?:sur|touche|jamais|avec|pas de|plus de|plus d'un|un|le|la|du)\s+[\"'«]?\s*([a-z0-9])\b(?!')", t)
    return m[1].upper() if m and m[1].upper() in TOUCHES else None


def _delai(t):
    m = re.search(rf"tou(?:te)?s les {_DUREE}", t)
    return float(m[1].replace(",", ".")) * (60 if m[2].startswith("m") else 1) if m else None


def _condition(t, zones):
    """« ma vie passe sous 30 » -> les champs de la règle, ou un texte qui explique le problème."""
    m = re.search(r"(-?\d+(?:[.,]\d+)?)\s*%?\s*$", t)
    if not m:
        return "Il me faut un nombre : « si ma vie passe sous 30, recule »."
    debut = t[:m.start()]
    if re.search(r"<|\bsous\b|en dessous|moins de|inferieur", debut):
        signe = "<"
    elif re.search(r">|depasse|au-dessus|au dessus|plus de|superieur", debut):
        signe = ">"
    elif re.search(r"=|\b(?:est a|vaut|arrive a|tombe a|egal)\b", debut):
        signe = "="
    else:
        return "Dis-moi « sous », « au-dessus de » ou « est à »."
    trouvee = max((z for z in zones if re.search(rf"\b{re.escape(_simple(z.nom))}\b", debut)), key=lambda z: len(z.nom), default=None)
    if trouvee is None and re.search(r"\bvie\b", debut):
        trouvee = next((z for z in zones if z.role == "vie"), None)
    if trouvee is None:
        connues = ", ".join(z.nom for z in zones)
        return ("Je ne surveille pas cette info. " + (f"Je connais : {connues}." if connues else
                "Montre-la-moi d'abord avec « Montrer des infos à l'écran »."))
    return {"info": trouvee.nom, "signe": signe, "seuil": float(m[1].replace(",", ".")), "barre": trouvee.type == "barre"}


def comprendre(ligne, zones=()):
    """Une ligne écrite par le joueur : renvoie une Regle, ou un texte qui dit ce qui coince."""
    t = _simple(ligne).replace("’", "'").strip(" .!-•*")
    t = _POURQUOI.sub("", t).strip(" ,.!")
    m = re.match(r"(?:si|quand|des que|lorsque)\s+(.+?)\s*(?:,|\balors\b)\s*(.+)$", t)
    if m:
        c = _condition(m[1].strip(" ,"), zones)
        if isinstance(c, str):
            return c
        if re.search(r"\b(?:ne|n'|pas|jamais)", m[2]):
            return "Je ne sais pas encore interdire une touche seulement dans certains cas."
        if re.search(r"\b(?:recule|recules|fuis|fuit|enfuis|demi-tour)\b", m[2]):
            return Regle("si", action="reculer", **c)
        if re.search(r"\b(?:arrete|arretes|stop|stoppe)\b", m[2]):
            return Regle("si", action="arreter", **c)
        touche = _touche(m[2])
        return Regle("si", touche, action="touche", **c) if touche else "Je n'ai pas compris quoi faire : cite une touche, « recule » ou « arrête-toi »."
    if re.match(r"(?:si|quand|des que|lorsque)\b", t):
        return "Mets une virgule entre la condition et ce que je dois faire."
    touche, delai = _touche(t), _delai(t)
    if touche is None:
        return "Je n'ai pas compris. Cite une touche, ou regarde les exemples."
    if delai:
        limite = re.search(r"\b(?:pas plus|max|maximum|au plus|jamais plus|ne|n')", t)
        return Regle("espacer" if limite else "repeter", touche, delai)
    if re.search(r"\bjamais\b|\bpas\b|\binterdi", t):
        return Regle("interdire", touche)
    return f"Précise : « jamais {etiquette(touche)} », ou « appuie sur {etiquette(touche)} toutes les 30 secondes »."


def lire(texte, zones=()):
    """[(ligne, Regle ou explication)]"""
    return [(l.strip(), comprendre(l, zones)) for l in texte.splitlines() if l.strip()]


def _fichier(jeu):
    return sessions.dossier_jeu(jeu) / "consignes.txt"


def charger(jeu):
    try:
        return _fichier(jeu).read_text(encoding="utf8")
    except OSError:
        return ""


def sauver(jeu, texte):
    f = _fichier(jeu)
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(texte, encoding="utf8")


class Consignes:
    """Corrige les touches choisies par le robot. `arret` se remplit s'il doit s'arrêter."""

    def __init__(self, regles, marche=("Q", "D")):
        self.paires = [marche, ("GAUCHE", "DROITE")]
        self.regles, self.arret = [r for r in regles if isinstance(r, Regle)], None
        self.dernier = {}       # numéro de règle -> moment du dernier appui
        self.en_cours = {}      # numéro de règle -> images d'appui restantes
        self.fuite = None       # touche tenue pour s'éloigner
        self.sens = None        # dernière touche gauche ou droite du robot
        self.avant, self.debut = set(), None

    @classmethod
    def du_jeu(cls, jeu, taille=(1920, 1080)):
        return cls([r for _, r in lire(charger(jeu), infos.a_surveiller(jeu, taille))], missions.touches_marche(jeu))

    @staticmethod
    def _vraie(r, lues):
        v = lues.get(r.info)
        if v is None:           # info cachée ou illisible : dans le doute, on ne fait rien
            return False
        v = v * 100 if r.barre else v
        return v < r.seuil if r.signe == "<" else v > r.seuil if r.signe == ">" else abs(v - r.seuil) < 0.01

    def _appuyer(self, k, touche, maintenant, delai):
        """Un appui bref toutes les `delai` secondes."""
        if self.en_cours.get(k):
            self.en_cours[k] -= 1
            return {touche}
        if maintenant - self.dernier.get(k, -1e9) >= delai:
            self.dernier[k], self.en_cours[k] = maintenant, _APPUI - 1
            return {touche}
        return set()

    def appliquer(self, touches, lues, maintenant):
        touches = set(touches)
        self.debut = maintenant if self.debut is None else self.debut
        for g, d in self.paires:
            if (g in touches) != (d in touches):
                self.sens = (g, d) if g in touches else (d, g)
        ajouts, fuite = set(), None
        for k, r in enumerate(self.regles):
            if r.genre == "repeter":
                self.dernier.setdefault(k, self.debut)
                ajouts |= self._appuyer(k, r.touche, maintenant, r.delai)
            elif r.genre == "si" and self._vraie(r, lues):
                if r.action == "arreter":
                    self.arret = str(r)
                elif r.action == "reculer":
                    fuite = fuite or self.fuite or (self.sens and self.sens[1])
                else:
                    ajouts |= self._appuyer(k, r.touche, maintenant, _ENTRE_APPUIS)
        self.fuite = fuite      # on garde le même sens tant que ça dure
        if fuite:
            touches -= {t for p in self.paires if fuite in p for t in p}
            touches.add(fuite)
        touches |= ajouts
        for k, r in enumerate(self.regles):  # les interdits passent en dernier : ils gagnent toujours
            if r.genre == "interdire":
                touches.discard(r.touche)
            elif r.genre == "espacer" and r.touche in touches:
                if r.touche not in self.avant:
                    if maintenant - self.dernier.get(k, -1e9) < r.delai:
                        touches.discard(r.touche)
                    else:
                        self.dernier[k] = maintenant
        self.avant = set(touches)
        return touches
