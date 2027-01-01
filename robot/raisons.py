"""Pourquoi le joueur fait ce qu'il fait, et le bon sens du robot pendant qu'il joue.

Le robot ne lit pas dans les pensées : il compare les moments où le joueur presse une touche à
ce qui était affiché (vie, munitions…) et aux coups reçus, puis regarde ce que l'appui a changé.
Une raison n'est gardée que si le hasard ne peut presque jamais donner un lien aussi net.
"""
import json
from collections import Counter
from dataclasses import asdict, dataclass

import numpy as np

from . import infos, sessions
from .touches import CLICS, etiquette

IPS = 15
BOUFFEE = 2 * IPS       # appuis rapprochés : une seule décision
APRES_COUP = 1.2        # secondes
ESSAIS = 300            # tirages au hasard pour vérifier qu'un lien est réel
LONG = 10               # images : au-delà, la touche est tenue et pas juste tapotée
MINI = 6                # décisions vues avant d'oser une raison
EFFET = 2 * IPS         # images pendant lesquelles on guette le résultat d'un appui
MEMOIRE = 40.0          # secondes pendant lesquelles le robot se souvient de ce qu'il a déjà tenté
FIXE = 1e6
VERSION = 2         # des habitudes : les plus anciennes sont recalculées toutes seules
COURANT = 0.85      # part du temps de jeu qui compte pour savoir combien de temps le joueur reste quelque part
MARCHE = ("DROITE", "GAUCHE", "D", "Q", "A", "Z", "S", "W", "HAUT", "BAS")


@dataclass
class Raison:
    touche: str
    genre: str              # info ou coup
    info: str = None
    signe: str = "<"
    seuil: float = 0.0
    barre: bool = False
    fois: int = 0           # décisions prises quand la condition était vraie
    total: int = 0          # toutes les décisions
    stricte: bool = False   # le joueur ne le fait jamais sans cette raison
    reflexe: float = 0.0    # secondes au bout desquelles il l'a fait presque à chaque fois, 0 sinon
    tenir: float = 0.2      # durée de l'appui complet, en secondes
    effet: str = None       # info qui change ensuite
    sens: int = 0           # 1 : elle remonte, -1 : elle baisse
    geste: str = ""         # "court" ou "long" quand la touche a deux usages
    refusee: bool = False   # le joueur a dit que c'était faux

    @property
    def cle(self):
        return f"{self.touche}|{self.genre}|{self.info}|{self.signe if self.genre == 'info' else ''}|{self.geste}"

    def condition(self):
        if self.genre == "coup":
            return "tu viens de prendre un coup"
        sous = self.signe == "<"
        if not self.barre and self.seuil % 1 == 0.5:    # entre deux nombres entiers
            return f"«\u00a0{self.info}\u00a0» est à {int(self.seuil) + (not sous)} ou {'moins' if sous else 'plus'}"
        v = f"{self.seuil * 100:.0f}\u00a0%" if self.barre else f"{self.seuil:g}"
        return f"«\u00a0{self.info}\u00a0» est {'sous' if sous else 'au-dessus de'} {v}"

    def __str__(self):
        verbe = {"long": "tiens", "court": "tapotes"}.get(self.geste, "presses")
        souvent = "" if self.fois >= 0.6 * self.total else " souvent"
        t = f"Tu {verbe}{souvent} {etiquette(self.touche)} quand {self.condition()} ({self.fois} fois sur {self.total})."
        if self.effet:
            t += f" Ensuite, «\u00a0{self.effet}\u00a0» {'remonte' if self.sens > 0 else 'baisse'}."
        return t


# ---------------------------------------------------------------- lire les parties

def _debuts(t):
    return np.flatnonzero(t & ~np.concatenate([[False], t[:-1]]))


def _decisions(debuts):
    """Premier appui de chaque bouffée."""
    garde, dernier = [], -10 ** 9
    for i in debuts:
        if i - dernier > BOUFFEE:
            garde.append(i)
        dernier = i
    return np.array(garde, int)


def _vraie_vie(v, plein):
    """Même lecture de la barre de vie que pendant le jeu : 1 quand elle est pleine, NaN quand elle est cachée."""
    e = infos.Echelle.neuve(infos.VIE, plein)
    lues = [e.appliquer({infos.VIE: float(x) if np.isfinite(x) else None})[infos.VIE] for x in v]
    return np.array([np.nan if x is None else x for x in lues], np.float32)


def signature(image):
    """Une image 84x84 résumée en 21x21, pour reconnaître un écran déjà vu."""
    return image.reshape(21, 4, 21, 4).mean(axis=(1, 3), dtype=np.float32)


def pareil(a, b):
    e = np.abs(a - b)
    return e.max() < 25 and e.mean() < 3


def patience(habitude, mini):
    """Temps à attendre avant de s'ennuyer."""
    return max(mini, 1.5 * habitude) if habitude < 60 else 1e9


class Lieux:
    """Les endroits vus récemment. Faire l'aller-retour entre deux endroits connus, c'est encore camper."""

    def __init__(self):
        self.vus, self.quand = np.zeros((0, 21, 21), np.float32), np.zeros(0)
        self.ici, self.arrivee = None, 0.0      # l'endroit présent, et depuis quand il y est

    def nouveau(self, sig, t):
        """True si le décor ne ressemble à aucun de ceux de la dernière minute. Une bougie qui bouge ne compte pas."""
        if self.ici is None or np.abs(self.ici - sig).mean() > 12:
            self.ici, self.arrivee = sig, t
        if len(self.vus):
            garde = t - self.quand < 60
            self.vus, self.quand = self.vus[garde], self.quand[garde]
            connus = np.abs(self.vus - sig).mean(axis=(1, 2)) <= 12
            if connus.any():
                self.quand[connus] = t
                return False
        self.vus, self.quand = np.concatenate([self.vus, sig[None]]), np.append(self.quand, t)
        return True


def _charger(jeu):
    """Les images jouées par l'humain, bout à bout : touches, infos à la bonne échelle, coups reçus."""
    liste = [s for s in sessions.lister(jeu) if s["images_humaines"] and any(t["appuis"] for t in s["touches"])]
    donnees = [sessions.charger_donnees(s["dossier"]) for s in liste]
    zones = {z.nom: z for z in infos.a_surveiller(jeu, (1920, 1080))}
    noms = [n for n in infos.noms_utiles(jeu) if n in zones and any(n in d["infos"] for d in donnees)]
    vie = next((n for n in noms if zones[n].role == "vie" and zones[n].type == "barre"), None)
    if vie:
        lues = np.concatenate([d["infos"][vie] for d in donnees if vie in d["infos"]])
        lues = lues[np.isfinite(lues) & (lues > infos.VIDE)]
        plein = float(np.percentile(lues, 98)) if len(lues) else 1.0
    touches = sorted({n for d in donnees for n in d["noms"].tolist()})
    parties = []
    for d in donnees:
        n = len(d["images"])
        colonnes = {nom: k for k, nom in enumerate(d["noms"].tolist())}
        lues = {}
        for nom in noms:
            v = d["infos"].get(nom, np.full(n, np.nan, np.float32))
            lues[nom] = _vraie_vie(v, plein) if nom == vie else v
        humain = d["humain"] & ~d["rates"]
        parties.append(dict(
            n=n, humain=humain, images=d["images"], segments=d["segments"], infos=lues,
            touches={t: d["touches"][:, colonnes[t]] > 0 if t in colonnes else np.zeros(n, bool) for t in touches},
            coups=d.get("coups", np.zeros(n, bool))))
    return parties, zones, noms, touches


# ---------------------------------------------------------------- trouver les raisons

def _gain(dedans, total, part):
    """Vraisemblance gagnée en séparant le temps en deux, plutôt que de presser au même rythme partout."""
    dedans, part = np.asarray(dedans, float), np.clip(part, 1e-6, 1 - 1e-6)
    dehors = total - dedans
    with np.errstate(divide="ignore", invalid="ignore"):
        g = np.where(dedans > 0, dedans * np.log(dedans / total / part), 0) + \
            np.where(dehors > 0, dehors * np.log(dehors / total / (1 - part)), 0)
    return np.where(dedans / total > part, g, 0.0)      # on veut « plus souvent dedans »


def _candidats(v, barre):
    """Les conditions à essayer sur une info : [(signe, seuil, masque)]."""
    connus = v[np.isfinite(v)]
    if len(connus) < 20 * IPS or connus.min() == connus.max():
        return []
    if barre:
        seuils = np.arange(0.1, 0.96, 0.05)
    else:
        seuils = np.unique(np.round(np.percentile(connus, np.arange(4, 97, 4)))) + 0.5
        seuils = np.unique(np.concatenate([seuils, [connus.min() + 0.5]]))
    choix = []
    with np.errstate(invalid="ignore"):
        for s in seuils:
            for signe, m in (("<", v < s), (">", v > s)):
                part = m.sum() / len(connus)
                if 0.005 < part < 0.75:
                    choix.append((signe, float(round(s, 2)), m, part))
    return choix


def _episodes(m, valides):
    """Périodes où la condition est vraie : [(début, fin)], en ignorant les coupures de moins d'une seconde."""
    i = np.flatnonzero(m & valides)
    if not len(i):
        return []
    coupe = np.flatnonzero(np.diff(i) > IPS)
    return list(zip(i[np.concatenate([[0], coupe + 1])], i[np.concatenate([coupe, [len(i) - 1]])]))


def _effet(decisions, durees, series, noms, vie, tenue, valides, hasard):
    """Info qui change nettement plus après l'appui que d'habitude : (nom, sens), ou (None, 0)."""
    meilleur, trouve = 0.35, (None, 0)
    attente = int(np.median(durees))
    # Un moment témoin n'a aucun appui dans la période observée, ni juste avant (la vie lue a un
    # petit retard) : sinon il profite du même effet.
    cumul = np.concatenate([[0], np.cumsum(tenue)])
    fin = np.minimum(np.arange(len(tenue)) + attente + EFFET, len(tenue))
    valides = valides & (cumul[fin] == cumul[np.maximum(np.arange(len(tenue)) - IPS, 0)])
    for nom in noms:
        v = series[nom]
        ampleur = np.nanpercentile(v, 95) - np.nanpercentile(v, 5) if np.isfinite(v).any() else 0
        if not ampleur > 0:
            continue

        def variations(indices, attente):
            avant = v[np.maximum(indices - 1, 0)]
            apres = v[np.minimum(indices + attente + EFFET, len(v) - 1)]
            e = (apres - avant) / ampleur
            return e[np.isfinite(e)]
        ici = variations(decisions, durees)
        if len(ici) < MINI:
            continue
        # Même niveau de départ, mais sans appui : sinon une vie basse « remonte » toute seule.
        libres = np.flatnonzero(valides & np.isfinite(v))
        temoins = []
        for i in decisions:
            proches = libres[np.abs(v[libres] - v[max(i - 1, 0)]) < 0.1 * ampleur] if np.isfinite(v[max(i - 1, 0)]) else []
            if len(proches):
                temoins.extend(hasard.choice(proches, 5))
        ailleurs = variations(np.array(temoins, int), attente) if temoins else np.zeros(1)
        for sens in (1,) if nom == vie else (1, -1):    # personne n'appuie pour perdre de la vie
            net = (sens * ici > 0.05).mean() - (sens * ailleurs > 0.05).mean()
            if (sens * ici > 0.05).mean() >= 0.6 and net > meilleur:
                meilleur, trouve = net, (nom, sens)
    return trouve


def chercher(jeu, stop=lambda: False):
    """Les raisons du joueur et ses habitudes : (liste de Raison, habitudes)."""
    parties, zones, noms, touches = _charger(jeu)
    if not parties:
        return [], {}
    vie = next((n for n in noms if zones[n].role == "vie"), None)
    hasard = np.random.default_rng(0)       # mêmes parties, mêmes raisons
    coller = lambda f: np.concatenate([f(p) for p in parties])  # noqa: E731
    valides = coller(lambda p: p["humain"])
    # Une info absente d'une partie plus ancienne ne doit pas empêcher d'utiliser les autres.
    series = {n: coller(lambda p: p["infos"][n]) for n in noms}
    coups = coller(lambda p: p["coups"])
    frais = np.zeros(len(coups), bool)
    for i in np.flatnonzero(coups):
        frais[i: i + round(APRES_COUP * IPS)] = True
    conditions = [(None, "coup", 0.0, frais, max(frais[valides].mean(), 1e-6), valides)] if coups.sum() >= MINI else []
    for n in noms:
        connue = valides & np.isfinite(series[n])
        barre = zones[n].type == "barre"
        for signe, seuil, m, _ in _candidats(np.where(connue, series[n], np.nan), barre):
            conditions.append((n, signe, seuil, m, (m & connue).sum() / connue.sum(), connue))

    raisons, places = [], np.flatnonzero(valides)
    rang = np.full(len(valides), -1)
    rang[places] = np.arange(len(places))
    if not conditions:
        return [], _habitudes(parties, touches)
    tables = np.stack([c[3][places] & c[5][places] for c in conditions])
    connues = np.stack([c[5][places] for c in conditions])
    parts = np.array([c[4] for c in conditions])

    def notes(p):
        return _gain(tables[:, p].sum(axis=1), np.maximum(connues[:, p].sum(axis=1), 1), parts)

    def etudier(t, tenue, dec, durees, geste):
        """Les raisons d'un même geste, au plus deux."""
        trouvees, toutes = [], len(dec)
        # On décide avant de presser : l'état regardé est celui d'un instant plus tôt.
        avant = rang[np.maximum(dec - 1, 0)]
        avant = np.where(avant < 0, rang[dec], avant)
        # Décaler tous les appuis d'un coup garde leur rythme, mais casse le lien avec l'écran.
        decales = hasard.integers(5 * IPS, max(5 * IPS + 1, len(places) - 5 * IPS), ESSAIS)
        for tour in range(2):
            vrai = notes(avant)
            chance = np.array([notes((avant + d) % len(places)).max() for d in decales])
            k = int(np.argmax(vrai))
            info, signe, seuil, m, part, connue = conditions[k]
            total, fois = int(connues[k, avant].sum()), int(tables[k, avant].sum())
            hasards = (chance >= vrai[k]).mean()
            if hasards > 0.005 or vrai[k] < 4 or fois < MINI or fois < 0.4 * total:
                break
            # Un lien moins net, ou une deuxième raison, demande une preuve plus solide.
            if (tour or fois < 0.6 * total) and (fois < 8 or fois < 0.3 * toutes or hasards or vrai[k] < 6):
                break
            genre = "coup" if signe == "coup" else "info"
            episodes = _episodes(m, connue)
            if sum(((dec >= a) & (dec <= b + 5)).any() for a, b in episodes) < 4:   # une seule longue période ne prouve rien
                break
            dedans = tables[k, avant]
            # 80 % : un coup reçu interrompt souvent le geste, sa vraie durée est celle des plus longs.
            r = Raison(t, genre, info, "<" if genre == "coup" else signe, seuil, bool(info) and zones[info].type == "barre",
                       fois, total, tenir=float(np.clip(np.percentile(durees[dedans], 80) / IPS, 0.1, 8)), geste=geste)
            attendus = fois / max(part, 1e-6) * (1 - part)      # appuis attendus dehors s'il s'en fichait
            r.stricte = bool(not geste and fois == total == toutes and attendus >= 5)
            reactions = []
            for a, b in episodes:
                d = dec[(dec >= a - 1) & (dec <= b + 5)]
                if len(d):
                    reactions.append(max(d[0] - a, 0) / IPS)
                elif (b - a) / IPS > 0.5:       # trop court pour réagir : ça ne compte pas
                    reactions.append(None)
            faits = [x for x in reactions if x is not None]
            if len(reactions) >= 5 and len(faits) >= 0.8 * len(reactions):
                r.reflexe = float(np.clip(np.percentile(faits, 90) + 0.7, 1.0, 15))
            r.effet, r.sens = _effet(dec[dedans], durees[dedans], series, noms, vie, tenue, valides, hasard)
            if not any(q.cle == r.cle for q in trouvees):
                trouvees.append(r)
            if (~dedans).sum() < MINI:
                break
            avant, dec, durees = avant[~dedans], dec[~dedans], durees[~dedans]   # la suite doit expliquer le reste
        return trouvees

    for t in touches:
        if stop():
            break
        tenue = coller(lambda p: p["touches"][t]) & valides
        dec = _decisions(_debuts(tenue))
        if len(dec) < MINI or t in MARCHE:
            continue
        libres = np.concatenate([np.flatnonzero(~tenue), [len(tenue)]])
        durees = libres[np.searchsorted(libres, dec)] - dec
        trouvees = etudier(t, tenue, dec, durees, "")
        longs = durees >= LONG
        if not any(r.fois >= 0.9 * r.total for r in trouvees) and min(longs.sum(), (~longs).sum()) >= 3:
            # Une touche peut servir à deux choses : la tenir pour se soigner, la tapoter pour parler.
            for geste, m in (("long", longs), ("court", ~longs)):
                if m.sum() >= MINI:
                    for r in etudier(t, tenue, dec[m], durees[m], geste):
                        memes = [q for q in trouvees if (q.genre, q.info, q.signe) == (r.genre, r.info, r.signe)]
                        if not any(q.fois / q.total >= r.fois / r.total for q in memes):
                            trouvees = [q for q in trouvees if q not in memes] + [r]
        if len(trouvees) > 1:
            for r in trouvees:          # une touche à deux usages n'est jamais interdite
                r.stricte = False
        raisons += trouvees
    return raisons, _habitudes(parties, touches)


def _habituel(durees):
    """La durée qu'il ne dépasse presque jamais : 85 % du temps se passe dans des séjours plus courts.

    Surtout pas la plus longue : une seule pause d'une minute, en une heure de jeu, et le robot coincé attendrait pour toujours.
    """
    d = np.sort(np.asarray(durees, float))
    return float(d[np.searchsorted(np.cumsum(d), COURANT * d.sum())]) if d.sum() > 0 else 0.0


def _habitudes(parties, touches):
    """Ce que le joueur ne dépasse presque jamais : appuis répétés devant le même écran, temps sans que rien ne bouge."""
    repetitions, marche, elan = {}, {}, {}
    figes, sejours, arrets = [], [], []
    plus_longue = 0
    for p in parties:
        plus_longue = max(plus_longue, p["n"] / IPS)
        sig = p["images"].reshape(p["n"], 21, 4, 21, 4).mean(axis=(2, 4), dtype=np.float32)
        ref, ici, arrivee, lieux = 0, 0, 0, Lieux()
        for i in range(p["n"]):
            if not p["humain"][i] or p["segments"][i] != p["segments"][ici]:
                sejours.append((i - ici) / IPS)
                arrets.append((i - arrivee) / IPS)
                ici, arrivee, lieux = i, i, Lieux()
            elif lieux.nouveau(sig[i], i / IPS):
                sejours.append((i - ici) / IPS)
                ici = i
            if lieux.ici is not None and round(lieux.arrivee * IPS) > arrivee:
                arrets.append(lieux.arrivee - arrivee / IPS)
                arrivee = round(lieux.arrivee * IPS)
            if not p["humain"][i] or p["segments"][i] != p["segments"][ref] or not pareil(sig[i], sig[ref]):
                figes.append((i - ref) / IPS)
                ref = i
        sejours.append((p["n"] - ici) / IPS)
        arrets.append((p["n"] - arrivee) / IPS)
        figes.append((p["n"] - ref) / IPS)
        en_marche = np.any([p["touches"][t] for t in touches if t in MARCHE] or [np.zeros(p["n"], bool)], axis=0) & p["humain"]
        for t in touches:
            d = _debuts(p["touches"][t] & p["humain"])
            if t not in MARCHE and t not in CLICS:
                elan[t] = elan.get(t, 0) + int(en_marche[d].sum())
            if t in MARCHE:
                marche[t] = marche.get(t, 0) + int(p["touches"][t].sum())
                continue
            for a, i in enumerate(d):
                proches = d[max(0, a - 60): a]
                proches = proches[i - proches < MEMOIRE * IPS]
                if len(proches):
                    e = np.abs(sig[proches] - sig[i])
                    k = int(((e.max(axis=(1, 2)) < 25) & (e.mean(axis=(1, 2)) < 3)).sum())
                    repetitions[t] = max(repetitions.get(t, 0), k)
    # Dans un jeu à décor fixe, rester là est normal, même si la démonstration était courte.
    lieu, sur_place, fige = _habituel(sejours), _habituel(arrets), _habituel(figes)
    if lieu > 0.5 * plus_longue:
        lieu = sur_place = FIXE
    elans = [t for t in sorted(elan, key=elan.get, reverse=True) if elan[t] >= MINI]
    return {"v": VERSION, "repetitions": repetitions, "fige": round(fige, 1), "lieu": round(lieu, 1), "sur_place": round(sur_place, 1),
            "elan": elans[0] if elans else None, "elans": elans[:2],
            "marche": [t for t in sorted(marche, key=marche.get, reverse=True) if marche[t] > IPS]}


# ---------------------------------------------------------------- garder

def _fichier(jeu):
    return sessions.dossier_jeu(jeu) / "raisons.json"


def existe(jeu):
    """Faux aussi quand les habitudes ont été calculées par une vieille version."""
    habitudes = charger(jeu)[1]
    return _fichier(jeu).exists() and (not habitudes or habitudes.get("v") == VERSION)


def charger(jeu):
    try:
        d = json.loads(_fichier(jeu).read_text(encoding="utf8"))
        return [Raison(**r) for r in d["raisons"]], d["habitudes"]
    except (OSError, ValueError, TypeError, KeyError):
        return [], {}


def sauver(jeu, raisons, habitudes):
    f = _fichier(jeu)
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(json.dumps({"raisons": [asdict(r) for r in raisons], "habitudes": habitudes}, ensure_ascii=False), encoding="utf8")


def comprendre(jeu, stop=lambda: False):
    """Cherche les raisons et les garde, sans oublier celles que le joueur a refusées."""
    refusees = {r.cle for r in charger(jeu)[0] if r.refusee}
    raisons, habitudes = chercher(jeu, stop)
    if stop():
        return charger(jeu)[0]
    for r in raisons:
        r.refusee = r.cle in refusees
    sauver(jeu, raisons, habitudes)
    return raisons


# ---------------------------------------------------------------- réfléchir en jouant

class Reflexion:
    """Relit les décisions du robot : est-ce utile maintenant ? est-ce que je tourne en rond ?"""

    def __init__(self, raisons, habitudes):
        self.raisons = [r for r in raisons if not r.refusee]
        self.repetitions, self.marche = habitudes.get("repetitions", {}), habitudes.get("marche", [])
        self.patience = max(8.0, 1.5 * habitudes.get("fige", 0.0))
        self.ennui = patience(habitudes.get("lieu", 1e9), 20.0)             # sans rien voir de nouveau
        self.campement = patience(habitudes.get("sur_place", 1e9), 12.0)    # sans changer d'endroit
        # Les touches que le joueur ajoute le plus en marchant. Deux, car la première peut être l'attaque et la seconde le saut.
        self.elans = habitudes.get("elans") or [t for t in (habitudes.get("elan"),) if t]
        self.lieux, self.ici_depuis = Lieux(), 0.0
        self.actif = bool(habitudes)
        self.pense = ""         # ce que le robot dirait s'il parlait
        self.bilan = {"inutiles": 0, "rappels": 0, "boucles": 0, "figes": 0}
        self.essais = []        # (moment, touche, écran) de ses propres appuis
        self.bloquees = []      # (fin, touche, écran) : ce qu'il ne retente pas pour l'instant
        self.punitions = {}
        self.vue, self.vue_depuis = None, 0.0
        self.sortie = (0.0, None)       # il s'éloigne jusqu'à ce moment, avec cette touche
        self.sorties = 0
        self.cles = []          # (moment, touche) : les touches qu'il essaie parce que marcher n'a rien changé
        self.avant = set()
        self.retenues = set()
        self.vraies = {}        # numéro de raison -> depuis quand elle est vraie
        self.rappel = {}        # numéro de raison -> (fin de l'appui, prochain rappel, essais, valeur avant)
        self.vies, self.coup = None, -1e9

    @classmethod
    def du_jeu(cls, jeu):
        return cls(*charger(jeu))

    def reprendre(self):
        """La partie a repris ailleurs : l'écran d'avant ne compte plus."""
        self.vue, self.lieux, self.avant, self.sortie, self.vraies = None, Lieux(), set(), (0.0, None), {}
        self.cles = []

    def occupe(self, t):
        """Vrai pendant une action longue, comme se soigner : ce n'est pas le moment de bouger."""
        return any(t < v[0] and self.raisons[k].tenir > 1 for k, v in self.rappel.items())

    def _etat(self, r, lues, t):
        """True, False, ou None si on ne sait pas. Près du seuil, on ne tranche pas."""
        if r.genre == "coup":
            return t - self.coup < APRES_COUP
        v = lues.get(r.info)
        if v is None:
            return None
        marge = 0.05 if r.barre else max(0.5, 0.05 * abs(r.seuil))
        ecart = r.seuil - v if r.signe == "<" else v - r.seuil
        return True if ecart > 0 else False if ecart < -marge else None

    def bilan_ecrit(self):
        b, dits = self.bilan, []
        for cle, un, plusieurs in (("inutiles", "appui inutile évité", "appuis inutiles évités"),
                                   ("rappels", "geste oublié rattrapé", "gestes oubliés rattrapés"),
                                   ("boucles", "boucle cassée", "boucles cassées"), ("figes", "déblocage", "déblocages")):
            if b[cle]:
                dits.append(f"{b[cle]} {un if b[cle] == 1 else plusieurs}")
        return f" En réfléchissant : {', '.join(dits)}." if dits else ""

    def _raison_vraie(self, touche):
        return next((r for k, r in enumerate(self.raisons) if r.touche == touche and k in self.vraies), None)

    def appliquer(self, touches, image, lues, t, vie=None):
        """touches : ce que le réseau veut presser. image : l'écran en 84x84. vie : nom de l'info de vie."""
        if not self.actif:
            return set(touches)
        touches, sig = set(touches), signature(image)
        v = lues.get(vie) if vie else None
        if v is not None:
            if self.vies is not None and self.vies - v > (0.03 if self.vies <= 1 else 0.5):
                self.coup = t
            self.vies = v
        for k, r in enumerate(self.raisons):
            if self._etat(r, lues, t):
                self.vraies.setdefault(k, t)
            else:
                self.vraies.pop(k, None)
        self.pense = ""
        touches = self._inutiles(touches, lues, t)
        touches = self._en_boucle(touches, sig, t)
        touches = self._rappels(touches, lues, t)
        touches = self._figes(touches, sig, t)
        if not self.pense:
            for n in touches - self.avant:
                r = self._raison_vraie(n)
                if r:
                    self.pense = f"{etiquette(n)} : {r.condition()}, tu fais pareil."
        for n in touches - self.avant:
            if n not in MARCHE:
                self.essais.append((t, n, sig))
        self.essais = [e for e in self.essais if t - e[0] < MEMOIRE]
        self.avant = set(touches)
        return touches

    def _inutiles(self, touches, lues, t):
        """Une touche que le joueur ne presse jamais sans raison attend que la raison soit là."""
        garde = set(touches)
        for r in self.raisons:
            if r.stricte and r.touche in garde and r.touche not in self.avant and self._etat(r, lues, t) is False:
                garde.discard(r.touche)
                if r.touche not in self.retenues:
                    self.bilan["inutiles"] += 1
                self.pense = f"Je garde {etiquette(r.touche)} pour quand {r.condition()}."
        self.retenues = touches - garde
        return garde

    def _en_boucle(self, touches, sig, t):
        """La même touche, devant le même écran, plus souvent que le joueur ne l'a jamais fait : ça ne sert à rien."""
        self.bloquees = [b for b in self.bloquees if b[0] > t]
        for n in list(touches - self.avant):
            if n in MARCHE or n in CLICS:
                continue
            if any(b[1] == n and pareil(b[2], sig) for b in self.bloquees):
                touches.discard(n)
                self.pense = self.pense or f"J'ai déjà essayé {etiquette(n)} ici, je passe à autre chose."
                continue
            limite = max(3, self.repetitions.get(n, 0) + 1)
            if sum(e[1] == n and pareil(e[2], sig) for e in self.essais) < limite:
                continue
            fois = self.punitions[n] = self.punitions.get(n, 0) + 1
            # On bloque l'écran d'où part la boucle ; devant l'autre (un menu ouvert), il peut encore refermer.
            self.bloquees.append((t + min(10 * 2 ** (fois - 1), 60), n, sig))
            self.essais = [e for e in self.essais if e[1] != n]
            touches.discard(n)
            self.bilan["boucles"] += 1
            self.pense = f"{etiquette(n)} encore et encore, ça ne sert à rien : je vais voir ailleurs."
            self._partir(t)
        return touches

    def _partir(self, t):
        if self.marche:
            self.sortie = (t + 1.5 + 0.75 * min(self.sorties, 6), self.marche[self.sorties % min(2, len(self.marche))])
        self.sorties += 1

    def _essayer(self, t):
        """Marcher n'a rien changé : c'est peut-être un menu. Il essaie les touches du joueur, les moins tentées d'abord."""
        if self.sorties < 2 or self.cles:
            return
        tentees = Counter(e[1] for e in self.essais)
        cles = [n for n in self.repetitions if n not in MARCHE and n not in CLICS]
        cles.sort(key=lambda n: tentees[n])
        debut = max(t, self.sortie[0]) + 0.3
        self.cles = [(debut + 1.2 * i, n) for i, n in enumerate(cles[:4])]

    def _rappels(self, touches, lues, t):
        """Le joueur réagissait presque toujours : si le réseau oublie, le bon sens s'en charge."""
        for k, r in enumerate(self.raisons):
            fin, prochain, essais, avant = self.rappel.get(k, (0, 0, 0, None))
            etat = self._etat(r, lues, t)
            if r.tenir >= 0.8 and t >= fin and k in self.vraies and r.touche in touches - self.avant:
                fin = t + r.tenir       # une action longue lâchée trop tôt ne sert à rien
                self.rappel[k] = (fin, max(prochain, fin + 3), essais, lues.get(r.effet) if r.effet else None)
            if t < fin and etat is not False:
                touches.add(r.touche)
                if r.tenir > 1:
                    touches -= set(MARCHE)      # une action longue se fait sans bouger
                self.pense = f"{etiquette(r.touche)} : {r.condition()}."
                continue
            if not r.reflexe or r.touche in CLICS or k not in self.vraies:
                if k not in self.vraies and essais and t > prochain:
                    self.rappel.pop(k, None)
                continue
            if any(e[1] == r.touche and e[0] >= self.vraies[k] - 0.5 for e in self.essais) and not essais:
                continue        # il y a pensé tout seul
            if t - self.vraies[k] < r.reflexe or t < prochain:
                continue
            valeur = lues.get(r.effet) if r.effet else None
            if essais and avant is not None and valeur is not None and r.sens * (valeur - avant) > 0:
                essais = 0      # ça marche, on peut insister
            if essais >= 3:
                continue        # trois fois sans résultat : inutile d'insister
            self.rappel[k] = (t + r.tenir, t + r.tenir + 3 * 2 ** essais, essais + 1, valeur)
            touches.add(r.touche)
            self.bilan["rappels"] += 1
        return touches

    def _figes(self, touches, sig, t):
        """Rien ne bouge depuis bien plus longtemps que chez le joueur : il est coincé."""
        if self.vue is None or not pareil(self.vue, sig):
            self.vue, self.vue_depuis = sig, t
        elif t - self.vue_depuis > self.patience and t > self.sortie[0]:
            self.vue_depuis = t
            self.bilan["figes"] += 1
            self._partir(t)
            self._essayer(t)
        if self.lieux.nouveau(sig, t):
            self.ici_depuis, self.sorties, self.cles = t, 0, []
        elif (t - self.ici_depuis > self.ennui or t - self.lieux.arrivee > self.campement) and t > self.sortie[0] + 2:   # il laisse au réseau le temps de reprendre
            self.bilan["figes"] += 1
            self._partir(t)
            self._essayer(t)
        self.cles = [c for c in self.cles if t < c[0] + 0.2]
        if self.cles and t >= self.cles[0][0]:
            touches = touches - set(MARCHE) | {self.cles[0][1]}
            self.pense = f"Je suis coincé, j'essaie {etiquette(self.cles[0][1])}."
        if t < self.sortie[0] and self.sortie[1]:
            touches = touches - set(MARCHE) | {self.sortie[1]}
            elans = [n for n in self.elans if not any(r.touche == n and r.stricte for r in self.raisons)]
            if elans and t % 0.8 < 0.4:
                touches.add(elans[int(t / 0.8) % len(elans)])
            self.pense = self.pense or "Je tourne en rond ici, je vais voir ailleurs."
        return touches
