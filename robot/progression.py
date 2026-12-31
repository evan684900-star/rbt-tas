"""Ce que le robot sait, comment il progresse, et ce qu'il faudrait lui montrer ensuite."""
import json

from . import analyses, combat, reglages, sessions
from .analyses import format_duree, nombre
from .touches import etiquette

ASSEZ = 600         # secondes de jeu à partir desquelles il a de quoi travailler
RARE = 15           # en dessous de ce nombre d'appuis, une touche s'apprend mal
FLOU = 0.6          # note en dessous de laquelle le robot ne reproduit pas bien une touche


def _journal(jeu):
    return sessions.dossier_jeu(jeu) / "progres.json"


def lire(jeu):
    """Les entraînements passés, du plus ancien au plus récent."""
    try:
        r = json.loads(_journal(jeu).read_text(encoding="utf8"))
        return [e for e in r if isinstance(e, dict)] if isinstance(r, list) else []
    except (OSError, ValueError):
        return []


def noter(jeu, **entree):
    f = _journal(jeu)
    f.parent.mkdir(parents=True, exist_ok=True)
    tmp = f.with_suffix(".tmp")
    tmp.write_text(json.dumps((lire(jeu) + [entree])[-200:], ensure_ascii=False), encoding="utf8")
    tmp.replace(f)


def _parties(liste, auteur):
    """Les vraies parties de ce joueur : ni garde, ni bot expert, ni essai de quelques secondes."""
    return [s for s in liste if s["auteur"] == auteur and not s["expert"] and not s["garde"] and s["duree"] >= 10]


def courbes(liste):
    """{mesure: {auteur: [(date, valeur)]}} : coups et scores par minute, partie après partie."""
    r = {}
    for auteur in ("humain", "robot"):
        for s in _parties(liste, auteur):
            v = {"Coups reçus par minute": analyses.coups_minute([s])}
            v.update({f"{i['nom']} par minute": analyses.gain_minute([s], i["nom"]) for i in s["infos"] if i["role"] == "score"})
            if s.get("combat"):
                v["Coups donnés par minute"] = combat.par_minute([s])
            for nom, x in v.items():
                if x is not None:
                    r.setdefault(nom, {}).setdefault(auteur, []).append((s["date"], round(x, 2)))
    return r


def records(liste):
    """Les meilleures performances de chacun, en phrases."""
    r = []
    mesures = {"Plus longue série sans coup": (analyses.sans_coup, format_duree)}
    for nom in dict.fromkeys(i["nom"] for s in liste for i in s["infos"] if i["role"] == "score"):
        mesures[f"Meilleur « {nom} »"] = (lambda s, n=nom: max((max(i["chrono"]) for i in s["infos"] if i["nom"] == n), default=None), nombre)
    if any(s.get("combat") for s in liste):
        mesures["Plus bel enchaînement"] = (lambda s: s["combat"]["serie"] if s.get("combat") else None, lambda v: f"{v} coups")
    for titre, (mesure, ecrire) in mesures.items():
        dits = []
        for auteur, qui in (("humain", "toi"), ("robot", "le robot")):
            v = [x for x in map(mesure, _parties(liste, auteur)) if x is not None]
            if v:
                dits.append(f"{ecrire(max(v))} pour {qui}")
        if dits:
            r.append(f"{titre} : {', '.join(dits)}.")
    return r


def verdict(note, appuis):
    if note is None:
        return "Pas encore vérifiée"
    if note >= 0.8:
        return "Bien apprise"
    if appuis < RARE:
        return "Trop peu d'exemples"
    return "Correcte" if note >= FLOU else "Encore floue"


def conseils(liste, notes=None, vues=None, vie=False, maxi=4):
    """Ce qui aiderait le plus le robot, du plus utile au moins utile.

    notes : {touche: (note, appuis montrés)}. vues : images étudiées au dernier entraînement, None sans cerveau.
    """
    r = []
    montrees = sum(s["images_humaines"] / s["ips"] for s in liste)
    if not montrees:
        return ["Montre-moi une première partie avec « Regarde-moi jouer »."]
    if vues is None:
        r.append("Lance « Entraîne-toi » : je n'ai encore rien étudié.")
    elif sum(s["images_humaines"] for s in liste) > vues:
        r.append("Lance « Entraîne-toi » : tu m'as montré du nouveau depuis la dernière fois.")
    if montrees < ASSEZ:
        r.append(f"Montre-moi plus de jeu : j'ai {format_duree(montrees)} à étudier, vise {format_duree(ASSEZ)}.")
    if not vie:
        r.append("Entoure ta vie avec « Montrer des infos à l'écran » : sans elle, je ne sais pas quand je prends un coup.")
    toi, moi = _parties(liste, "humain"), _parties(liste, "robot")
    a, b = analyses.coups_minute(toi), analyses.coups_minute(moi)
    if a is not None and b is not None and b > 1.5 * a and b - a >= 1:
        r.append(f"Je prends {nombre(b, 1)} coups par minute, contre {nombre(a, 1)} pour toi. Quand je me mets en danger, reprends "
                 f"la main avec {reglages.touche('reprise')} : ces corrections comptent triple.")
    elif len(moi) >= 3 and not any(s["images_humaines"] for s in moi):
        r.append(f"Pendant que je joue, appuie sur {reglages.touche('reprise')} dès que je fais n'importe quoi et montre-moi : ces corrections "
                 "comptent triple.")
    c = combat.conseil(toi, moi)
    if c:
        r.append(c)
    notes = notes or {}
    rares = sorted((n, nom) for nom, (note, n) in notes.items() if n < RARE and (note is None or note < 0.8))
    if rares:
        noms = ", ".join(f"{etiquette(nom)} ({n} fois)" for n, nom in rares[:3])
        r.append(f"Sers-toi plus souvent de ces touches, je les ai trop peu vues : {noms}.")
    flous = sorted((note, nom) for nom, (note, n) in notes.items() if note is not None and note < FLOU and n >= RARE)
    if flous:
        r.append(f"Je ne comprends pas bien quand tu presses {' et '.join(etiquette(nom) for _, nom in flous[:2])}. Si ça dépend d'un "
                 "chiffre ou d'une barre à l'écran, entoure-la pour moi.")
    return r[:maxi] or [f"Rien ne me manque pour l'instant. Laisse-moi jouer et corrige-moi avec {reglages.touche('reprise')}."]
