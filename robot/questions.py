"""Les questions que le robot pose après avoir joué, et ce qu'il fait des réponses.

parties/<jeu>/questions/ contient questions.json, et pour chaque endroit <id>.jpg (l'image montrée au joueur)
et <id>.png (la même en 84x84, pour reconnaître l'endroit la prochaine fois).
"""
import json
import shutil
from dataclasses import asdict, dataclass, replace
from datetime import datetime
from pathlib import Path

import numpy as np
from PIL import Image

from . import carte, consignes, infos, raisons, sessions
from .souvenirs import PAREIL, forme, glisse
from .touches import CLICS, etiquette

MAXI = 5                # questions à la fois : au-delà, c'est un interrogatoire
VOISIN = 0.8            # ressemblance au-delà de laquelle c'est la même pièce, vue d'un peu plus loin
MAXI_ENDROITS = 4
MAXI_NOTES = 40         # endroits retenus pendant une partie
MAXI_GARDEES = 80       # endroits gardés sur le disque
PERDU = 3.0             # secondes passées devant un écran inconnu avant d'en parler
COUPS = 3               # coups reçus dans la partie avant de demander comment réagir
APPUIS = 15             # appuis du joueur sur une touche avant de demander à quoi elle sert

OUVERTE, REPONDUE, MONTRER, NORMAL, IGNOREE = "ouverte", "repondue", "montrer", "normal", "ignoree"


@dataclass
class Question:
    id: str
    genre: str              # inconnu, bloque, boucle (un endroit), coup, raison ou touche
    texte: str
    etat: str = OUVERTE
    faire: str = ""         # la réponse du joueur, en mots
    point: list = None      # où cliquer dans la fenêtre, en fractions
    image: str = None
    detail: str = ""        # la touche ou la raison dont on parle
    fois: int = 1

    @property
    def endroit(self):
        return self.genre in ("inconnu", "bloque", "boucle")


def _dossier(jeu):
    return sessions.dossier_jeu(jeu) / "questions"


def charger(jeu):
    try:
        return [Question(**q) for q in json.loads((_dossier(jeu) / "questions.json").read_text(encoding="utf8"))]
    except (OSError, ValueError, TypeError):
        return []


def sauver(jeu, liste):
    d = _dossier(jeu)
    d.mkdir(parents=True, exist_ok=True)
    tmp = d / "questions.tmp"
    tmp.write_text(json.dumps([asdict(q) for q in liste], ensure_ascii=False), encoding="utf8")
    tmp.replace(d / "questions.json")
    garder = {q.id for q in liste}
    for f in [*d.glob("*.jpg"), *d.glob("*.png")]:
        if f.stem not in garder:
            f.unlink(missing_ok=True)


def ouvertes(jeu):
    return [q for q in charger(jeu) if q.etat == OUVERTE]


def _vignette(jeu, q):
    try:
        with Image.open(_dossier(jeu) / f"{q.id}.png") as im:
            return np.asarray(im.convert("L"), np.uint8)
    except OSError:
        return None


def capture(jeu, q):
    """L'image à montrer au joueur, ou None."""
    try:
        with Image.open(_dossier(jeu) / q.image) as im:
            return im.convert("RGB")
    except (OSError, TypeError):
        return None


# ---------------------------------------------------------------- pendant la partie

class Carnet:
    """Note les endroits où le robot est perdu, coincé, ou insiste pour rien."""

    def __init__(self):
        self.notes = []     # {resume, petite, image, perdu (secondes), bloque, boucle, touche}

    def noter(self, genre, image, petite, combien=1, touche=None):
        r = forme(petite)
        if r is None:
            return
        n = min(self.notes, key=lambda n: 1 - n["resume"] @ r, default=None)
        if n is None or 1 - n["resume"] @ r > PAREIL:
            if len(self.notes) >= MAXI_NOTES:
                return
            photo = image.copy()
            photo.thumbnail((960, 960), Image.Resampling.BILINEAR)
            n = {"resume": r, "petite": petite.copy(), "image": photo, "inconnu": 0, "bloque": 0, "boucle": 0, "touche": None}
            self.notes.append(n)
        n[genre] += combien
        n["touche"] = touche or n["touche"]


def _poids(n):
    """Ce que ça coûte au robot de ne pas savoir. 0 : pas la peine de déranger le joueur."""
    return (n["inconnu"] if n["inconnu"] >= PERDU else 0) + (6 * n["bloque"] if n["bloque"] >= 2 else 0) + 5 * n["boucle"]


def _regrouper(notes):
    """Les endroits notés, du plus gênant au moins gênant. La même pièce vue d'un peu plus loin ne compte qu'une fois."""
    groupes = []
    for n in sorted(notes, key=_poids, reverse=True):
        g = next((g for g in groupes if glisse(g["petite"], n["petite"]) >= VOISIN), None)
        if g is None:
            groupes.append(dict(n))
        else:
            for k in ("inconnu", "bloque", "boucle"):
                g[k] += n[k]
            g["touche"] = g["touche"] or n["touche"]
    return sorted(groupes, key=_poids, reverse=True)


def _demander(n):
    if n["inconnu"] >= PERDU:
        return "inconnu", f"Tu ne m'as jamais montré cet écran, et j'y ai passé {n['inconnu']:.0f} s. Je fais quoi ici ?"
    if n["bloque"] >= 2:
        return "bloque", f"J'ai été coincé {n['bloque']} fois ici. Comment je m'en sors ?"
    return "boucle", f"Ici, j'ai insisté sur {etiquette(n['touche'])} et rien n'a changé. Je dois faire quoi ?"


def _sur_les_endroits(jeu, carnet, liste):
    """Ajoute ou rouvre des questions sur les endroits notés. Renvoie combien sont nouvelles."""
    connus = [(q, v) for q in liste if q.endroit and (v := _vignette(jeu, q)) is not None]
    n_neuves = 0
    for n in _regrouper(carnet.notes):
        if not _poids(n) or n_neuves >= MAXI_ENDROITS or sum(q.etat == OUVERTE for q in liste) >= MAXI:
            break
        q = next((q for q, v in connus if glisse(v, n["petite"]) >= VOISIN), None)
        if q is not None:
            q.fois += 1
            if q.etat == REPONDUE and (n["bloque"] >= 2 or n["boucle"]):
                q.etat, q.texte = OUVERTE, f"Tu m'avais dit « {q.faire} » ici, mais ça ne me débloque pas. J'essaie quoi d'autre ?"
                n_neuves += 1
            continue
        genre, dit = _demander(n)
        q = Question(f"{datetime.now():%Y%m%d%H%M%S}_{len(liste)}", genre, dit, detail=n["touche"] or "")
        q.image = f"{q.id}.jpg"
        d = _dossier(jeu)
        d.mkdir(parents=True, exist_ok=True)
        n["image"].save(d / q.image, quality=85)
        Image.fromarray(n["petite"]).save(d / f"{q.id}.png")
        liste.append(q)
        n_neuves += 1
    return n_neuves


def _sur_les_coups(jeu, session, regles, trouvees):
    if (not session or len(session["coups"] or []) < COUPS or any(c[1] == "coup" for r in regles for c in r.conditions)
            or any(r.genre == "coup" and not r.refusee for r in trouvees)):
        return None
    n, dossier = len(session["coups"]), Path(session["dossier"])
    images = sessions.charger_donnees(dossier)["images"]
    photos = [(images[min(c["image"], len(images) - 1)], c.get("capture")) for c in session["coups"]]
    memes = [[p for p in photos if glisse(a, p[0]) >= VOISIN] for a, _ in photos[:60]]
    pire = max(memes, key=len)
    capture = next((c for _, c in pire if c and (dossier / c).exists()), None)
    q = Question("coup", "coup", f"J'ai pris {n} coups dans cette partie. Je fais quoi quand on me touche ?")
    if capture and len(pire) >= COUPS:
        q.texte = f"J'ai pris {n} coups dans cette partie, dont {len(pire)} ici. Je fais quoi quand on me touche ?"
        q.image = "coup.jpg"
        _dossier(jeu).mkdir(parents=True, exist_ok=True)
        shutil.copyfile(dossier / capture, _dossier(jeu) / q.image)
    return q


def _sur_une_raison(trouvees):
    r = max((r for r in trouvees if not r.refusee), key=lambda r: r.fois, default=None)
    return r and Question(f"raison {r.cle}", "raison", f"{r} C'est bien pour ça ?", detail=r.cle)


def _sur_une_touche(jeu, regles, liste):
    """Une touche dont le joueur se sert beaucoup et dont le robot ne connaît pas le nom."""
    connues = {v[0] if isinstance(v, (tuple, list)) else v for v in consignes.actions(jeu).values()}
    connues |= {r.touche for r in regles if r.genre == "definir"} | CLICS | set(raisons.MARCHE) | {"ESPACE", "ENTREE"}
    connues |= {q.detail for q in liste if q.genre == "touche"}
    appuis = {}
    for s in sessions.lister(jeu):
        if s["auteur"] == "humain":
            for t in s["touches"]:
                appuis[t["nom"]] = appuis.get(t["nom"], 0) + t["appuis"]
    n, nom = max(((n, nom) for nom, n in appuis.items() if nom not in connues and n >= APPUIS), default=(0, None))
    return nom and Question(f"touche {nom}", "touche", f"Tu as pressé {etiquette(nom)} {n} fois en me montrant. Elle sert à quoi, en un mot ?", detail=nom)


def preparer(jeu, carnet, dossier=None):
    """À la fin d'une partie : cherche quoi demander. Renvoie le nombre de questions qui attendent une réponse."""
    liste = charger(jeu)
    vie = [infos.Zone("Ma vie", "vie", "barre", (0, 0, 1, 1))]      # pour reconnaître « quand je prends un coup »
    regles = [r for _, r in consignes.lire(consignes.charger(jeu), vie, consignes.actions(jeu)) if isinstance(r, consignes.Regle)]
    trouvees = raisons.charger(jeu)[0]
    session = next((s for s in sessions.lister(jeu) if s["dossier"] == str(dossier)), None) if dossier else None
    _sur_les_endroits(jeu, carnet, liste)
    deja = {q.id for q in liste}
    autres = [_sur_les_coups(jeu, session, regles, trouvees), _sur_une_raison(
        [r for r in trouvees if f"raison {r.cle}" not in deja]), _sur_une_touche(jeu, regles, liste)]
    for q in autres:
        if q and q.id not in deja and sum(x.etat == OUVERTE for x in liste) < MAXI:
            liste.append(q)
    # Trop d'endroits : on oublie d'abord les plus vieux sans réponse utile.
    trop = [q for q in liste if q.endroit]
    trop = sorted(trop, key=lambda q: (q.etat in (REPONDUE, OUVERTE), q.id))[:max(0, len(trop) - MAXI_GARDEES)]
    liste = [q for q in liste if q not in trop]
    if liste:
        sauver(jeu, liste)
    return sum(q.etat == OUVERTE for q in liste)


# ---------------------------------------------------------------- les réponses

def _changer(jeu, id_, **champs):
    sauver(jeu, [replace(q, **champs) if q.id == id_ else q for q in charger(jeu)])


def _connues(jeu):
    """Les actions que le joueur a nommées, en plus de celles du jeu."""
    lues = consignes.lire(consignes.charger(jeu), (), consignes.actions(jeu))
    return {**consignes.actions(jeu), **{r.info: r.touche for _, r in lues if isinstance(r, consignes.Regle) and r.genre == "definir"}}


def _ajouter_consigne(jeu, ligne):
    consignes.sauver(jeu, "\n".join([consignes.charger(jeu).rstrip(), ligne]).lstrip("\n"))


def repondre(jeu, q, dit="", point=None, zones=()):
    """Enregistre ce que le joueur répond. Renvoie (compris, ce que le robot en dit)."""
    dit = " ".join(dit.split())
    if q.genre == "touche":
        ligne = f"{dit} = {etiquette(q.detail)}"
        r = consignes.comprendre(ligne)
        if not (isinstance(r, consignes.Regle) and r.genre == "definir" and r.touche == q.detail):
            return False, "Donne-moi juste un ou deux mots, comme « recharger »."
        _ajouter_consigne(jeu, ligne)
        _changer(jeu, q.id, etat=REPONDUE, faire=dit)
        return True, f"Merci ! « {dit} », c'est {etiquette(q.detail)}. Tu peux t'en servir dans tes consignes."
    if q.genre == "coup":
        ligne = f"quand je prends un coup, {dit}"
        r = consignes.comprendre(ligne, zones, _connues(jeu))
        souci = r if isinstance(r, str) else next((x for x in r if isinstance(x, str)), None) if isinstance(r, list) else None
        if souci or not dit:
            return False, souci or "Dis-moi quoi faire, par exemple « recule »."
        _ajouter_consigne(jeu, ligne)
        _changer(jeu, q.id, etat=REPONDUE, faire=dit)
        return True, f"Compris, je l'ajoute à tes consignes : « {ligne} »."
    regles = [consignes.Regle("si", "CLIC_G", info=q.id, signe="lieu", action="cliquer", point=tuple(point))] if point else (
        consignes.dans_un_lieu(dit, q.id, _connues(jeu)))
    if isinstance(regles, str):
        return False, regles.replace("Apprends-la-moi sur une autre ligne, par exemple : ", "Dis-moi plutôt « appuie sur » et la touche. Ou apprends-moi ce mot dans « Mes consignes » : ")
    _changer(jeu, q.id, etat=REPONDUE, faire=dit or "clique là", point=list(point) if point else None)
    return True, " ".join(["Compris !", *map(str, regles)])


def trancher(jeu, q, vrai):
    """Réponse à « c'est bien pour ça ? »."""
    trouvees, habitudes = raisons.charger(jeu)
    for r in trouvees:
        if r.cle == q.detail:
            r.refusee = not vrai
    raisons.sauver(jeu, trouvees, habitudes)
    _changer(jeu, q.id, etat=REPONDUE, faire="oui" if vrai else "non")
    return "Super, je continue comme ça." if vrai else "D'accord, j'oublie cette idée."


def classer(jeu, q, etat):
    """« C'est normal », « je te montrerai » ou « ne me demande plus »."""
    _changer(jeu, q.id, etat=etat)


def oublier(jeu, q):
    """Efface une réponse : le robot pourra redemander."""
    if q.genre == "raison":
        trancher(jeu, q, True)
    elif q.genre in ("touche", "coup"):
        ligne = f"{q.faire} = {etiquette(q.detail)}" if q.genre == "touche" else f"quand je prends un coup, {q.faire}"
        consignes.sauver(jeu, "\n".join(l for l in consignes.charger(jeu).splitlines() if l.strip() != ligne))
    sauver(jeu, [x for x in charger(jeu) if x.id != q.id])


def completer(jeu, c):
    """Ajoute aux consignes du joueur ce qu'il a répondu sur des endroits précis."""
    connues = None
    for q in charger(jeu):
        if not q.endroit or q.etat != REPONDUE or (v := _vignette(jeu, q)) is None or (r := forme(v)) is None:
            continue
        connues = _connues(jeu) if connues is None else connues
        x = [consignes.Regle("si", "CLIC_G", info=q.id, signe="lieu", action="cliquer", point=tuple(q.point))] if q.point else (
            consignes.dans_un_lieu(q.faire, q.id, connues))
        if not isinstance(x, str):
            c.regles += x
            c.lieux[q.id] = r
            if q.point and (image := capture(jeu, q)) is not None and (motif := consignes.decoupe(image, q.point)) is not None:
                c.boutons[q.id] = (tuple(q.point), motif)
            piece = carte.empreinte(v) if x[0].action in ("aller", "reculer") else None
            if piece is not None:
                c.pieces[q.id] = piece
    return c


def ecrans_connus(jeu):
    """Les écrans 84x84 sur lesquels le joueur a répondu : le robot n'y est plus perdu."""
    v = [_vignette(jeu, q) for q in charger(jeu) if q.endroit and q.etat in (REPONDUE, NORMAL)]
    return [x for x in v if x is not None]
