"""Les consignes écrites par le joueur : « n'appuie jamais sur E », « si ma vie passe sous 30, recule ».

Le robot ne comprend pas le français : il reconnaît quelques tournures, une par ligne, et dit
clairement ce qu'il a compris ou non. Les consignes corrigent ses décisions pendant qu'il joue.
"""
import difflib
import re
from dataclasses import dataclass, replace

import numpy as np

from . import carte, ecrit, experts, infos, missions, sessions, souvenirs
from .objets import _simple
from .touches import CLICS, TOUCHES, etiquette

EXEMPLES = """n'appuie jamais sur E
pas plus d'un E toutes les 10 secondes
appuie sur R toutes les 30 secondes
si ma vie passe sous 30, recule
si munitions = 0, appuie sur R
quand je prends un coup, saute
soigner = H
soigne-toi quand tu es blessé
quand tu vois "Game Over", appuie sur Entrée
quand tu vois "Continuer", clique dessus"""
EXEMPLES_ACTIONS = """attaque sans arrêt
soigne-toi quand tu es blessé
quand je prends un coup, esquive
si je suis presque mort, recule et n'attaque pas
n'utilise jamais la griffe
va à droite et attaque souvent
quand tu vois "Appuie sur une touche", appuie sur Entrée
joue pendant 10 minutes"""

_NOMMEES = {
    "clic gauche": "CLIC_G", "clic droit": "CLIC_D", "fleche gauche": "GAUCHE", "fleche droite": "DROITE",
    "fleche du haut": "HAUT", "fleche haut": "HAUT", "fleche du bas": "BAS", "fleche bas": "BAS",
    "barre d'espace": "ESPACE", "espace": "ESPACE", "entree": "ENTREE", "maj": "MAJ", "shift": "MAJ", "ctrl": "CTRL",
    "control": "CTRL", "tab": "TAB",
}
_SI = r"(?:si|quand|des que|lorsque|tant que)"
_VERBES = [(r"\b(?:clique|cliquer|tire|tirer|tires)\b", "CLIC_G"), (r"\bsaut(?:e|er|es)\b", "ESPACE")]
_SANS_ARRET = 0.5
_FREQUENCES = [(r"tout le temps|sans arret|en permanence|en boucle|non.?stop|en continu|le plus possible|\btoujours\b", _SANS_ARRET),
               (r"\bsouvent\b", 3.0), (r"de temps en temps|\bparfois\b", 10.0)]
# État de la barre de vie dit avec des mots : (motif, signe, seuil en %)
_CONTRAIRE = {"<": ">", ">": "<"}
_ETATS = [(r"\b(?:suis|es|est) touche\b|^touche$|\bprend\w* cher\b|\bvie descend$|\bme fai[st] (?:\w+ )?(?:defoncer|eclater|demonter|taper|toucher|frapper|attaquer|tabasser)\b", "coup", 0.0),
          (r"\b(?:je|tu) (?:meurs?|creve)\b|\b(?:suis|es) (?:pas )?(?:mort|ko)\b|\bvie est (?:pas )?vide\b", "<", 2.0),
          (r"\bvie .*(?:presque|bientot|quasi\w*) vide|dans le rouge|\bcritique\b|mal en point|\blow\b", "<", 25.0),
          (r"presque pleine|\bvie (?:est )?(?:pas )?(?:tres |bien )?haute\b|\bvie est ok\b|\bvais (?:pas )?bien\b", ">", 70.0),
          (r"m'attaque|\b(?:touch|frapp|tap|attaqu)er\b|(?:pren[ds]*|pris|recu|recoi[st]|subi[st]*|perd[s]*)\b.*\b(?:coups?|degats?|vie|pv|hp)\b|\bvie (?:baisse|diminue)\b|\b(?:me |m'|te |t')(?:\w+ )?(?:touche|frappe|tape|attaque|tire dessus)\b", "coup", 0.0),
          (r"presque (?:plus de vie|mort)|va(?:is|s)? mourir|pres de mourir|en train de mourir", "<", 20.0),
          (r"a moitie|moitie de", "<", 50.0),
          (r"peu de vie|plus beaucoup de vie|vie (?:(?:n'|ne )?(?:est|soit|devient) )?(?:pas )?(?:tres |trop |vraiment )?(?:bas|faible)|manque de vie", "<", 30.0),
          (r"\bplus (?:du tout )?de vie", "<", 10.0),
          (r"\bbless|\b(?:ai|as) mal$", "<", 60.0), (r"pleine? (?:de )?vie|vie (?:(?:n'|ne )?(?:est|soit|redevient|devient) )?(?:pas )?(?:pleine|au max)|toute (?:ma|ta|sa) vie|pleine forme", ">", 90.0)]
_NOMBRES = {"une": 1, "un": 1, "deux": 2, "trois": 3, "quatre": 4, "cinq": 5, "six": 6, "dix": 10, "quinze": 15, "vingt": 20,
            "trente": 30, "quarante": 40, "cinquante": 50, "soixante": 60}
_ORDRES = (r"(?:il )?(?:ne )?faut|pas d|sans\b|surtout|plus d|tu\b|evite|jamais|interdi|(?:tu )?(?:te |t')?(?:soigne|enfui|arrete)|recule|fuis|fuit|enfuis|arrete|stop|appuie|utilise|clique|tire\b|saute|va\b|reste\b|ne\b|n'|bouge|soigne|esquive|attaque|fai[ts]\b|demi-tour|avance|appuye")
_RACCOURCIS = [(r"\b(?:re)?laches? (?=(?:la touche |le |la )?(?:maj|shift|ctrl|control|espace|clic|[a-z0-9])\b)", "n'utilise pas "),
               (r"\b(recules?|fuis|avances?|attaques?|sautes?) (?=\d+(?:[.,]\d+)? ?(?:secondes?|sec|s)\b)", r"\1 pendant "),
               (r"^(?:(?:genre|bah|ben|bon|nan|non|ok|alors|mais|et|donc|puis|surtout),? )+(?=\w)", ""), (r"\bvie elle\b", "vie"),
               (r"\bt(?:em)?ps? en t(?:em)?ps?\b", "temps en temps"), (r"\bjamai\b", "jamais"), (r"\bar+et+e(s?)\b", r"arrete\1"),
               (r"\bdemi[- ]tour\b", "demi-tour"), (r"\bta (?=peu|plus|presque|moins|\d)", "t'as "),
               (r"\bj(?:me|m')\s?", "je me "), (r"\b(?:a )?chaque fois qu", "quand qu"), (r"\bquand que? ?'?", "quand "),
               (r"\bs'il", "si il"), (r"\b(lorsqu|des qu|tant qu)'", r"\1e "), (r"\bbcp\b", "beaucoup"), (r"\bsi jamais\b", "si"),
               # « n'arrête pas de », « n'oublie pas de » : deux négations qui veulent dire oui
               (r"\b(?:ne |n')?(?:t')?arretes? (?:pas|jamais) (?:de |d')(.+)", r"\1 sans arret"), (r"\b(?:ne |n')?oublies? (?:pas|jamais) (?:de |d')", ""),
               (r"\btt?(?:es|s)? (?=les\b)", "toutes "), (r"\ba+t+a[kc]+(?:es?|er)?\b", "attaque"), (r"\b(?:kan|qd|kand)\b", "quand"), (r"\btlt\b|\btt? le tps\b", "tout le temps"),
               (r"\bfull (?:vie|life|hp|pv)\b", "pleine vie"), (r"\b(?:casse|barre|tire|taille)[- ]toi\b", "fuis"), (r"\bh ?24\b|\bnon[- ]stop\b|\ba fond\b|\bcomme un (?:malade|fou|ouf)\b|\bsans (?:cesse|pause|s'arreter|t'arreter)\b|\ben (?:continu|boucle)\b", "sans arret"),
               (r"^(?:faut |il faut )?spam+(?:e[rs]?)?\b(.*)$", r"sans arret appuie sur\1"), (r"\b(?:pv|hp|points? de vie)\b", "vie"), (r"\bon m[' ]?(attaque|frappe|tape|touche|tire)\b", r"on me \1"), (r"([<>]) ?=|= ?([<>])(?= ?\d)", r"\1\2"),
               (r"^(?:au bout de|apres|dans) (\d+ ?\w+),? (?:tu )?(?:t')?(arrete\b.*)$", r"\2 apres \1"),
               (r"\b((?:en )?dessous|inferieure?|(?:au[- ])?dessus|superieure?) ou egale? (?:a|de)\b", r"\1 de"),
               (r"\btj(?:r|rs|s)\b", "toujours"), (r"\bjms\b", "jamais"), (r"\b(?:une )?demi[- ]heure\b", "30 minutes"),
               (r"\bune heure\b", "1 heure"), (r"\b(\d+) ?h\b(?! ?\d)", r"\1 heure")]
_CONNUS = {"appuye", "appuyer", "demande", "enfonce", "enfoncee", "maintiens", "maintenir", "message", "affiche", "disparait", "apparait", "bloque", "coince", "mourir", "evites", "droit", "sautes", "recules", "attaques", "esquives", "touches", "toute", "tombe", "passes", "interdit", "vitesse", "attaque", "attaquer", "esquive", "esquiver", "saute", "sauter", "recule", "reculer", "soigne", "soigner", "griffe", "vision",
           "interagis", "interagir", "toutes", "jamais", "appuie", "utilise", "arrete", "secondes", "seconde", "minutes", "minute",
           "droite", "gauche", "quand", "passe", "presque", "blesse", "munitions", "monstres", "temps", "arret", "souvent", "pendant",
           "clique", "touche", "suspens", "immobile", "pieges", "explore", "bouge", "bouges", "bouger", "jouer", "avance", "lorsque",
           "alors", "toujours", "parfois", "niveau", "coups", "apres", "encore", "sinon", "parce", "prends", "prend", "perds",
           "fleche", "parer", "parle", "course", "courir", "marche", "depasse", "dessus", "dessous", "plein", "pleine", "moitie"}
_IMMOBILE = {"Q", "D", "A", "Z", "S", "W", "GAUCHE", "DROITE", "HAUT", "BAS", "ESPACE", "MAJ"}
_ENTRE_SOINS = 5.0    # secondes entre deux actions à tenir
_APRES_COUP = 1.0     # secondes pendant lesquelles un coup reçu compte
_APPUI = 3            # images pendant lesquelles une touche demandée reste enfoncée
_FOIS = 0.4           # secondes pour un appui et son relâchement, quand il en faut plusieurs
_FRAICHE = 8.0        # secondes pendant lesquelles une lecture de l'écran reste valable
_DISPARU = 2.5        # secondes sans voir un texte avant de le croire parti : une lecture peut le rater
_PIECE = 0.8             # ressemblance au-delà de laquelle c'est la même pièce
_VOISIN = 0.45           # écart de forme en dessous duquel un écran inconnu est de la même famille qu'un écran expliqué
_BOUTON = 0.6            # ressemblance du bouton montré par le joueur
_LASSE = 20.0            # secondes au même endroit avant de ne plus croire à la réponse du joueur
_COINCE = 1.5         # secondes à marcher sans que l'image change
_ENTRE_APPUIS = 1.0   # secondes entre deux appuis tant que la condition dure
_DUREE = r"(\d+(?:[.,]\d+)?)\s*(secondes?|sec|s|minutes?|min|mn)\b"
_POURQUOI = re.compile(r"\s*[,;:(]?\s*\b(?:parce qu|car\b|puisqu|sinon\b|comme ca\b|pour (?:pas|ne|eviter|que)\b|afin\b).*$")


@dataclass
class Regle:
    genre: str                # interdire, espacer, repeter, tenir, aller, immobile, obeir, duree, definir ou si
    touche: str = None
    delai: float = 0.0
    info: str = None          # nom de la zone surveillée, ou texte à voir, ou touche du geste
    signe: str = "<"          # < > =, coup, calme (pas de coup), texte, absent (texte parti), geste, bloque ou lieu
    seuil: float = 0.0
    action: str = None        # touche, interdire, seulement, que, aller, immobile, attendre, reculer, cliquer ou arreter
    barre: bool = False       # une barre se lit en pour cent
    sens: int = 0             # 1 vers la droite, -1 vers la gauche
    tenir: float = 0.0        # secondes à garder la touche enfoncée, sans bouger
    avec: tuple = ()          # autres conditions, toutes nécessaires : (info, signe, seuil, barre)
    depuis: float = 0.0       # secondes pendant lesquelles la condition doit rester vraie avant d'agir
    cible: str = None         # texte sur lequel cliquer
    point: tuple = None       # où cliquer, en fractions de la fenêtre
    fois: int = 1             # appuis à la suite
    pendant: float = 0.0      # secondes que dure l'action une fois lancée
    maintenir: bool = False   # la touche reste enfoncée tant que c'est vrai

    @property
    def conditions(self):
        return ((self.info, self.signe, self.seuil, self.barre), *self.avec) if self.genre == "si" else ()

    @property
    def lit(self):
        """Vrai s'il faut lire le texte de l'écran pour suivre cette règle."""
        return self.genre == "obeir" or self.cible is not None or any(c[1] in ("texte", "absent") for c in self.conditions)

    def __str__(self):
        t = _nom(self.touche) if self.touche else ""
        cote = "la droite" if self.sens > 0 else "la gauche"
        tenue = f" et je le garde enfoncé {self.tenir:g} s sans bouger" if self.tenir else ""
        tenue += f" {self.fois} fois de suite" if self.fois > 1 else ""
        duree = f" pendant {self.pendant:g} s" if self.pendant else ""
        if self.genre == "definir":
            return f"Quand tu écris « {self.info} », c'est {t}."
        if self.genre == "duree":
            return f"Je m'arrêterai après {self.delai / 60:g} min." if self.delai >= 60 else f"Je m'arrêterai après {self.delai:g} s."
        if self.genre == "tenir":
            return f"Je garderai toujours {t} enfoncé."
        if self.genre == "immobile":
            return "Je ne me déplacerai jamais."
        if self.genre == "obeir":
            return "Quand le jeu écrit « Appuie sur… », j'appuierai sur la touche demandée."
        if self.genre == "aller":
            return f"J'irai toujours vers {cote}, même si ça me bloque."
        if self.genre == "interdire" and self.sens:
            return f"Je n'irai jamais vers {cote}."
        if self.genre == "interdire":
            return f"Je n'utiliserai jamais {t}."
        if self.genre == "espacer":
            return f"{t} : pas plus d'une fois toutes les {self.delai:g} secondes."
        if self.genre == "repeter" and self.sens:
            return f"J'irai vers {cote}{duree} toutes les {self.delai:g} secondes."
        if self.genre == "repeter":
            return f"J'appuierai sur {t}{tenue}{duree} toutes les {self.delai:g} secondes."
        rythme = f" toutes les {self.delai:g} secondes" if self.delai else ""
        garde = f"je garde {t} enfoncé{duree}" if self.maintenir or self.pendant else f"j'appuie sur {t}{tenue}{rythme}"
        quoi = {"touche": garde, "interdire": f"je ne vais pas vers {cote}" if self.sens else f"je n'utilise pas {t}", "immobile": "je ne bouge plus",
                "seulement": f"j'appuie sur {t}{tenue}, et jamais autrement", "que": f"j'ai le droit d'utiliser {t}, et jamais autrement",
                "aller": f"je vais vers {cote}", "reculer": "je pars dans l'autre sens", "attendre": "je lâche tout et j'attends", "arreter": "je m'arrête",
                "cliquer": "je clique là où tu m'as montré" if self.point else f"je clique sur « {self.cible} »"}[self.action] + (duree if self.action != "touche" else "")
        si = " et ".join(_dire(*c) for c in self.conditions) + (f" depuis {self.depuis:g} s" if self.depuis else "")
        return f"{si[0].upper()}{si[1:]}, {quoi}."


def _nom(touche):
    return " + ".join(etiquette(t) for t in touche.split("+"))


def _dire(info, signe, seuil, barre):
    """Une condition en français."""
    if signe in ("<", ">", "="):
        return f"si « {info} » est {({'<': 'sous', '>': 'au-dessus de', '=': 'à'})[signe]} {seuil:g}{' %' if barre else ''}"
    return {"coup": f"quand « {info} » vient de baisser", "calme": f"quand « {info} » ne vient pas de baisser",
            "texte": f"quand je lis « {info} » à l'écran", "absent": f"quand « {info} » n'est pas écrit à l'écran",
            "geste": f"quand j'appuie sur {_nom(info or '')}", "bloque": "quand j'avance sans que rien ne bouge",
            "lieu": "quand je revois cet endroit"}[signe]


def _touche_citee(t):
    """La touche nommée dans ce bout de phrase, ou None. « maj + E » donne « MAJ+E »."""
    t = re.sub(r"(?<!la )\btouches? a (?=rien\b|la\b|le\b|l'|une?\b|[mt](?:on|a)\b)", "", t)     # « ne touche à rien » ne parle pas de la touche A
    m = _COMBINAISON.search(t)
    if m:
        autre = m[2] if len(m[2]) > 1 else m[2].upper()
        autre = "CLIC_D" if "droit" in autre else "CLIC_G" if autre.startswith("cli") else "ESPACE" if autre == "espace" else autre
        return ("CTRL" if m[1].startswith("c") else "MAJ") + "+" + autre
    m = re.search(r"\b(?:sur|touche) (?:la |le |touche |fleche )*(haut|bas|gauche|droite)\b", t)
    if m and "cliqu" not in t:
        return m[1].upper()
    for nom, cle in _NOMMEES.items():
        if re.search(rf"\b{re.escape(nom)}\b", t):
            return cle
    if re.search(r"\bcli(?:c|qu\w+)\b.*\bdroit\b", t):
        return "CLIC_D"
    m = re.search(r"\bpas\s+([b-xz0-9])\b(?!')", t) or re.match(r"([a-z0-9]) (?=tou|souvent|parfois|de temps|sans arret|\d+ fois|interdit|jamais)", t)
    if m:
        return m[1].upper()
    # Une lettre seule n'est une touche qu'après un mot qui l'annonce : « il y a » ne parle pas de la touche A.
    m = re.search(r"\b(?:sur|touche|jamais|jamais au|avec|maintiens|maintenir|garde|laisse|enfonce|pas de|plus de|plus d'un|un|le|la|du|(?:plus|moins) de \d+)\s+[\"'«]?\s*([a-z]|[0-9](?! ?(?:fois|[a-z]\b)))\b(?!')", t)
    return m[1].upper() if m and m[1].upper() in TOUCHES else None


def _delai(t):
    m = re.search(rf"(?:tou(?:te)?s les|chaque) {_DUREE}", t)
    if m:
        return float(m[1].replace(",", ".")) * (60 if m[2].startswith("m") else 1)
    m = re.search(r"(\d+) (?:fois|[a-z]|\w+) par (seconde|minute)", t)
    if m and int(m[1]):
        return (60 if m[2] == "minute" else 1) / int(m[1])
    return next((d for motif, d in _FREQUENCES if re.search(motif, t)), None)


def _conditions(t, zones, connues=None):
    """Les conditions d'une phrase : une liste de possibilités (« ou »), chacune une liste de conditions (« et »). Ou une explication."""
    t = re.sub(r"\bentre (\d+) ?%? et (\d+)", r"depasse \1 et sous \2", t)
    if re.search(r"\bmais\b", t) or re.search(r"\bet\b", t) and re.search(r"\bou\b", t):
        return "C'est trop emmêlé pour moi : écris une ligne par cas."
    ou = re.split(r"\s*\bou\b\s*", t)
    parts = ou if len(ou) > 1 else re.split(r"\s*\bet\b\s*", t)
    if len(parts) > 1 and "faux que" in t:
        return "Je m'y perds avec « sinon » et plusieurs conditions : écris une ligne pour chaque cas."
    r, sujet = [], None
    for p in parts:
        p = re.sub(r"^(?:que |qu'|si |quand )", "", p.strip())
        # « passe sous 30 et sous 50 » : la deuxième parle de la même chose
        if sujet and re.match(r"(?:sous|depasse|moins|plus|au)\b.*\d", p):
            p = f"{sujet} {p}"
        c = _condition(p, zones, connues)
        if isinstance(c, str):
            return c if len(parts) == 1 else f"Je n'ai pas compris « {p} ». {c}"
        sujet = _simple(c["info"]) if c["info"] and c["signe"] in "<>=" else None
        r.append(c)
    return [[c] for c in r] if len(ou) > 1 else [r]


def _ensemble(cs):
    """Plusieurs conditions nécessaires, sous la forme attendue par Regle."""
    return {**cs[0], "avec": tuple((c.get("info"), c["signe"], c.get("seuil", 0.0), c.get("barre", False)) for c in cs[1:])}


def _racine(z):
    """Le nom d'une info, au singulier comme au pluriel."""
    return re.escape(_simple(z.nom).rstrip("s")) + "s?"


def _etat_dit(t, zones):
    """« l'énergie est basse », « je n'ai plus de munitions » : l'état d'une info dit avec des mots, sans nombre."""
    z = max((z for z in zones if re.search(rf"\b{_racine(z)}\b", t)), key=lambda z: len(z.nom), default=None)
    if z is None or re.search(r"\d", t):
        return None
    c, nom = {"info": z.nom, "barre": z.type == "barre"}, _racine(z)
    if re.search(rf"\b(?:plus|pas|aucune?|zero) (?:du tout )?(?:de |d'|une? (?:seule? )?)?{nom}s?$|\b{nom} (?:est |sont )?(?:vides?|a sec|epuisee?s?)$", t):
        return {**c, "signe": "<", "seuil": 5.0} if c["barre"] else {**c, "signe": "=", "seuil": 0.0}
    if re.search(rf"\b{nom} (?:baisse|diminue|descend)$", t):
        return {**c, "signe": "coup", "seuil": 0.0}
    m = re.search(rf"\b{nom} (?:est |sont )?(?:(?:tres|trop) )?(basse?s?|faibles?|pleine?s?|au max)$", t)
    if m:
        if not c["barre"]:
            return f"« {z.nom} » est un nombre, dis-moi lequel : « si {z.nom.lower()} passe sous 30 »."
        return {**c, "signe": ">", "seuil": 90.0} if m[1][0] in "pa" else {**c, "signe": "<", "seuil": 30.0}
    return None


def _condition(t, zones, connues=None):
    """« ma vie passe sous 30 » -> les champs de la règle, ou un texte qui explique le problème."""
    m = re.search(r"\bzq[a-z]\b", t)
    if m and re.search(r"\b(?:pendant|durant)\b", t):
        return "Mets la durée à côté de l'action : « recule pendant 2 secondes quand tu vois \"Danger\" »."
    if m and re.search(r"\d|[<>]", t.replace(m[0], "")):
        return "Pour comparer un nombre du jeu, montre-le-moi d'abord avec « Montrer des infos à l'écran », puis écris son nom sans guillemets."
    if m:
        return {"info": m[0], "signe": "absent" if re.search(r"\b(?:pas|plus|aucun|sans|faux|dispar\w*|part|enleve)\b", t) else "texte"}
    if re.search(r"\b(?:suis|es|est|reste) (?:bloque|coince)e?$|^(?:bloque|coince)e?$|\bca bloque$|\b(?:avance|avances|bouge|bouges) plus$", t) and "faux que" not in t and not re.search(r"\bpas\b", t):
        return {"info": None, "signe": "bloque"}
    m = re.match(r"(?:tu |je |j'|t')(.+)$", t)
    if m and not re.search(r"\b(?:me|te|pas|plus|suis|es|ai|as|sur (?!la touche|[a-z]$)|un|une|des|les?|mon|ma|avec|contre|au|aux)\b|m'|t'|\d", m[1]) and len(m[1].split()) <= 5:
        a = _action(m[1], connues or {})
        if a:
            return {"info": a[0], "signe": "geste"}
    t = re.sub(r"\bpersonne (?:ne )?(m'|me |te |t')(\w+)", r"on \1\2 pas", t)
    t = re.sub(r"\b(on (?:ne )?(?:me |te |m'|t')\w+) plus$", r"\1 pas", t)
    t = re.sub(r"\b(sous|moins de|plus de|depasse|dessous de|dessus de)(?: la| le| les| un)? (moitie|1/2|quart|1/4|tiers|1/3|3/4|trois quarts)\b",
               lambda m: f"{m[1]} { {'moitie': 50, '1/2': 50, 'quart': 25, '1/4': 25, 'tiers': 33, '1/3': 33, '3/4': 75, 'trois quarts': 75}[m[2]]}", t)
    t = re.sub(r".*\b(?:ai|a|as) perdu (\d+) ?% de (?:ma|ta|la) vie$", lambda m: f"ma vie est sous {100 - int(m[1])} %", t)
    m = re.search(r"\b(?:me|te|il) reste (?!moins|plus|que)(?:que )?(\d+) ?%? (?:de )?(?:ma |ta )?vie$", t)
    if m and int(m[1]) <= 60:
        t = f"ma vie est sous {m[1]}"
    dit = _etat_dit(t.replace("faux que ", ""), zones)
    if dit is None:
        m = re.search(r"\b(?:ai|as|a|reste) (?:a )?0 (?:de )?(.+)$", t)
        dit = m and _etat_dit(f"plus de {m[1]}", zones)
    if isinstance(dit, str):
        return dit
    if dit and dit["info"] != next((z.nom for z in zones if z.role == "vie"), None):
        if "faux que" not in t:
            return dit
        if dit["signe"] in "<>":
            return {**dit, "signe": _CONTRAIRE[dit["signe"]]}
        return {**dit, "signe": ">"} if dit["signe"] == "=" else {**dit, "signe": "calme"}
    if re.search(r"\b(?:sauf|personne|rien)\b|\bplus$", t):
        return "Je ne suis pas sûr de comprendre cette condition : dis-la plus simplement, comme « si ma vie passe sous 30 »."
    if _INVISIBLE.search(t) and not re.search(r"\b(?:me |m')", t):   # « la vie du boss » n'est pas la tienne
        return _MONTRE
    if re.search(r"\b(?:trop de|plusieurs|\d+) (?:coups?|fois)|\bplusieurs\b|\b(?:perd\w*|gagn\w*)\b.*\d", t):
        return "Je ne sais pas compter les coups : écris « quand je prends un coup », ou « si ma vie passe sous 30 »."
    vie, faux = next((z for z in zones if z.role == "vie"), None), "faux que" in t
    t = re.sub(r"\b(?:pas|plus) (?:beaucoup|enormement|trop) de vie\b", "peu de vie", t.replace("faux que ", ""))
    t = re.sub(r"\b(?:plus |rien |ne )?(?:que|qu') ?(?=\d)", "moins de ", t)     # « il me reste plus que 20 »
    t = re.sub(r"\b(?:a )?zero\b", "a 0", t)
    if vie is not None and not re.search(r"\bvie\b.*\d", t):       # « je suis à 30 % de vie », « à moins de 20 % de vie »
        t = re.sub(r"\bsuis a (?!moins|plus)", "est a ", t)
    if re.search(r"\bpas\b|\bjamais\b|\bsans\b(?! arret)|\bsauf\b|\b(?:ne|n')\b.*\bplus\b(?! de vie)", t):
        faux = not faux
    for motif, signe, seuil in _ETATS:
        if re.search(motif, t) and not re.search(r"\d", t):
            if vie is None:
                return "Il faut que je voie ta vie : montre-la-moi d'abord avec « Montrer des infos à l'écran »."
            if signe == "coup" and faux:
                signe = "calme"
            if signe not in ("coup", "calme") and vie.type != "barre":
                if seuil == 2.0:        # mort
                    return {"info": vie.nom, "signe": ">" if faux else "<", "seuil": 1.0, "barre": False}
                return f"Ta vie est un nombre, dis-moi lequel : « si {vie.nom.lower()} passe sous 30, recule »."
            return {"info": vie.nom, "signe": _CONTRAIRE.get(signe, signe) if faux else signe, "seuil": seuil, "barre": vie.type == "barre"}
    if re.search(r"\d\s*(?:s|sec|secondes?|min|minutes?)\b", t):
        return "Je ne sais pas chronométrer une condition : compare une info à un nombre."
    m = re.search(r"(-?\d+(?:[.,]\d+)?)\s*(?:%|pour ?cent)?(?:\s+(?!\d)[a-z']+){0,3}\s*$", t)
    if not m:
        return "Il me faut un nombre : « si ma vie passe sous 30, recule »."
    debut = t[:m.start()]
    if re.search(r"\d", debut):
        return "Une seule condition par phrase : écris une ligne pour chacune."
    if re.search(r"<|\bsous\b|en dessous|moins d|inferieur|descend", debut):
        signe = "<"
    elif re.search(r">|depasse|au-dessus|au dessus|plus d|superieur", debut):
        signe = ">"
    elif re.search(r"=|\b(?:(?:est|sont|arrive|arrivent|tombe|tombent|egale?) a|vaut|valent|egal)\b", debut):
        signe = "="
    else:
        return "Dis-moi « sous », « au-dessus de » ou « est à »."
    trouvee = max((z for z in zones if re.search(rf"\b{_racine(z)}\b", t)), key=lambda z: len(z.nom), default=None)
    if trouvee is None and re.search(r"\bvie\b", t):
        trouvee = vie
    if trouvee is None:
        connues = ", ".join(z.nom for z in zones)
        return ("Je ne surveille pas cette info. " + (f"Je connais : {connues}." if connues else
                "Montre-la-moi d'abord avec « Montrer des infos à l'écran »."))
    if trouvee.type == "barre" and not 0 <= float(m[1].replace(",", ".")) <= 100:
        return "Une barre va de 0 à 100."
    if faux and signe == "=":
        return "Dis-moi plutôt « sous » ou « au-dessus de »."
    signe = _CONTRAIRE[signe] if faux else signe
    return {"info": trouvee.nom, "signe": signe, "seuil": float(m[1].replace(",", ".")), "barre": trouvee.type == "barre"}


def actions(jeu):
    """{mot simple: touche ou (touche, secondes à tenir)} : les actions du jeu que le robot connaît par leur nom."""
    return {_simple(k): v for k, v in experts.actions(jeu).items()}


def _action(t, connues):
    """(touche, secondes à tenir) d'après une touche citée ou le nom d'une action, ou None."""
    touche = _touche_citee(t)
    if touche:
        return touche, 0.0
    for nom, cle in connues.items():
        # « attaquer » se reconnaît aussi dans « attaque » ou « attaques »
        racine = re.sub(r"(?:er|ir|e|s)$", "", nom)
        fin = "" if len(racine) < 4 and racine != nom else "?"   # « par minute » n'est pas « pare »
        if re.search(rf"\b{re.escape(racine)}(?:e|es|er|ez|ir|is|it|s|t|ant){fin}\b", t):
            return cle if isinstance(cle, tuple) else (cle, 0.0)
    return next(((cle, 0.0) for motif, cle in _VERBES if re.search(motif, t)), None)


def _sens(t):
    """« va à droite » : 1, « va à gauche » : -1, sinon None."""
    if re.search(r"\bfleche\b", t) or not re.search(r"\b(?:va|vas|aller|avance|avancer|reste|pars|marche|cours|cour|bouge|direction|tourne|fonce|continue|dirige)\b", t):
        return None
    if re.search(r"\bdroite\b", t) and re.search(r"\bgauche\b", t):
        return None
    return 1 if re.search(r"\bdroite\b", t) else -1 if re.search(r"\bgauche\b", t) else None


_INVISIBLE = re.compile(r"\b(monstres?|mobs?|ennemis?|enemis?|mechants?|pieges?|trous?|coffres?|boss|explor\w*|niveau|map|portes?|loot|objets?|pnj|"
                        r"personnages?|echelles?|cles?|tresors?|nuit|jour)\b")
_MONTRE = "Ça, montre-le-moi en jouant : je ne reconnais pas ce qu'il y a à l'écran avec des mots."
_NEGATION = re.compile(r"\bjamais\b|\bpas\b|\bplus\b(?! d| possible)|\binterdi|\bpersonne\b|\baucune?\b|\bsans\b(?! arret)|\b(?:evite|arrete)[sr]? (?:de |d')")


_RECULER = r"\b(?:recule|recules|reculer|fuis|fuit|fuir|enfuis|demi-tour|va-t'en|pars en arriere)\b"


def _plusieurs(t, connues):
    parts = re.split(r"\bet\b|\bmais\b|\bpuis\b|\bou\b|,(?!\d)", t)
    # « sur J et K » : après le « et », la lettre est seule
    parts = parts[:1] + [re.sub(r"^\s*([a-z0-9])\b(?!')", r"sur \1", p) for p in parts[1:]]
    return len({a for a in (_action(p, connues) or (re.search(_RECULER, p) and "reculer") or _sens(p) for p in parts) if a}) > 1


_COMBINAISON = re.compile(r"\b(maj|shift|ctrl|control)\b\s*(?:\+\s*)?(cli(?:c|que) (?:gauche|droit)|(?<=\+)[a-z0-9]\b|(?<=\+ )[a-z0-9]\b|espace\b)")
_IMPOSSIBLE = re.compile(r"\b(?:maj|shift|ctrl|control|alt)\b\s*(?:\+|clic|et\b)|\bctrl\s*\+\s*[wqtn]\b|\balt\b")
_RESTER = re.compile(r"\breste[rs]?\b.*\bappuye|\bmaintien[st]?\b|\bmaintenir\b|\b(?:garde|laisse)[rs]?\b.*\b(?:enfonce|appuye)")
_OBEIR = re.compile(r"\b(?:fai[st]|suis|obeis|ecoute|respecte)\b.*\b(?:ce que (?:le jeu|l'ecran)|instructions?|messages?|indications?|ordres? du jeu|ce qui est (?:ecrit|affiche|marque)|tutos?|tutoriels?)\b"
                    r"|\bappuie sur (?:la|les) touches? (?:demandee?|affichee?|indiquee?|que le jeu)"
                    r"|\bjeu (?:te |me )?demande (?:d'appuyer|une touche|une? (?:bouton|touche)).*,.*\b(?:fais|appuie|obeis)")
# « ne tire pas sur les poules » : la cible change tout, et je ne sais pas la reconnaître
_CIBLE = re.compile(r"\b(?:tir|attaqu|frapp|tap|visa?|visi)\w*\b.*\b(?:sur|contre) (?:les|des|une?|la|le|l') ?(?!touche|fleche|barre)[a-z]{3,}")


def _hors_portee(t):
    """Ce que le robot ne sait pas faire, dit clairement ; None si tout va bien."""
    if re.search(r"\w.*\bsans\b(?! arret)", t):
        return "Une seule chose par phrase : écris « va à droite » sur une ligne, « ne saute jamais » sur une autre."
    if _IMPOSSIBLE.search(t) and (not _COMBINAISON.search(t) or re.search(r"\bctrl\s*\+\s*[wqtn]\b", t)):
        return "Cette combinaison, je ne la fais pas : je connais « maj + E », « ctrl + E » ou « maj clic gauche »."
    if re.search(r"\bun peu\b|\bvers (?:l'|le |la )?(?:arriere|avant|haut|bas)\b", t):
        return "Je ne sais pas doser ni viser une direction en faisant ça : montre-le-moi en jouant."
    if re.search(r"\b(?:gaspill|econom|conserv|gard(?!.*(?:enfonc|appuy)))\w*", t):
        return "Dis-moi plutôt à quel rythme : « pas plus d'une fois toutes les 10 secondes »."
    return _MONTRE if _CIBLE.search(t) else None


def _faire(t, c, connues):
    """La règle « si la condition c est vraie, fais t »."""
    if re.fullmatch(r"[a-z0-9]", t):        # « ma vie < 30 => E »
        t = f"appuie sur {t}"
    if _hors_portee(t):
        return _hors_portee(t)
    if re.search(rf"\bsauf\b.+|\b{_SI}\b", t):
        return "Une seule condition par phrase : écris une ligne pour chacune."
    if re.search(r"\bplus d|^(?!.*\b(?:ne|n')).*\bplus$", t) and not re.search(r"\bbouge", t):
        return "« Plus de » veut dire deux choses : écris « n'attaque pas » ou « attaque »."
    if _plusieurs(t, connues):
        parts = _morceaux(t) or []
        rythme = _delai(parts[-1]) if parts else None       # écrit à la fin, il vaut pour toutes
        rs = [_faire(p if _delai(p) or not rythme or _NEGATION.search(p) or _sens(p) else f"{p} toutes les {rythme:g} secondes", c, connues) for p in parts]
        if rs and not any(isinstance(x, str) for x in rs):
            return rs
        return next((x for x in rs if isinstance(x, str)), "Je ne sais pas enchaîner dans l'ordre : écris une ligne par action.")
    m = re.search(r"\bcliqu\w*\b.*\b(zq[a-z])\b|\b(?:cliqu\w*|appuie|choisis|selectionne)\b.*\bdessus\b", t)
    if m:
        if re.search(r"\b(?:double|triple)\b", t):
            return "Sur un texte, je ne sais faire qu'un clic simple."
        cible = m[1] or (c["info"] if c["signe"] == "texte" else None)
        if cible is None or _NEGATION.search(t) or len(re.findall(r"\bzq[a-z]\b", t)) > 1:
            return "Clique où ? Écris par exemple : clique sur \"Continuer\"."
        return Regle("si", "CLIC_G", _delai(t) or 0.0, action="cliquer", cible=cible, **c)
    m = re.match(r"(.*?)\s*\b(seulement|uniquement|que|qu'|sauf)$", t)
    if m:
        a, non = _action(m[1], connues), re.search(r"\bne\b|\bn'|\bpas\b|\bjamais\b", m[1])
        if a is None:
            return "Je n'ai pas compris quoi faire : cite une touche ou une action."
        if m[2] == "sauf" and not non:
            return Regle("si", a[0], action="interdire", **c)
        return Regle("si", a[0], action="que" if non or m[2] in ("que", "qu'") else "seulement", tenir=0.0 if non else a[1], **c)
    t, fois, pendant = _combien(t)
    if fois is None:
        return "Je n'ai pas compris combien de fois ou combien de temps : écris juste l'action."
    extra = {"fois": fois, "pendant": pendant}
    if re.search(r"\b(?:arrete|arretes|stop|stoppe)\b(?! d)", t):
        if re.search(r"\bpas\b|\bjamais\b", t):
            return "Je ne m'arrête pas tout seul, pas besoin de l'écrire."
        return Regle("si", action="arreter", **c)
    if _ATTENDRE.search(t):
        return Regle("si", action="attendre", pendant=pendant, **c)
    if re.search(r"\bimmobile\b|\b(?:arrete|evite)[sr]? de (?:bouger|marcher|avancer)\b|\b(?:bouge|bouger|bouges)\b.*\b(?:pas|plus)\b", t):
        return Regle("si", action="immobile", pendant=pendant, **c)
    if (fois > 1 or pendant) and _NEGATION.search(t):
        return "Je ne sais pas interdire pour un temps ni compter ce que je ne fais pas : écris « n'attaque pas »."
    a, sens = _action(re.sub(rf"(?:tou(?:te)?s les|chaque) {_DUREE}", "tout", t), connues), _sens(t)
    if _NEGATION.search(t):
        if sens:
            return Regle("si", action="interdire", sens=sens, **c)
        return (Regle("si", a[0], action="interdire", **c) if a else
                "Cite la touche ou l'action à éviter : « si ma vie passe sous 30, n'appuie pas sur E ».")
    if re.search(_RECULER, t):
        return Regle("si", action="reculer", pendant=pendant, **c)
    if sens:
        return Regle("si", action="aller", sens=sens, pendant=pendant, **c)
    if a and _RESTER.search(t):
        return Regle("si", a[0], action="touche", maintenir=not pendant, pendant=pendant, **c)
    return (Regle("si", a[0], _delai(t) or 0.0, action="touche", tenir=a[1], **extra, **c) if a else
            _GENANTE if _JAMAIS.search(t) else _inconnue(t) or "Je n'ai pas compris quoi faire : cite une touche, une action, « recule » ou « arrête-toi ».")


_ATTENDRE = re.compile(r"^(?:tu )?(?:attends?|patientes?)$|\b(?:touches?|fais|appuies?|cliques?|utilises?|presses?)\b.*\brien\b|\b(?:re)?laches? tout\b")


def _combien(t):
    """« saute 3 fois pendant 2 secondes » : (le reste, appuis, secondes). Appuis vaut None si ce n'est pas clair."""
    fois, pendant = 1, 0.0
    t = re.sub(rf"\b(attends?|patientes?) (?={_DUREE})", r"\1 pendant ", t)
    m = re.search(rf"\bpendant {_DUREE}", t)
    if m:
        pendant = float(m[1].replace(",", ".")) * (60 if m[2].startswith("m") else 1)
        t = t.replace(m[0], "")
    t = re.sub(r"\b(?:fais |fait )?(?:un )?(double|triple)[ -](cli(?:c|que[rs]?)(?: (?:gauche|droit))?)\b", lambda m: f"{m[2]} {2 if m[1] == 'double' else 3} fois", t)
    t = re.sub(r"\b(?:fais |fait )?(?:un )?(double|triple) saut\b", lambda m: f"saute {2 if m[1] == 'double' else 3} fois", t)
    m = re.search(r"\b(?<!d')(?<!plus de )(?<!moins de )(\d+) (?:fois|sauts?)\b(?! par\b| maxi?)", t)
    if m:
        fois = int(m[1])
        t = t.replace(m[0], "saute" if "saut" in m[0] else "")
    flou = re.search(r"\bpendant\b|\bfois (?:sur|de plus)\b|\b(?:deux|double|triple) (?:fois|sauts?)\b|\bau meme\b", t)
    return " ".join(t.split()), None if flou or not 1 <= fois <= 10 or fois > 1 and pendant or pendant > 600 else fois, pendant


_VERBES_COURANTS = re.compile(r"\b(recharge|vise|lance|jette|mange|bois|ramasse|invoque|ouvre|construi|accroupi|glisse|bloque|plane|pose|repare|parle|danse|"
                              r"attaque|frappe|tape|soigne|esquive|pare|cours|dash|protege|defend|grimpe|monte|descend|plonge|nage|vole|roule|zoom|change|equipe|"
                              r"coupe|mine|creuse|fabrique|cuisine|dors|crie|pousse|tourne|grappin|charge)\w*\b")


# Ces touches ouvrent un menu, commandent l'appli ou gênent Windows : le robot n'y touche pas.
_JAMAIS = re.compile(r"\b(?:echap|escape|esc|f\d{1,2}|windows|suppr)\b")
_GENANTE = "Je n'appuie jamais sur Échap, Windows, Suppr ni F1 à F12 : ces touches gênent le jeu ou l'appli."


def _inconnue(t):
    m = _VERBES_COURANTS.search(t)
    return m and f"Je ne connais pas la touche pour « {m[0]} ». Apprends-la-moi sur une autre ligne, par exemple : {m[0]} = R"


def _morceaux(t):
    """« n'utilise pas l'onde et la griffe » : ["n'utilise pas l'onde", "n'utilise pas la griffe"]. None si l'ordre compte."""
    if re.search(r"\bpuis\b|\bou\b|\ben meme temps\b|\bapres\b|\bavant\b|\bni\b|\bsinon\b", t):
        return None
    parts = [p for p in re.split(r"\s*(?:,(?!\d)|\bet\b|\bmais\b)\s*(?:(?:aussi|surtout|et)\s+)?", t) if p]
    for i in range(1, len(parts)):
        m = re.match(r"(?:(?:sur )?([a-z0-9])(?: (.*))?$|(?:la|le|les|l'|un|une) ?.+)", parts[i])
        if m:
            non = _NEGATION.search(parts[i - 1])
            verbe = f"appuie sur {m[1]} {m[2] or ''}".strip() if m[1] else f"utilise {parts[i]}"
            parts[i] = f"n'{verbe} jamais" if non else verbe
    return parts if len(parts) > 1 else None


def _nettoyer(ligne, proteges=""):
    # split() range aussi les espaces invisibles d'un copier-coller
    t = " ".join(_simple(ligne).replace("’", "'").split()).strip(" .!-•*")
    for motif, propre in _RACCOURCIS:
        t = re.sub(motif, propre, t)
    t = _POURQUOI.sub("", t).strip(" ,.!")
    for mot, n in _NOMBRES.items():
        t = re.sub(rf"\b{mot}\b(?= ?(?:%|pour ?cent|fois|secondes?|minutes?|sec|min)\b)", str(n), t)
        t = re.sub(rf"\b(sous|dessous de|dessus de|depasse|moins de|plus de) {mot}$", rf"\1 {n}", t) if n > 1 else t
        t = re.sub(rf"\b(sous|dessous de|dessus de|depasse|moins de|plus de) {mot}(?=,)", rf"\1 {n}", t) if n > 1 else t
    t = re.sub(r"\b(les|chaque) (secondes?|minutes?)\b", r"\1 1 \2", t)
    t = re.sub(r"\b(\d+) heures?\b", lambda m: f"{int(m[1]) * 60} minutes", t)
    t = re.sub(r"\ba (\d+) ?%? ou moins\b", r"sous \1", t)
    t = re.sub(r"\ba (\d+) ?%? ou plus\b", r"depasse \1", t)
    # Fautes de frappe : « attak », « esqive »…
    return re.sub(r"[a-z]{6,}", lambda m: m[0] if m[0] in _CONNUS or m[0] in proteges else
                  next(iter(difflib.get_close_matches(m[0], _CONNUS, 1, 0.83)), m[0]), t)


def _separer(t, connues, zones):
    """(condition, action) pour « si C, A », « si C alors A » et « A si C » ; (None, None) sinon."""
    m = re.match(rf"{_SI}\s+(.+?)\s*(?:,|\balors\b)\s*(.+)$", t)
    if m:
        return m[1].strip(" ,"), m[2]
    m = re.match(rf"(.+?)\s*,?\s+{_SI}\s+(.+)$", t)
    if m:
        return m[2].strip(" ,"), m[1]
    # Virgule oubliée : l'action commence au premier ordre reconnu.
    verbes = "|".join([_ORDRES] + [re.escape(re.sub(r"(?:er|ir)$", "", n)) + r"(?:e|s|is)?\b" for n in connues])
    m = re.match(rf"{_SI}\s+(.+)$", t)
    debuts = [v.start() for v in re.finditer(rf"\b(?:{verbes})", m[1])] if m else []
    for k in debuts:  # « il me reste moins de 20 % de vie fuis » : « reste » n'est pas l'ordre
        if k and not isinstance(_conditions(m[1][:k].strip(), zones, connues), str):
            return m[1][:k].strip(), m[1][k:]
    return None, None


def _liste(t, zones, connues):
    """« attaque et saute tout le temps » : une règle par action. None si une seule m'échappe."""
    parts = _morceaux(t)
    if not parts or re.search(r"\b(?:max|maximum|au plus|pas plus)\b", t):
        return None
    rythme, r = _delai(parts[-1]), []
    for p in parts:
        x = _phrase(p, zones, connues)
        if isinstance(x, str) and rythme and not _delai(p) and not _NEGATION.search(p):    # le rythme écrit à la fin vaut pour toutes
            x = _phrase(f"{p} toutes les {rythme:g} secondes", zones, connues)
        if isinstance(x, str):
            return None
        r += x if isinstance(x, list) else [x]
    return r


def _verifier(r):
    if isinstance(r, Regle) and r.touche and "+" in r.touche and (r.genre in ("interdire", "espacer") or r.action in ("interdire", "seulement", "que")):
        return "Je ne sais interdire ou limiter qu'une touche à la fois."
    if isinstance(r, Regle) and r.pendant and r.tenir:
        return "Cette action a déjà sa durée : écris juste l'action."
    return r


_GUILLEMETS = re.compile(r"[\"«“]\s*([^\"«»“”]{1,60}?)\s*[\"»”]|(?<![\w'’])['‘]([^'’\"]{2,60})['’](?!\w)")
# Sans guillemets : « quand il y a marqué game over, … », « clique sur le bouton jouer »
_SANS_GUILLEMETS = [
    re.compile(r"((?:il y a|y a|ya|vois?t?|est|c'est|jeu)\s+(?:d')?(?:écrit|ecrit|marqué|marque|marquer|affiché|affiche|le mot|le texte|le message|un message|dit)\s*:?\s+)"
               r"(?!que\b|quand\b|si\b|sur\b|dans\b|en\b)([^,\"«»]{2,60}?)(?=\s*(?:,|\balors\b|=>|->|$|\b(?:appuie|clique|utilise|arr[êe]te|recule|saute|attaque|va|fais|reste|soigne|ne)\b))", re.I),
    re.compile(r"(\b(?:tu|je|on)\s+lis\s+)(?!que\b|quand\b|si\b|sur\b|dans\b|en\b|le\b|la\b|les\b|un)([^,\"«»]{2,60}?)(?=\s*(?:,|$|\b(?:appuie|clique|utilise|arr[êe]te|recule|saute|attaque|va|fais|reste|soigne|ne)\b))", re.I),
    re.compile(r"(\bcliqu\w* sur (?:le |un )?(?:bouton|texte|mot) )([^,\"«»]{2,40}?)(?=\s*(?:,|$|\b(?:quand|si|dès|des|lorsque|toutes)\b))", re.I)]


def _citations(ligne, textes):
    """Remplace chaque texte du jeu cité par un mot-repère (zqa, zqb…) : son contenu n'est pas une consigne."""
    def garder(contenu):
        if len(textes) >= 26:
            return contenu
        textes.append(contenu.strip())
        return f" zq{chr(96 + len(textes))} "

    def cite(m):
        contenu, avant, apres = (m[1] or m[2]).strip(), _simple(ligne[:m.start()]), ligne[m.end():]
        if not (avant + _simple(apres)).strip(" .,!;-•*"):      # toute la consigne est entre guillemets
            return m[0]
        if re.match(r"\s*(?:=(?!>)|:(?!\s*(?!(?:la |le )?(?:touche|clic|fl[eè]che|barre))\w+\s+\w+)|,?\s*c'est)", apres, re.IGNORECASE) or re.search(r"\ble mot$", avant):        # « "invoquer" = T » apprend un mot
            return m[0]
        # « appuie sur "E" », « la touche « espace » » : une touche, pas un texte à lire
        if (len(contenu) == 1 or _simple(contenu) in _NOMMEES) and re.search(r"\b(?:sur|touche|la|jamais|le|un)$", avant) and "cliqu" not in avant[-20:]:
            return m[0]
        return garder(contenu) if any(c.isalnum() for c in contenu) else m[0]

    ligne = _GUILLEMETS.sub(cite, ligne)
    if "zq" not in ligne:
        for motif in _SANS_GUILLEMETS:
            ligne = motif.sub(lambda m: m[1] + garder(m[2]), ligne, count=1)
    return ligne


def _decoder(r, textes):
    """Remet les vrais textes à la place des repères."""
    if isinstance(r, list):
        return [_decoder(x, textes) for x in r]
    def rendre(x):
        return textes[ord(x[2]) - 97] if isinstance(x, str) and re.fullmatch(r"zq[a-z]", x) else x
    if isinstance(r, str):
        return re.sub(r"\bzq[a-z]\b", lambda m: f"\"{rendre(m[0])}\"", r)
    if r.genre in ("definir",):
        return r
    if r.action == "cliquer" and rendre(r.cible).upper() in TOUCHES:     # « quand tu vois "E", appuie dessus »
        r = replace(r, touche=rendre(r.cible).upper(), action="touche", cible=None)
    return replace(r, info=rendre(r.info), cible=rendre(r.cible), avec=tuple((rendre(c[0]), *c[1:]) for c in r.avec))


def comprendre(ligne, zones=(), connues=None):
    """Une ligne écrite par le joueur : une Regle, une liste de Regle, ou un texte qui dit ce qui coince."""
    textes = []
    return _decoder(_phrase(_citations(ligne, textes), zones, connues), textes)


def dans_un_lieu(ligne, lieu, connues=None):
    """« appuie sur E », dit devant un endroit précis : [Regle], ou un texte qui dit ce qui coince."""
    textes, connues = [], connues or {}
    t = _nettoyer(_citations(ligne, textes), " ".join(connues))
    t = re.sub(r"^(?:(?:tu dois|il faut|faut|tu peux|dois|que tu) )+", "", t)
    if not t:
        return "Dis-moi quoi faire, par exemple « appuie sur E »."
    r = []
    for m in re.split(r",? (?:puis|et puis|et|en meme temps que|tout en|en)(?: de)? (?=[a-z'])", t):
        m = re.sub(r"^(saut|avan[c]|recul|cour|attaqu)(?:e?ant)$", lambda x: {"cour": "cours"}.get(x[1], x[1] + "e"), m)
        x = _decoder(_faire(m, {"info": lieu, "signe": "lieu"}, connues), textes)
        r += [_verifier(y) for y in (x if isinstance(x, list) else [x])]
    if any(isinstance(x, str) for x in r):      # « et » faisait partie de la phrase
        x = _decoder(_faire(t, {"info": lieu, "signe": "lieu"}, connues), textes)
        x = [_verifier(y) for y in (x if isinstance(x, list) else [x])]
        r = r if any(isinstance(y, str) for y in x) else x
    return next((x for x in r if isinstance(x, str)), r)


# D'autres façons de dire « si … , … »
_TOURNURES = [(rf"^(.*\bcliqu\w* .*\bzq[a-z]\b),? {_SI} (?:(?:tu |je )?(?:la |le |les |l')(?:vois|lis|voit)|(?:il|elle|ca) (?:apparait|s'affiche|est la|est affichee?))$", r"\1"),
              (r"^(.+?),? jusqu'a ce que? (.*\bzq[a-z]\b.*)$", r"si faux que \2, \1 sans arret"),
              (r"^(?:a|sous|en[- ]dessous de) (?:moins de )?(\d+) ?%? (?:de )?vie,? ?(?:alors |tu |il faut que tu )?(.+)$", r"si ma vie est sous \1, \2"),
              (r"^(?:apres|a) (?:un|chaque) coups?(?: recus?)?,? (.+)$", r"si je prends un coup, \1"),
              (r"^a moins que ([^,]+), (.+)$", r"si faux que \1, \2"),
              (rf"^(?!{_SI}\b|.*\b(?:pas|jamais)\b)((?:(?!\b{_SI}\b).)*?(?:sans arret|tout le temps|toujours|souvent|en permanence|tou(?:te)?s les)(?:(?!\b{_SI}\b).)*?),? (?:sauf|a moins) (?:si|quand|que|lorsque) (.+)$", r"si faux que \2, \1"),
              (r"^(zq[a-z]) ?: ?(.+)$", r"si \1, \2"), (rf"^({_SI} [^:,]+?) ?: ?(.+)$", r"\1, \2"),
              (rf"^(?:{_SI} )?(.+?)\s*(?:=>|->|→)\s*(.+)$", r"si \1, \2"),
              (rf"^(?!{_SI}\b)(\w+ (?:<|>|=|est|basse|faible|vide|pleine) ?[^:,]*?|blesse|presque mort|mort) ?: (.+)$", r"si \1, \2")]


def _phrase(ligne, zones=(), connues=None):
    """Comme comprendre(), les textes cités étant déjà remplacés par des repères."""
    r = _verifier(_analyser(ligne, zones, connues))
    return r if not isinstance(r, list) else next((x for x in map(_verifier, r) if isinstance(x, str)), r)


def _analyser(ligne, zones, connues):
    if len(ligne) > 300:
        return "C'est trop long pour moi : écris une phrase courte par ligne."
    connues = connues or {}
    t = _nettoyer(ligne, " ".join([_simple(z.nom) for z in zones] + list(connues)))
    for motif, propre in _TOURNURES:
        t2 = re.sub(motif, propre, t)
        if t2 != t:
            t = t2
            break
    m = re.match(r"(?:pour |le mot )?[\"«]?\s*([a-z][a-z' -]{2,24}?)\s*[\"»]?\s*(=|:|,? c'est)\s*(.+)$", t)
    if m and not re.search(rf"\b{_SI}\b", t):
        reste = re.sub(r"^(?:(?:sur|la|le|touche)\b\s*)+", "", m[3]).strip("\"'« »")
        touche = _NOMMEES.get(reste) or (reste.upper() if len(reste) == 1 and reste.upper() in TOUCHES else None)
        if touche:
            return Regle("definir", touche, info=m[1].strip())
        if m[2] == "=":
            return f"Quelle touche ? Par exemple « {m[1].strip()} = J »."
    if _OBEIR.search(t):
        return "Alors n'écris rien : par défaut je ne suis pas les messages du jeu." if _NEGATION.search(t) else Regle("obeir")
    condition, faire = _separer(t, connues, zones)
    if condition:
        m = re.search(rf"\s*\bdepuis (?:plus de |au moins )?{_DUREE}", condition)
        depuis = float(m[1].replace(",", ".")) * (60 if m[2].startswith("m") else 1) if m else 0.0
        cas = _conditions(condition.replace(m[0], "") if m else condition, zones, connues)
        if isinstance(cas, str):
            return cas
        if depuis and any(c["signe"] in ("coup", "geste") for cs in cas for c in cs):
            return "Un coup ou un appui ne dure pas : je ne peux pas compter depuis combien de temps."
        cas = [[{**c, "depuis": depuis} if depuis and i == 0 else c for i, c in enumerate(cs)] for cs in cas]
        rs = [_faire(faire, _ensemble(cs), connues) for cs in cas]
        rs = [y for x in rs for y in (x if isinstance(x, list) else [x])]
        if len(cas) > 1 and any(not isinstance(x, str) and x.action in ("seulement", "que") for x in rs):
            return "« Seulement si » avec un « ou », je ne sais pas faire : garde une seule condition."
        return next((_verifier(x) for x in rs if isinstance(_verifier(x), str)), None) or (rs if len(rs) > 1 else rs[0])
    if re.search(r"\bcliqu\w*\b.*\bzq[a-z]\b", t):
        if re.search(r"\bpuis\b", t):
            return "Une ligne par texte : je cliquerai sur chacun dès que je le verrai."
        if _morceaux(t):
            return _liste(t, zones, connues) or "Je n'ai pas compris l'ensemble : écris une ligne pour chaque action."
        c = re.search(r"\bzq[a-z]\b", t)[0]
        return _faire(t, {"info": c, "signe": "texte"}, connues)
    if re.match(rf"{_SI}\b", t):
        return _inconnue(re.sub(r"\bme (?:touche|frappe|tape)\w*", "", t)) or "Mets une virgule entre la condition et ce que je dois faire."
    if _hors_portee(t):
        return _hors_portee(t)
    if re.search(r"premi?eres? (?:secondes?|minutes?)|\b(?:minutes?|heures?) et (?:demie?|quart|\d+)", t):
        return "Je ne sais pas faire ça. Pour la durée, écris un seul nombre : « joue pendant 90 minutes »."
    m = re.search(rf"\b(?:arrete|stop|joue|jouer)\b(?:.*?\b(?:apres|pendant|dans|au bout de|plus de|max|maximum))?\s+{_DUREE}", t)
    if m and re.search(r"\bpuis\b(?!.*\b(?:arrete|stop))", t):
        return "Après la durée, je m'arrête, c'est tout ce que je sais faire."
    if m:
        return Regle("duree", delai=float(m[1].replace(",", ".")) * (60 if m[2].startswith("m") else 1))
    t, fois, pendant = _combien(t)
    if fois is None:
        return "Je n'ai pas compris combien de fois ou combien de temps : écris juste l'action."
    if re.search(r"\bsouris\b", t):
        return "Je ne sais pas régler la souris avec des mots."
    if re.search(r"^(?:tu )?(?:reste|rester) (?:immobile|sur place)$|\bbouge[sr]? (?:pas|plus|jamais)$|^(?:arrete|evite)[sr]? de (?:bouger|marcher|avancer)$", t) and not re.search(r"\bpas immobile", t):
        return Regle("immobile")
    if _RESTER.search(t) and not _delai(t):
        a = _action(t, connues)
        if a and not _NEGATION.search(t) and not pendant and not _plusieurs(t, connues):
            return Regle("tenir", a[0])
        return "Dis-moi quelle touche garder enfoncée : « reste appuyé sur Z »."
    delai, sens, non = _delai(t), _sens(t), _NEGATION.search(t)
    if (fois > 1 or pendant) and (non or not delai):
        return "Quand ? Par exemple « saute 2 fois quand je prends un coup » ou « attaque pendant 3 secondes toutes les 10 secondes »."
    if sens and delai and delai != _SANS_ARRET and not non and not _plusieurs(t, connues):
        return (Regle("repeter", delai=delai, sens=sens, pendant=pendant) if 0 < pendant < delai else
                "Pendant combien de temps ? Par exemple « va à gauche pendant 2 secondes toutes les 10 secondes ».")
    a = _action(re.sub(rf"(?:tou(?:te)?s les|chaque) {_DUREE}", "tout", t), connues)
    if re.search(r"\b(?:trop|moins|plus) (?:souvent|vite)\b|\btrop\b|\bmoins$", t):
        return "Souvent comment ? Donne-moi un nombre : « pas plus d'une fois toutes les 5 secondes »."
    if _plusieurs(t, connues):
        return _liste(t, zones, connues) or "Je n'ai pas compris l'ensemble : écris une ligne pour chaque action, avec quand la faire."
    if non and _INVISIBLE.search(t):
        return _MONTRE
    if sens and re.search(r"\bun peu\b|\bplus a\b", t):
        return "Je ne sais pas doser : écris « va à droite », ou montre-le-moi en jouant."
    if sens and non and delai:
        return "Écris « ne va jamais à gauche », ou ajoute une condition sur ta vie."
    if sens and delai in (None, _SANS_ARRET):
        return Regle("interdire" if non else "aller", sens=sens)
    if a is None and _JAMAIS.search(t):
        return _GENANTE
    if a is None:
        return (_MONTRE if _INVISIBLE.search(t) else
                _inconnue(t) or "Je n'ai pas compris. Cite une touche ou une action, ou regarde les exemples.")
    touche, tenir = a
    if delai:
        limite = re.search(r"\b(?:(?:pas|jamais) plus|plus d'(?:une?|1)|max|maximum|au plus)\b", t)
        if non and not limite:      # « n'attaque pas tout le temps » : ni jamais, ni combien
            return f"À quel rythme ? Par exemple « pas plus d'un {etiquette(touche)} toutes les 5 secondes », ou « jamais {etiquette(touche)} »."
        if delai == _SANS_ARRET and touche in {"MAJ", "CTRL"} and not limite:
            return Regle("tenir", touche)
        if limite and (fois > 1 or pendant):
            return "Je n'ai pas compris le rythme : écris « pas plus d'une fois toutes les 10 secondes »."
        return Regle("espacer", touche, delai) if limite else Regle("repeter", touche, delai, tenir=tenir, fois=fois, pendant=pendant)
    if non:
        return Regle("interdire", touche)
    if re.search(r"\brarement\b", t):
        return Regle("espacer", touche, 30.0)
    e = etiquette(touche)
    return f"Quand ? Par exemple « appuie sur {e} de temps en temps », « {e} toutes les 5 secondes » ou « jamais {e} »."


def _phrases(ligne):
    """Une ligne peut contenir plusieurs phrases, et une condition plusieurs actions : « si C, recule et saute »."""
    if len(ligne) > 1000:
        yield ligne
        return
    ligne = re.sub(r"\s*,\s*et\s+(qu|si\b|quand\b)", r" et \1", ligne)
    # « quand C, attends 2 secondes puis A » : agir quand C est vraie depuis 2 secondes
    ligne = re.sub(rf"^(\s*(?:si|quand|dès que|des que|lorsque|qd|kan)\s.+?)\s*,?\s+(?:alors\s+)?(?:tu\s+)?(?:attends?|patientes?)\s+(?:pendant\s+)?{_DUREE}\s*(?:,\s*)?(?:(?:et|puis|et puis|avant de|pour)\s+|avant d')",
                   lambda m: f"{m[1]} depuis {m[2].replace(',', '.')} {m[3]}, ", ligne, flags=re.IGNORECASE)
    for p in re.split(r"(?<=[a-zA-Zéè%])[.;!]\s+(?=\S)", ligne):
        m = re.match(r"(\s*(?:si|quand|dès que|des que|lorsque|tant que|qd|kan)\s.+?(?:,|\balors\b)\s*)(.+)$", p, re.IGNORECASE)
        # « sinon attaque » est un ordre ; « parce que sinon je perds » ou « sinon tu meurs », une explication
        autre = m and re.search(r"\s*,?\s*(?<!que )(?<!car )\bsinon\b,?\s*(?!\s|je\b|j'|on\b|ça\b|ca\b|c'|tu (?:meurs|perds|vas)\b)(.+)$", m[2], re.IGNORECASE)
        if autre:
            yield from _phrases(m[1] + m[2][:autre.start()])
            yield re.sub(r"^(\s*\w+(?: que)?\s+)", r"\1faux que ", m[1], count=1) + autre[1]
        elif not m and (autre := re.match(rf"(.+?)\s*,?\s+({_SI})\s+(.+?)\s*,?\s*\bsinon\b,?\s*(?!\s|je\b|j'|on\b|ça\b|ca\b|c'|tu (?:meurs|perds|vas)\b)(.+)$", p, re.IGNORECASE)):
            yield f"{autre[2]} {autre[3]}, {autre[1]}"
            yield f"{autre[2]} faux que {autre[3]}, {autre[4]}"
        elif m and re.search(r"\bclique[sr]? dessus\b.*\S", m[2]) is None and not _POURQUOI.search(_simple(p)) and not re.search(r"\bsauf\b", m[2], re.IGNORECASE):
            yield from (m[1] + x for x in re.split(r"\s*,\s*(?:et\s+|puis\s+)?|\s+(?:et|puis)\s+", m[2]) if x)
        else:
            yield p


def lire(texte, zones=(), connues=None):
    """[(phrase, Regle ou explication)]. `connues` : les actions du jeu ; « attaquer = J » en ajoute pour toute la liste."""
    phrases = []        # (phrase avec repères, textes cités)
    for l in texte.splitlines():
        textes = []
        phrases += [(p.strip(), textes) for p in _phrases(_citations(l, textes)) if p.strip()]

    def tout(connues):
        for p, textes in phrases:
            r = _decoder(_phrase(p, zones, connues), textes)
            for x in r if isinstance(r, list) else [r]:
                yield " ".join(_decoder(p, textes).split()).replace(" ,", ","), x

    lues = list(tout(connues))
    ajoutees = {r.info: r.touche for _, r in lues if isinstance(r, Regle) and r.genre == "definir"}
    return list(tout({**ajoutees, **(connues or {}), **ajoutees})) if ajoutees else lues


def contradictions(lues):
    """Les consignes qui se gênent : une phrase par souci."""
    regles, soucis = [r for _, r in lues if isinstance(r, Regle)], []
    jamais = {r.touche for r in regles if r.genre == "interdire" and r.touche}
    for t in sorted({r.touche for r in regles if r.genre in ("repeter", "tenir", "espacer") or r.action in ("touche", "seulement")} & jamais):
        soucis.append(f"{etiquette(t)} est interdit par une autre ligne : l'interdiction gagne.")
    cotes = {r.sens for r in regles if r.genre == "aller"}
    if len(cotes) > 1:
        soucis.append("Tu me demandes d'aller à droite et à gauche : je suivrai la première ligne.")
    if cotes & {r.sens for r in regles if r.genre == "interdire" and r.sens}:
        soucis.append("Tu me demandes d'aller d'un côté qu'une autre ligne interdit : je n'irai pas.")
    return soucis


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


def decoupe(image, point, cote=32):
    """Le petit carré d'image autour d'un point, normalisé, ou None s'il est uni."""
    l, h = image.size
    c = max(8, round(0.07 * l))
    x, y = (min(max(round(p * n - c / 2), 0), max(0, n - c)) for p, n in zip(point, (l, h)))
    a = np.asarray(image.crop((x, y, x + c, y + c)).convert("L").resize((cote, cote)), np.float32)
    return (a - a.mean()) / a.std() if a.std() > 4 else None


class Consignes:
    """Corrige les touches choisies par le robot. `arret` se remplit s'il doit s'arrêter."""

    def __init__(self, regles, marche=("Q", "D")):
        self.vus = {}           # endroit -> (depuis quand il est à l'écran, dernière fois)
        self.pieces = {}        # endroit -> empreinte de la pièce, quand la réponse est d'aller quelque part
        self.boutons = {}       # endroit -> (point, image de ce qu'il y a là), quand la réponse est un clic
        self.perdu, self.photo = False, None    # renseignés par le moteur : écran jamais montré, et capture entière
        self.lieux, self.ici = {}, None     # endroits dont le joueur a parlé (voir questions.py), et ceux que montre l'écran
        self.paires = [marche, ("GAUCHE", "DROITE")]
        self.paire = marche     # dernières touches de déplacement utilisées
        self.regles, self.arret = [r for r in regles if isinstance(r, Regle)], None
        self.dernier = {}       # numéro de règle -> moment du dernier appui
        self.en_cours = {}      # numéro de règle -> moment où relâcher
        self.fuite = None       # touche tenue pour s'éloigner
        self.sens = None        # dernière touche gauche ou droite du robot
        self.avant, self.debut = set(), None
        self.ecran, self.lecture, self.trouves, self.vus = None, None, {}, {}
        self.gestes, self.coince, self.marche = set(), False, None
        self.lecture_ordre, self.ordre, self.ordres = None, None, {}
        self.vise, self.vises = None, {}    # où poser le curseur pour cliquer sur un texte
        self.debuts = {}        # numéro de règle -> depuis quand sa condition est vraie
        self.etait = {}         # numéro de règle -> sa condition était-elle vraie juste avant
        self.jusqua = {}        # numéro de règle -> fin d'une action qui dure
        self.dit = ""           # ce que le robot vient de lire et ce qu'il en fait
        self.vies, self.coup = {}, {}   # nom de l'info -> dernière valeur, moment de la dernière baisse

    @classmethod
    def du_jeu(cls, jeu, taille=(1920, 1080)):
        regles = [r for _, r in lire(charger(jeu), infos.a_surveiller(jeu, taille), actions(jeu))]
        gauche, droite = missions.touches_marche(jeu)
        for r in regles:        # « aller à gauche = A », souvent lu dans le menu du jeu
            m = isinstance(r, Regle) and r.genre == "definir" and re.fullmatch(r"(?:(?:aller|marcher|bouger|deplacement|move|walk) )?(?:(?:a|vers) )?(?:la )?(gauche|droite|left|right)", r.info)
            if m and m[1] in ("gauche", "left"):
                gauche = r.touche
            elif m:
                droite = r.touche
        return cls(regles, (gauche, droite))

    def _baisses(self, lues, maintenant):
        for nom in {c[0] for r in self.regles for c in r.conditions if c[1] in ("coup", "calme")}:
            v = lues.get(nom)
            if v is None:
                continue
            avant, self.vies[nom] = self.vies.get(nom), v
            if avant is not None and avant - v > (0.03 if v <= 1 and avant <= 1 else 0.5):
                self.coup[nom] = maintenant

    def _une(self, c, lues, maintenant):
        """Une condition : True, False, ou None si on ne peut pas savoir (info cachée, écran pas encore lu)."""
        info, signe, seuil, barre = c
        if signe in ("texte", "absent"):
            if self.ecran is None or self.ecran.t is None or maintenant - self.ecran.t > _FRAICHE:
                return None
            vu = self._ligne(info) is not None
            if vu:
                self.vus[info] = self.ecran.t
            depuis = self.ecran.t - self.vus.setdefault(info, self.ecran.t)
            return vu if signe == "texte" else not vu and depuis >= _DISPARU
        if signe == "geste":
            return set(info.split("+")) <= self.gestes
        if signe == "bloque":
            return self.coince
        if signe == "lieu":
            return None if self.ici is None else info in self.ici
        if signe in ("coup", "calme"):
            if lues.get(info) is None:
                return None
            return (maintenant - self.coup.get(info, -1e9) < _APRES_COUP) == (signe == "coup")
        v = lues.get(info)
        if v is None:           # info cachée ou illisible : dans le doute, on ne fait rien
            return None
        v = v * 100 if barre else v
        return v < seuil if signe == "<" else v > seuil if signe == ">" else abs(v - seuil) < (2 if barre else 0.01)   # une barre se lit à peu près

    def _vraie(self, r, lues, maintenant):
        """True si tout est vrai, False si une condition est fausse, None si on ne sait pas."""
        etats = [self._une(c, lues, maintenant) for c in r.conditions]
        return False if False in etats else None if None in etats else True

    def _ligne(self, texte):
        """Où ce texte est écrit à l'écran, cherché une seule fois par lecture."""
        if self.lecture is not self.ecran.lignes:
            self.lecture, self.trouves = self.ecran.lignes, {}
        if texte not in self.trouves:
            self.trouves[texte] = ecrit.trouver(texte, self.lecture)
        return self.trouves[texte]

    def _bouton_la(self, n):
        """Ce que le joueur a montré du doigt est-il toujours au même endroit ?"""
        point, motif = self.boutons[n]
        if self.photo is None:
            return False
        ici = decoupe(self.photo, point)
        return ici is not None and float((ici * motif).mean()) >= _BOUTON

    def _endroits(self, image, r, maintenant):
        """Les endroits connus que montre l'écran. Si la réponse n'y change rien depuis longtemps, le robot reprend la main."""
        ici, vus = set(), {n for n, v in self.lieux.items() if 1 - v @ r <= souvenirs.PAREIL}
        if self.pieces:     # pour aller à droite, peu importe que la caméra ait un peu bougé
            vus |= {n for n, s in zip(self.pieces, carte.ressemblances(image, np.stack(list(self.pieces.values())))) if s >= _PIECE}
        if not vus and self.perdu:      # perdu devant un écran voisin, comme un autre onglet du même menu : la réponse la plus proche
            for ecart, n in sorted((1 - v @ r, n) for n, v in self.lieux.items()):
                if ecart <= _VOISIN and (n not in self.boutons or self._bouton_la(n)):
                    vus = {n}
                    break
        for n in self.lieux:
            if n in vus:
                debut, derniere = self.vus.get(n, (maintenant, maintenant))
                if maintenant - derniere > 5:       # il en était parti
                    debut = maintenant
                self.vus[n] = (debut, maintenant)
                if maintenant - debut < _LASSE:
                    ici.add(n)
        return ici

    def _bloque(self, touches, image, maintenant):
        """Vrai si le robot marche depuis un moment devant une image qui ne change pas."""
        if image is None or not any(r.signe == "bloque" or any(c[1] == "bloque" for c in r.avec) for r in self.regles):
            return False
        cote = next((t for p in self.paires for t in p if t in touches), None)
        if cote is None or self.marche is None or self.marche[0] != cote or np.abs(self.marche[1] - image.astype(np.int16)).mean() > 2:
            self.marche = cote and (cote, image.astype(np.int16), maintenant)
            return False
        return maintenant - self.marche[2] >= _COINCE

    def _relu(self, k, r):
        """Pour agir sur un texte, l'écran doit avoir été relu depuis le dernier appui : le message a pu partir."""
        return not r.lit or bool(r.delai) or self.ecran.t > self.dernier.get(k, -1e9) + 0.3

    def _appuyer(self, k, r, maintenant, delai):
        """Un appui toutes les `delai` secondes : bref, répété, ou tenu sans bouger s'il le faut."""
        debut = self.dernier.get(k, -1e9)
        if self.en_cours.get(k, -1e9) <= maintenant:
            if maintenant - debut < delai or not self._relu(k, r):
                return set()
            debut = self.dernier[k] = maintenant
            self.en_cours[k] = maintenant + (r.pendant or r.tenir or (_FOIS * (r.fois - 1) + (_APPUI - 0.5) / 15))
        self.fige |= r.tenir > 0
        if r.fois > 1 and (maintenant - debut) % _FOIS >= (_APPUI - 0.5) / 15:
            return set()
        return set(r.touche.split("+"))

    def _cliquer(self, k, r, maintenant):
        """Pose le curseur sur le texte, puis clique."""
        debut = self.dernier.get(k, -1e9)
        if maintenant - debut >= 0.45:
            ligne = None if r.point else self._ligne(r.cible) if self.ecran and self.ecran.t is not None and maintenant - self.ecran.t < _FRAICHE else None
            if ligne is None and not r.point or maintenant - debut < max(r.delai, _ENTRE_APPUIS) or not self._relu(k, r):
                return set()
            debut = self.dernier[k] = maintenant
            self.vises[k] = r.point or ligne.centre
        self.vise = self.vises[k]
        return {"CLIC_G"} if 0.15 <= maintenant - debut < 0.35 else set()

    def _vers(self, touches, sens):
        """Remplace le déplacement gauche ou droite par celui demandé."""
        utilisee = next((p for p in self.paires if set(p) & touches), self.paire)
        return touches - {t for p in self.paires for t in p} | {utilisee[sens > 0]}

    def appliquer(self, touches, lues, maintenant, ecran=None, image=None):
        """touches : ce que le robot veut faire. ecran : un ecrit.Yeux, si une règle lit l'écran. image : l'écran en 84x84."""
        touches = set(touches)
        self.ecran, self.vise, self.dit = ecran, None, ""
        self.gestes, self.coince = set(touches), self._bloque(touches, image, maintenant)
        if self.lieux:
            r = None if image is None else souvenirs.forme(image)
            self.ici = None if r is None else self._endroits(image, r, maintenant)
        self.debut = maintenant if self.debut is None else self.debut
        for g, d in self.paires:
            if (g in touches) != (d in touches):
                self.paire = (g, d)
                self.sens = (g, d) if g in touches else (d, g)
        self._baisses(lues, maintenant)
        self.fige = False       # une action à tenir demande de ne pas bouger
        ajouts, interdits, fuite, sens, immobile, attendre, clic = set(), set(), None, 0, False, False, set()
        for k, r in enumerate(self.regles):
            if r.genre == "repeter" and r.sens:
                if maintenant - self.dernier.setdefault(k, self.debut) >= r.delai:
                    self.dernier[k], self.jusqua[k] = maintenant, maintenant + r.pendant
                sens = r.sens if maintenant < self.jusqua.get(k, -1e9) else sens
            elif r.genre == "repeter":
                self.dernier.setdefault(k, self.debut)
                ajouts |= self._appuyer(k, r, maintenant, r.delai)
            elif r.genre == "tenir":
                ajouts |= set(r.touche.split("+"))
            elif r.genre == "immobile":
                immobile = True
            elif r.genre == "obeir":
                if ecran and ecran.t is not None and maintenant - ecran.t < _FRAICHE:
                    if self.lecture_ordre is not ecran.lignes:
                        self.lecture_ordre, self.ordre = ecran.lignes, ecrit.touche_demandee(ecran.lignes)
                    if self.ordre or self.en_cours.get(k, 0) > maintenant:
                        self.ordres[k] = self.ordre or self.ordres[k]
                        ajouts |= self._appuyer(k, replace(r, touche=self.ordres[k]), maintenant, _ENTRE_APPUIS)
                        self.dit = f"Le jeu me demande {_nom(self.ordres[k])}, j'obéis."
            elif r.genre == "aller":
                sens = sens or r.sens
            elif r.genre == "duree" and maintenant - self.debut >= r.delai:
                self.arret = str(r)
            elif r.genre == "interdire":
                interdits |= {p[r.sens > 0] for p in self.paires} if r.sens else {r.touche}
            elif r.genre == "si":
                vraie = self._vraie(r, lues, maintenant)
                if r.depuis:
                    if vraie is False:
                        self.debuts.pop(k, None)
                    elif vraie:
                        vraie = maintenant - self.debuts.setdefault(k, maintenant) >= r.depuis
                if r.pendant and r.action != "touche":
                    if vraie and not self.etait.get(k):     # une seule fois, quand ça devient vrai
                        self.jusqua[k] = maintenant + r.pendant
                    self.etait[k] = self.etait.get(k) if vraie is None else vraie
                    vraie = maintenant < self.jusqua.get(k, -1e9)
                if vraie and r.lit and (r.maintenir or r.action in ("aller", "reculer", "immobile", "attendre", "interdire")) and not r.pendant:
                    # Une action qui dure s'arrête dès que le message part, sans attendre la prochaine lecture.
                    vraie = all(ecran.encore_la(self._ligne(c[0])) for c in r.conditions if c[1] == "texte")
                encore = self.en_cours.get(k, 0) > maintenant and (r.tenir or r.pendant or r.fois > 1)
                if vraie and r.lit:
                    self.dit = str(r)
                if r.action in ("seulement", "que") and vraie is False:
                    if not (r.tenir and self.en_cours.get(k, 0) > maintenant):
                        interdits.add(r.touche)
                if r.action == "cliquer":
                    if vraie or maintenant - self.dernier.get(k, -1e9) < 0.45:
                        clic |= self._cliquer(k, r, maintenant)
                elif r.action == "touche" and r.maintenir:
                    ajouts |= set(r.touche.split("+")) if vraie else set()
                elif r.action in ("touche", "seulement") and (vraie or encore):
                    ajouts |= self._appuyer(k, r, maintenant, r.delai or (_ENTRE_SOINS if r.tenir else _ENTRE_APPUIS))
                elif not vraie:
                    continue
                elif r.action == "arreter":
                    self.arret = str(r)
                elif r.action == "reculer":
                    fuite = fuite or self.fuite or (self.sens and self.sens[1])
                elif r.action == "aller":
                    sens = r.sens       # plus précis qu'un « va toujours à droite »
                elif r.action == "immobile":
                    immobile = True
                elif r.action == "attendre":
                    attendre = True
                elif r.action == "interdire":
                    interdits |= {p[r.sens > 0] for p in self.paires} if r.sens else {r.touche}
        self.fuite = fuite      # on garde le même sens tant que ça dure
        if fuite:
            touches -= {t for p in self.paires if fuite in p for t in p}
            touches.add(fuite)
        elif sens:
            touches = self._vers(touches, sens)
        if immobile or self.fige:
            touches -= _IMMOBILE
        touches |= ajouts
        if self.vise:           # le curseur va vers le texte : pas d'autre clic en route
            touches = touches - CLICS | clic
        if attendre:
            touches, self.vise = set(), None
        touches -= interdits    # les interdits passent en dernier : ils gagnent toujours
        for k, r in enumerate(self.regles):
            if r.genre == "espacer" and r.touche in touches:
                if r.touche not in self.avant:
                    if maintenant - self.dernier.get(k, -1e9) < r.delai:
                        touches.discard(r.touche)
                    else:
                        self.dernier[k] = maintenant
        self.avant = set(touches)
        return touches
