"""Le bilan d'un duel : qui touche, avec quoi, combien de fois, et qui gagne."""
import numpy as np

from .analyses import format_duree, nombre
from .touches import etiquette
from .vie import _boucher, coups

PORTEE = 0.7        # secondes entre l'appui et la vie qui baisse en face
SERIE = 2.0         # secondes entre deux coups d'un même enchaînement
VIDE_DUEL = 0.04    # en dessous de cette part de vie, le combattant est au tapis
MARCHE = {"GAUCHE", "DROITE", "HAUT", "BAS", "Z", "Q", "S", "D", "W", "A"}


def _ko(vie):
    """Moments où une vie tombe à zéro après avoir été haute."""
    v = _boucher(np.asarray(vie, float))
    if len(v) < 12 or not np.isfinite(v).any() or np.nanpercentile(v, 98) <= 0:
        return []
    v = np.nan_to_num(v / np.nanpercentile(v, 98))
    r, debout, bas = [], False, 0
    for i, x in enumerate(v):
        if x > 0.3:
            debout, bas = True, 0
        elif x <= VIDE_DUEL:
            bas += 1
            if debout and bas >= 4:
                r.append(i - 3)
                debout = False
        else:
            bas = 0
    return r


def analyser(vie, ennemi, touches, segments, noms, ips, vie_nombre=False, ennemi_nombre=False):
    """vie peut valoir None. Renvoie un dictionnaire prêt à écrire en JSON."""
    touches = np.asarray(touches) > 0
    avant = np.vstack([np.zeros_like(touches[:1]), touches[:-1]])
    avant[1:][np.asarray(segments)[1:] != np.asarray(segments)[:-1]] = False
    debuts = touches & ~avant
    donnes = [i for i, _ in coups(ennemi, ennemi_nombre)]
    recus = [] if vie is None else [i for i, _ in coups(vie, vie_nombre)]
    portee = round(PORTEE * ips)
    par_touche = {}
    for j, nom in enumerate(noms):
        appuis = np.flatnonzero(debuts[:, j])
        if nom in MARCHE or not len(appuis):
            continue
        par_touche[nom] = {"appuis": len(appuis), "touche": 0}
    for i in donnes:        # chaque coup donné revient à la dernière touche d'action pressée juste avant
        k = max(0, i - portee)
        dernier = max(((np.flatnonzero(debuts[k: i + 1, j]).max(initial=-1), nom) for j, nom in enumerate(noms) if nom in par_touche),
                      default=(-1, None))
        if dernier[0] >= 0:
            par_touche[dernier[1]]["touche"] += 1
    evenements = sorted([(i, True) for i in donnes] + [(i, False) for i in recus])
    serie = record = 0
    precedent = None
    for i, donne in evenements:
        serie = serie + 1 if donne and precedent is not None and i - precedent <= SERIE * ips else int(donne)
        precedent = i if donne else None
        record = max(record, serie)
    ripostes = sum(any(0 < d - r <= 1.5 * ips for d in donnes) for r in recus)
    return {"donnes": len(donnes), "recus": len(recus) if vie is not None else None, "serie": record, "ripostes": ripostes,
            "gagnes": len(_ko(ennemi)), "perdus": 0 if vie is None else len(_ko(vie)),
            "touches": sorted(({"nom": n, **v} for n, v in par_touche.items()), key=lambda t: (-t["touche"], -t["appuis"])),
            "donnes_a": [round(i / ips, 1) for i in donnes]}


def par_minute(liste, cle="donnes"):
    s = [x for x in liste if x.get("combat") and x["combat"][cle] is not None]
    return sum(x["combat"][cle] for x in s) * 60 / max(sum(x["duree"] for x in s), 1) if s else None


def phrases(s, autres):
    """Ce qu'il faut retenir du combat."""
    c = s.get("combat")
    if not c:
        return []
    lui = "toi" if s["auteur"] == "robot" else "le robot"
    r = [f"{c['donnes']} coup{'s' * (c['donnes'] > 1)} donné{'s' * (c['donnes'] > 1)}"
         + ("" if c["recus"] is None else f" pour {c['recus']} reçu{'s' * (c['recus'] > 1)}")
         + f", soit {nombre(par_minute([s]), 1)} par minute"]
    a = par_minute(autres)
    r[0] += "." if a is None else f", contre {nombre(a, 1)} pour {lui}."
    if c["gagnes"] or c["perdus"]:
        r.append(f"Duels : {c['gagnes']} gagné{'s' * (c['gagnes'] > 1)}, {c['perdus']} perdu{'s' * (c['perdus'] > 1)}.")
    if c["serie"] >= 3:
        r.append(f"Plus bel enchaînement : {c['serie']} coups d'affilée sans en prendre.")
    utiles = [t for t in c["touches"] if t["appuis"] >= 5]
    if utiles and utiles[0]["touche"]:
        t = max(utiles, key=lambda t: t["touche"] / t["appuis"])
        r.append(f"Touche la plus efficace : {etiquette(t['nom'])}, elle porte {round(100 * min(1, t['touche'] / t['appuis']))} fois sur 100.")
    if c["recus"] and c["recus"] >= 4:
        r.append(f"Riposte après un coup reçu : {c['ripostes']} fois sur {c['recus']}.")
    if len(c["donnes_a"]) >= 2:
        trous = np.diff([0, *c["donnes_a"], s["duree"]])
        k = int(np.argmax(trous))
        if trous[k] >= 20:
            r.append(f"Plus long moment sans toucher l'adversaire : {format_duree(trous[k])}, à partir de {format_duree([0, *c['donnes_a']][k])}.")
    return r


def conseil(toi, moi):
    """Le conseil le plus utile en comparant les combats du joueur et du robot, ou None."""
    a, b = par_minute(toi), par_minute(moi)
    if a is None or b is None or a < 1:
        return None
    if b < 0.5 * a:
        return (f"Je n'attaque pas assez : {nombre(b, 1)} coups donnés par minute, contre {nombre(a, 1)} pour toi. Montre-moi d'autres combats, "
                "ou essaie le caractère « Fonceur ».")
    ra, rb = par_minute(toi, "recus"), par_minute(moi, "recus")
    if ra is not None and rb is not None and rb > 1.5 * ra and rb - ra >= 1:
        return "Je touche bien, mais j'encaisse trop. Montre-moi plusieurs fois la bonne parade à chaque attaque."
    return None
