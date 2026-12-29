"""Les consignes écrites par le joueur : « n'appuie jamais sur E », « si ma vie passe sous 30, recule ».

Le robot ne comprend pas le français : il reconnaît quelques tournures, une par ligne, et dit
clairement ce qu'il a compris ou non. Les consignes corrigent ses décisions pendant qu'il joue.
"""
import difflib
import re
from dataclasses import dataclass

from . import experts, infos, missions, sessions
from .objets import _simple
from .touches import TOUCHES, etiquette

EXEMPLES = """n'appuie jamais sur E
pas plus d'un E toutes les 10 secondes
appuie sur R toutes les 30 secondes
si ma vie passe sous 30, recule
si munitions = 0, appuie sur R
quand je prends un coup, saute
soigner = H
soigne-toi quand tu es blessé"""
EXEMPLES_ACTIONS = """attaque sans arrêt
soigne-toi quand tu es blessé
quand je prends un coup, esquive
si je suis presque mort, recule et n'attaque pas
n'utilise jamais la griffe
va à droite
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
_ETATS = [(r"m'attaque|\b(?:touch|frapp|tap|attaqu)er\b|(?:pren[ds]*|pris|recu|recoi[st]|subi[st]*|perd[s]*)\b.*\b(?:coups?|degats?|vie|pv|hp)\b|\bvie (?:baisse|diminue)\b|\b(?:me |m'|te |t')(?:\w+ )?(?:touche|frappe|tape)\b", "coup", 0.0),
          (r"presque (?:plus de vie|mort)|va(?:is|s)? mourir|pres de mourir|en train de mourir", "<", 20.0),
          (r"a moitie|moitie de", "<", 50.0),
          (r"peu de vie|plus beaucoup de vie|vie (?:(?:n'|ne )?(?:est|soit|devient) )?(?:pas )?(?:tres )?bas|manque de vie", "<", 30.0),
          (r"\bplus (?:du tout )?de vie", "<", 10.0),
          (r"\bbless", "<", 60.0), (r"pleine? (?:de )?vie|vie (?:(?:n'|ne )?(?:est|soit|redevient|devient) )?(?:pas )?(?:pleine|au max)|toute (?:ma|ta|sa) vie|pleine forme", ">", 90.0)]
_NOMBRES = {"une": 1, "un": 1, "deux": 2, "trois": 3, "quatre": 4, "cinq": 5, "six": 6, "dix": 10, "quinze": 15, "vingt": 20,
            "trente": 30, "quarante": 40, "cinquante": 50, "soixante": 60}
_ORDRES = (r"(?:il )?(?:ne )?faut|pas d|sans\b|surtout|plus d|tu\b|evite|jamais|interdi|(?:tu )?(?:te |t')?(?:soigne|enfui|arrete)|recule|fuis|fuit|enfuis|arrete|stop|appuie|utilise|clique|tire\b|saute|va\b|reste\b|ne\b|n'|bouge|soigne|esquive|attaque")
_RACCOURCIS = [(r"^(?:(?:genre|bah|ben|bon|nan|non|ok|alors|mais|et|donc|puis|surtout),? )+(?=\w)", ""), (r"\bvie elle\b", "vie"),
               (r"\bt(?:em)?ps? en t(?:em)?ps?\b", "temps en temps"), (r"\bjamai\b", "jamais"), (r"\bar+et+e(s?)\b", r"arrete\1"),
               (r"\bdemi[- ]tour\b", "demi-tour"), (r"\bta (?=peu|plus|presque|moins|\d)", "t'as "),
               (r"\bj(?:me|m')\s?", "je me "), (r"\b(?:a )?chaque fois qu", "quand qu"), (r"\bquand que? ?'?", "quand "),
               (r"\bs'il", "si il"), (r"\b(lorsqu|des qu|tant qu)'", r"\1e "), (r"\bbcp\b", "beaucoup"), (r"\bsi jamais\b", "si"),
               # « n'arrête pas de », « n'oublie pas de » : deux négations qui veulent dire oui
               (r"\b(?:ne |n')?(?:t')?arretes? (?:pas|jamais) (?:de |d')(.+)", r"\1 sans arret"), (r"\b(?:ne |n')?oublies? (?:pas|jamais) (?:de |d')", ""),
               (r"\btt?(?:es|s)? (?=les\b)", "toutes "), (r"\ba+t+a[kc]+(?:es?|er)?\b", "attaque"), (r"\b(?:kan|qd|kand)\b", "quand"), (r"\btlt\b|\btt? le tps\b", "tout le temps"),
               (r"\btj(?:r|rs|s)\b", "toujours"), (r"\bjms\b", "jamais"), (r"\b(?:une )?demi[- ]heure\b", "30 minutes"),
               (r"\bune heure\b", "1 heure"), (r"\b(\d+) ?h\b(?! ?\d)", r"\1 heure")]
_CONNUS = {"mourir", "evites", "droit", "sautes", "recules", "attaques", "esquives", "touches", "toute", "tombe", "passes", "interdit", "vitesse", "attaque", "attaquer", "esquive", "esquiver", "saute", "sauter", "recule", "reculer", "soigne", "soigner", "griffe", "vision",
           "interagis", "interagir", "toutes", "jamais", "appuie", "utilise", "arrete", "secondes", "seconde", "minutes", "minute",
           "droite", "gauche", "quand", "passe", "presque", "blesse", "munitions", "monstres", "temps", "arret", "souvent", "pendant",
           "clique", "touche", "suspens", "immobile", "pieges", "explore", "bouge", "bouges", "bouger", "jouer", "avance", "lorsque",
           "alors", "toujours", "parfois", "niveau", "coups", "apres", "encore", "sinon", "parce", "prends", "prend", "perds",
           "fleche", "parer", "parle", "course", "courir", "marche", "depasse", "dessus", "dessous", "plein", "pleine", "moitie"}
_IMMOBILE = {"Q", "D", "A", "Z", "S", "W", "GAUCHE", "DROITE", "HAUT", "BAS", "ESPACE", "MAJ"}
_ENTRE_SOINS = 5.0    # secondes entre deux actions à tenir
_APRES_COUP = 1.0     # secondes pendant lesquelles un coup reçu compte
_APPUI = 3            # images pendant lesquelles une touche demandée reste enfoncée
_ENTRE_APPUIS = 1.0   # secondes entre deux appuis tant que la condition dure
_DUREE = r"(\d+(?:[.,]\d+)?)\s*(secondes?|sec|s|minutes?|min|mn)\b"
_POURQUOI = re.compile(r"\s*[,;:(]?\s*\b(?:parce qu|car\b|puisqu|sinon\b|comme ca\b|pour (?:pas|ne|eviter|que)\b|afin\b).*$")


@dataclass
class Regle:
    genre: str                # interdire, espacer, repeter, tenir, aller, duree, definir ou si
    touche: str = None
    delai: float = 0.0
    info: str = None          # nom de la zone surveillée
    signe: str = "<"
    seuil: float = 0.0
    action: str = None        # touche, interdire, seulement, que, aller, immobile, reculer ou arreter
    barre: bool = False       # une barre se lit en pour cent
    sens: int = 0             # 1 vers la droite, -1 vers la gauche
    tenir: float = 0.0        # secondes à garder la touche enfoncée, sans bouger

    def __str__(self):
        t = etiquette(self.touche) if self.touche else ""
        cote = "la droite" if self.sens > 0 else "la gauche"
        tenue = f" et je le garde enfoncé {self.tenir:g} s sans bouger" if self.tenir else ""
        if self.genre == "definir":
            return f"Quand tu écris « {self.info} », c'est {t}."
        if self.genre == "duree":
            return f"Je m'arrêterai après {self.delai / 60:g} min." if self.delai >= 60 else f"Je m'arrêterai après {self.delai:g} s."
        if self.genre == "tenir":
            return f"Je garderai toujours {t} enfoncé."
        if self.genre == "aller":
            return f"J'irai toujours vers {cote}, même si ça me bloque."
        if self.genre == "interdire" and self.sens:
            return f"Je n'irai jamais vers {cote}."
        if self.genre == "interdire":
            return f"Je n'utiliserai jamais {t}."
        if self.genre == "espacer":
            return f"{t} : pas plus d'une fois toutes les {self.delai:g} secondes."
        if self.genre == "repeter":
            return f"J'appuierai sur {t}{tenue} toutes les {self.delai:g} secondes."
        rythme = f" toutes les {self.delai:g} secondes" if self.delai else ""
        quoi = {"touche": f"j'appuie sur {t}{tenue}{rythme}", "interdire": f"je ne vais pas vers {cote}" if self.sens else f"je n'utilise pas {t}", "immobile": "je ne bouge plus",
                "seulement": f"j'appuie sur {t}{tenue}, et jamais autrement", "que": f"j'ai le droit d'utiliser {t}, et jamais autrement",
                "aller": f"je vais vers {cote}", "reculer": "je pars dans l'autre sens", "arreter": "je m'arrête"}[self.action]
        if self.signe == "coup":
            return f"Quand « {self.info} » vient de baisser, {quoi}."
        sens = {"<": "sous", ">": "au-dessus de", "=": "à"}[self.signe]
        return f"Si « {self.info} » est {sens} {self.seuil:g}{' %' if self.barre else ''}, {quoi}."


def _touche_citee(t):
    """La touche nommée dans ce bout de phrase, ou None."""
    for nom, cle in _NOMMEES.items():
        if re.search(rf"\b{re.escape(nom)}\b", t):
            return cle
    if re.search(r"\bcli(?:c|qu\w+)\b.*\bdroit\b", t):
        return "CLIC_D"
    m = re.search(r"\bpas\s+([b-xz0-9])\b(?!')", t) or re.match(r"([a-z0-9]) (?=tou|souvent|parfois|de temps|sans arret|\d+ fois|interdit|jamais)", t)
    if m:
        return m[1].upper()
    # Une lettre seule n'est une touche qu'après un mot qui l'annonce : « il y a » ne parle pas de la touche A.
    m = re.search(r"\b(?:sur|touche|jamais|jamais au|avec|pas de|plus de|plus d'un|un|le|la|du|(?:plus|moins) de \d+)\s+[\"'«]?\s*([a-z]|[0-9](?! ?(?:fois|[a-z]\b)))\b(?!')", t)
    return m[1].upper() if m and m[1].upper() in TOUCHES else None


def _delai(t):
    m = re.search(rf"(?:tou(?:te)?s les|chaque) {_DUREE}", t)
    if m:
        return float(m[1].replace(",", ".")) * (60 if m[2].startswith("m") else 1)
    m = re.search(r"(\d+) (?:fois|[a-z]|\w+) par (seconde|minute)", t)
    if m and int(m[1]):
        return (60 if m[2] == "minute" else 1) / int(m[1])
    return next((d for motif, d in _FREQUENCES if re.search(motif, t)), None)


def _condition(t, zones):
    """« ma vie passe sous 30 » -> les champs de la règle, ou un texte qui explique le problème."""
    if re.search(r"\b(?:sauf|personne|rien)\b|\bplus$", t):
        return "Je ne suis pas sûr de comprendre cette condition : dis-la plus simplement, comme « si ma vie passe sous 30 »."
    if re.search(r"\bet\b|\bou\b|\bmais\b", t):
        return "Une seule condition par phrase : écris une ligne pour chacune."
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
    if re.search(r"\bpas\b|\bjamais\b|\bsans\b|\bsauf\b|\b(?:ne|n')\b.*\bplus\b(?! de vie)", t):
        faux = not faux
    for motif, signe, seuil in _ETATS:
        if re.search(motif, t) and not re.search(r"\d", t):
            if vie is None:
                return "Il faut que je voie ta vie : montre-la-moi d'abord avec « Montrer des infos à l'écran »."
            if signe == "coup" and faux:
                return "Je sais réagir à un coup, pas à l'absence de coup."
            if signe != "coup" and vie.type != "barre":
                return f"Ta vie est un nombre, dis-moi lequel : « si {vie.nom.lower()} passe sous 30, recule »."
            return {"info": vie.nom, "signe": _CONTRAIRE[signe] if faux else signe, "seuil": seuil, "barre": vie.type == "barre"}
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
    trouvee = max((z for z in zones if re.search(rf"\b{re.escape(_simple(z.nom))}\b", t)), key=lambda z: len(z.nom), default=None)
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
    parts = re.split(r"\bet\b|\bpuis\b|\bou\b|,(?!\d)", t)
    # « sur J et K » : après le « et », la lettre est seule
    parts = parts[:1] + [re.sub(r"^\s*([a-z0-9])\b(?!')", r"sur \1", p) for p in parts[1:]]
    return len({a for a in (_action(p, connues) or (re.search(_RECULER, p) and "reculer") or _sens(p) for p in parts) if a}) > 1


_COMBINAISON = re.compile(r"\b(?:maj|shift|ctrl|control|alt)\b\s*(?:\+|clic|et\b)")
# « ne tire pas sur les poules » : la cible change tout, et je ne sais pas la reconnaître
_CIBLE = re.compile(r"\b(?:tir|attaqu|frapp|tap|visa?|visi)\w*\b.*\b(?:sur|contre) (?:les|des|une?|la|le|l') ?(?!touche|fleche|barre)[a-z]{3,}")


def _hors_portee(t):
    """Ce que le robot ne sait pas faire, dit clairement ; None si tout va bien."""
    if re.search(r"\w.*\bsans\b(?! arret)", t):
        return "Une seule chose par phrase : écris « va à droite » sur une ligne, « ne saute jamais » sur une autre."
    if _COMBINAISON.search(t):
        return "Une seule touche à la fois : je ne sais pas faire les combinaisons."
    if re.search(r"\bun peu\b|\bvers (?:l'|le |la )?(?:arriere|avant|haut|bas)\b", t):
        return "Je ne sais pas doser ni viser une direction en faisant ça : montre-le-moi en jouant."
    if re.search(r"\b(?:gaspill|econom|conserv|gard(?!.*enfonc))\w*", t):
        return "Dis-moi plutôt à quel rythme : « pas plus d'une fois toutes les 10 secondes »."
    return _MONTRE if _CIBLE.search(t) else None


def _faire(t, c, connues):
    """La règle « si la condition c est vraie, fais t »."""
    if _hors_portee(t):
        return _hors_portee(t)
    if re.search(rf"\bsauf\b.+|\b{_SI}\b", t):
        return "Une seule condition par phrase : écris une ligne pour chacune."
    if re.search(r"\bplus d|^(?!.*\b(?:ne|n')).*\bplus$", t) and not re.search(r"\bbouge", t):
        return "« Plus de » veut dire deux choses : écris « n'attaque pas » ou « attaque »."
    if _plusieurs(t, connues):
        return "Une seule action par phrase, ou mets la condition au début : « si ma vie passe sous 30, recule et saute »."
    m = re.match(r"(.*?)\s*\b(seulement|uniquement|que|qu'|sauf)$", t)
    if m:
        a, non = _action(m[1], connues), re.search(r"\bne\b|\bn'|\bpas\b|\bjamais\b", m[1])
        if a is None:
            return "Je n'ai pas compris quoi faire : cite une touche ou une action."
        if m[2] == "sauf" and not non:
            return Regle("si", a[0], action="interdire", **c)
        return Regle("si", a[0], action="que" if non or m[2] in ("que", "qu'") else "seulement", tenir=0.0 if non else a[1], **c)
    if re.search(r"\b(?:deux|trois|double|triple|\d+) (?:fois|saut)|\bpendant\b", t):
        return "Je ne sais pas compter ni chronométrer une action : écris juste l'action."
    if re.search(r"\b(?:arrete|arretes|stop|stoppe)\b(?! d)", t):
        if re.search(r"\bpas\b|\bjamais\b", t):
            return "Je ne m'arrête pas tout seul, pas besoin de l'écrire."
        return Regle("si", action="arreter", **c)
    if re.search(r"\bimmobile\b|\b(?:arrete|evite)[sr]? de (?:bouger|marcher|avancer)\b|\b(?:bouge|bouger|bouges)\b.*\b(?:pas|plus)\b", t):
        return Regle("si", action="immobile", **c)
    a, sens = _action(re.sub(rf"(?:tou(?:te)?s les|chaque) {_DUREE}", "tout", t), connues), _sens(t)
    if _NEGATION.search(t):
        if sens:
            return Regle("si", action="interdire", sens=sens, **c)
        return (Regle("si", a[0], action="interdire", **c) if a else
                "Cite la touche ou l'action à éviter : « si ma vie passe sous 30, n'appuie pas sur E ».")
    if re.search(_RECULER, t):
        return Regle("si", action="reculer", **c)
    if sens:
        return Regle("si", action="aller", sens=sens, **c)
    return (Regle("si", a[0], _delai(t) or 0.0, action="touche", tenir=a[1], **c) if a else
            "Je n'ai pas compris quoi faire : cite une touche, une action, « recule » ou « arrête-toi ».")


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
        if k and not isinstance(_condition(m[1][:k].strip(), zones), str):
            return m[1][:k].strip(), m[1][k:]
    return None, None


def comprendre(ligne, zones=(), connues=None):
    """Une ligne écrite par le joueur : renvoie une Regle, ou un texte qui dit ce qui coince."""
    if len(ligne) > 300:
        return "C'est trop long pour moi : écris une phrase courte par ligne."
    connues = connues or {}
    t = _nettoyer(ligne, " ".join([_simple(z.nom) for z in zones] + list(connues)))
    m = re.match(r"(?:pour |le mot )?[\"«]?\s*([a-z][a-z' -]{2,24}?)\s*[\"»]?\s*(=|:|,? c'est)\s*(.+)$", t)
    if m and not re.search(rf"\b{_SI}\b", t):
        reste = re.sub(r"^(?:(?:sur|la|le|touche)\b\s*)+", "", m[3]).strip("\"'« »")
        touche = _NOMMEES.get(reste) or (reste.upper() if len(reste) == 1 and reste.upper() in TOUCHES else None)
        if touche:
            return Regle("definir", touche, info=m[1].strip())
        if m[2] == "=":
            return f"Quelle touche ? Par exemple « {m[1].strip()} = J »."
    condition, faire = _separer(t, connues, zones)
    if condition:
        c = _condition(condition, zones)
        return c if isinstance(c, str) else _faire(faire, c, connues)
    if re.match(rf"{_SI}\b", t):
        return "Mets une virgule entre la condition et ce que je dois faire."
    if _hors_portee(t):
        return _hors_portee(t)
    if re.search(r"premi?eres? (?:secondes?|minutes?)|\b(?:minutes?|heures?) et (?:demie?|quart|\d+)", t):
        return "Je ne sais pas faire ça. Pour la durée, écris un seul nombre : « joue pendant 90 minutes »."
    if re.search(r"\b(?:double|triple) saut", t):
        return "Je ne sais pas enchaîner deux sauts exprès : ça, montre-le-moi en jouant."
    m = re.search(rf"\b(?:arrete|stop|joue|jouer)\b(?:.*?\b(?:apres|pendant|dans|au bout de|plus de|max|maximum))?\s+{_DUREE}", t)
    if m and re.search(r"\bpuis\b(?!.*\b(?:arrete|stop))", t):
        return "Après la durée, je m'arrête, c'est tout ce que je sais faire."
    if m:
        return Regle("duree", delai=float(m[1].replace(",", ".")) * (60 if m[2].startswith("m") else 1))
    delai, sens, non = _delai(t), _sens(t), _NEGATION.search(t)
    a = _action(re.sub(rf"(?:tou(?:te)?s les|chaque) {_DUREE}", "tout", t), connues)
    if re.search(rf"\bpendant {_DUREE}", t):
        return "Je ne sais pas chronométrer une action. Écris plutôt « toutes les 5 secondes »."
    if re.search(r"\b(?:trop|moins|plus) (?:souvent|vite)\b|\btrop\b|\bmoins$", t):
        return "Souvent comment ? Donne-moi un nombre : « pas plus d'une fois toutes les 5 secondes »."
    if _plusieurs(t, connues):
        return "Une seule action par phrase, s'il te plaît : écris une ligne pour chacune."
    if non and _INVISIBLE.search(t):
        return _MONTRE
    if sens and re.search(r"\bun peu\b|\bplus a\b", t):
        return "Je ne sais pas doser : écris « va à droite », ou montre-le-moi en jouant."
    if sens and non and delai:
        return "Écris « ne va jamais à gauche », ou ajoute une condition sur ta vie."
    if sens and delai in (None, _SANS_ARRET):
        return Regle("interdire" if non else "aller", sens=sens)
    if a is None:
        return (_MONTRE if _INVISIBLE.search(t) else
                "Je n'ai pas compris. Cite une touche ou une action, ou regarde les exemples.")
    touche, tenir = a
    if delai:
        limite = re.search(r"\b(?:(?:pas|jamais) plus|plus d'(?:une?|1)|max|maximum|au plus)\b", t)
        if non and not limite:      # « n'attaque pas tout le temps » : ni jamais, ni combien
            return f"À quel rythme ? Par exemple « pas plus d'un {etiquette(touche)} toutes les 5 secondes », ou « jamais {etiquette(touche)} »."
        if delai == _SANS_ARRET and touche in {"MAJ", "CTRL"} and not limite:
            return Regle("tenir", touche)
        return Regle("espacer", touche, delai) if limite else Regle("repeter", touche, delai, tenir=tenir)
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
    for p in re.split(r"(?<=[a-zA-Zéè%])[.;!]\s+(?=\S)", ligne):
        m = re.match(r"(\s*(?:si|quand|dès que|des que|lorsque|tant que|qd|kan)\s.+?(?:,|\balors\b)\s*)(.+)$", p, re.IGNORECASE)
        # « sinon attaque » est un ordre ; « parce que sinon je perds » ou « sinon tu meurs », une explication
        autre = m and re.search(r"\s*,?\s*(?<!que )(?<!car )\bsinon\b,?\s*(?!\s|je\b|j'|on\b|ça\b|ca\b|c'|tu (?:meurs|perds|vas)\b)(.+)$", m[2], re.IGNORECASE)
        if autre:
            yield from _phrases(m[1] + m[2][:autre.start()])
            yield re.sub(r"^(\s*\w+(?: que)?\s+)", r"\1faux que ", m[1], count=1) + autre[1]
        elif m and not _POURQUOI.search(_simple(p)) and not re.search(r"\bsauf\b", m[2], re.IGNORECASE):
            yield from (m[1] + x for x in re.split(r"\s*,\s*(?:et\s+|puis\s+)?|\s+(?:et|puis)\s+", m[2]) if x)
        else:
            yield p


def lire(texte, zones=(), connues=None):
    """[(phrase, Regle ou explication)]. `connues` : les actions du jeu ; « attaquer = J » en ajoute pour toute la liste."""
    phrases = [p.strip() for l in texte.splitlines() for p in _phrases(l) if p.strip()]
    lues = [(p, comprendre(p, zones, connues)) for p in phrases]
    ajoutees = {r.info: r.touche for _, r in lues if isinstance(r, Regle) and r.genre == "definir"}
    return [(p, comprendre(p, zones, {**ajoutees, **(connues or {}), **ajoutees})) for p in phrases] if ajoutees else lues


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


class Consignes:
    """Corrige les touches choisies par le robot. `arret` se remplit s'il doit s'arrêter."""

    def __init__(self, regles, marche=("Q", "D")):
        self.paires = [marche, ("GAUCHE", "DROITE")]
        self.paire = marche     # dernières touches de déplacement utilisées
        self.regles, self.arret = [r for r in regles if isinstance(r, Regle)], None
        self.dernier = {}       # numéro de règle -> moment du dernier appui
        self.en_cours = {}      # numéro de règle -> moment où relâcher
        self.fuite = None       # touche tenue pour s'éloigner
        self.sens = None        # dernière touche gauche ou droite du robot
        self.avant, self.debut = set(), None
        self.vies, self.coup = {}, {}   # nom de l'info -> dernière valeur, moment de la dernière baisse

    @classmethod
    def du_jeu(cls, jeu, taille=(1920, 1080)):
        return cls([r for _, r in lire(charger(jeu), infos.a_surveiller(jeu, taille), actions(jeu))], missions.touches_marche(jeu))

    def _baisses(self, lues, maintenant):
        for nom in {r.info for r in self.regles if r.signe == "coup"}:
            v = lues.get(nom)
            if v is None:
                continue
            avant, self.vies[nom] = self.vies.get(nom), v
            if avant is not None and avant - v > (0.03 if v <= 1 and avant <= 1 else 0.5):
                self.coup[nom] = maintenant

    def _vraie(self, r, lues, maintenant):
        if r.signe == "coup":
            return maintenant - self.coup.get(r.info, -1e9) < _APRES_COUP
        v = lues.get(r.info)
        if v is None:           # info cachée ou illisible : dans le doute, on ne fait rien
            return False
        v = v * 100 if r.barre else v
        return v < r.seuil if r.signe == "<" else v > r.seuil if r.signe == ">" else abs(v - r.seuil) < (2 if r.barre else 0.01)   # une barre se lit à peu près

    def _appuyer(self, k, r, maintenant, delai):
        """Un appui toutes les `delai` secondes : bref, ou tenu sans bouger s'il le faut."""
        if self.en_cours.get(k, -1e9) > maintenant:
            self.fige |= r.tenir > 0
            return {r.touche}
        if maintenant - self.dernier.get(k, -1e9) >= delai:
            self.dernier[k], self.en_cours[k] = maintenant, maintenant + (r.tenir or (_APPUI - 0.5) / 15)
            self.fige |= r.tenir > 0
            return {r.touche}
        return set()

    def _vers(self, touches, sens):
        """Remplace le déplacement gauche ou droite par celui demandé."""
        utilisee = next((p for p in self.paires if set(p) & touches), self.paire)
        return touches - {t for p in self.paires for t in p} | {utilisee[sens > 0]}

    def appliquer(self, touches, lues, maintenant):
        touches = set(touches)
        self.debut = maintenant if self.debut is None else self.debut
        for g, d in self.paires:
            if (g in touches) != (d in touches):
                self.paire = (g, d)
                self.sens = (g, d) if g in touches else (d, g)
        self._baisses(lues, maintenant)
        self.fige = False       # une action à tenir demande de ne pas bouger
        ajouts, interdits, fuite, sens, immobile = set(), set(), None, 0, False
        for k, r in enumerate(self.regles):
            if r.genre == "repeter":
                self.dernier.setdefault(k, self.debut)
                ajouts |= self._appuyer(k, r, maintenant, r.delai)
            elif r.genre == "tenir":
                ajouts.add(r.touche)
            elif r.genre == "aller":
                sens = sens or r.sens
            elif r.genre == "duree" and maintenant - self.debut >= r.delai:
                self.arret = str(r)
            elif r.genre == "interdire":
                interdits |= {p[r.sens > 0] for p in self.paires} if r.sens else {r.touche}
            elif r.genre == "si":
                vraie = self._vraie(r, lues, maintenant)
                if r.action in ("seulement", "que") and not vraie and (r.signe == "coup" or lues.get(r.info) is not None):
                    if not (r.tenir and self.en_cours.get(k, 0) > maintenant):
                        interdits.add(r.touche)
                if r.action in ("touche", "seulement") and (vraie or r.tenir and self.en_cours.get(k, 0) > maintenant):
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
