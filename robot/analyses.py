"""Statistiques d'une session, calculées à partir des images et des touches."""
import numpy as np

from .touches import etiquette

TRANCHES = 40
GRILLE = 21  # la carte d'activité fait 21x21 cases (84 / 4)


def _appuis(touches, segments):
    """Matrice booléenne : True à l'instant où une touche passe de levée à enfoncée."""
    avant = np.zeros_like(touches)
    avant[1:] = touches[:-1]
    avant[1:][segments[1:] != segments[:-1]] = 0
    return (touches > 0) & (avant == 0)


def _plus_longue_serie(masque, segments):
    record = courante = 0
    for i, v in enumerate(masque):
        if i and segments[i] != segments[i - 1]:
            courante = 0
        courante = courante + 1 if v else 0
        record = max(record, courante)
    return record


def _chrono_certitude(certitude, tranche, nb):
    """Certitude moyenne par tranche. Un trou (le joueur avait repris la main) garde la valeur d'avant."""
    connus = np.isfinite(certitude)
    if len(certitude) != len(tranche) or not connus.any():
        return None
    combien = np.bincount(tranche[connus], minlength=nb)
    r, avant = np.bincount(tranche[connus], certitude[connus], nb) / np.maximum(combien, 1), certitude[connus][0]
    for k in range(nb):
        avant = r[k] = r[k] if combien[k] else avant
    return [round(float(v) * 100, 1) for v in r]


def _ensemble(tenues, noms, maxi=4):
    """Les groupes de touches le plus souvent tenus en même temps : [(noms, % du temps)]."""
    groupes, combien = np.unique(tenues[tenues.sum(axis=1) >= 2], axis=0, return_counts=True)
    ordre = np.argsort(-combien, kind="stable")[:maxi]
    return [([noms[j] for j in np.flatnonzero(groupes[k])], round(100 * float(combien[k]) / len(tenues), 1))
            for k in ordre if combien[k] >= 0.01 * len(tenues)]


def sans_coup(s):
    """Plus longue période sans prendre de coup, en secondes. None si la vie n'était pas surveillée."""
    if s["coups"] is None:
        return None
    bornes = [0.0, *(c["temps"] for c in s["coups"]), s["duree"]]
    return max(b - a for a, b in zip(bornes, bornes[1:]))


def analyser(images, touches, temps, segments, noms, certitude, ips):
    n = len(images)
    # Durée jouée : les pauses (fenêtre quittée) ne comptent pas.
    pas = np.diff(temps, prepend=temps[0] - 1 / ips)
    rupture = np.concatenate([[True], segments[1:] != segments[:-1]])
    pas = np.where(rupture, 1 / ips, pas)
    horloge = np.cumsum(pas)
    duree = float(horloge[-1])

    appuis = _appuis(touches, segments)
    actif = touches.any(axis=1)

    mouvement = np.zeros(n)
    carte = np.zeros((GRILLE, GRILLE))
    for d in range(1, n, 512):
        f = min(n, d + 512)
        diff = np.abs(images[d:f].astype(np.int16) - images[d - 1:f - 1])
        diff[rupture[d:f]] = 0
        mouvement[d:f] = diff.mean(axis=(1, 2)) / 255 * 100
        carte += diff.reshape(f - d, GRILLE, 4, GRILLE, 4).mean(axis=(2, 4)).sum(axis=0)

    nb = max(1, min(TRANCHES, int(duree // 2)))
    tranche = np.minimum((horloge / duree * nb).astype(int), nb - 1)
    secondes = np.bincount(tranche, pas, nb)
    images_par = np.maximum(np.bincount(tranche, minlength=nb), 1)
    par_minute = np.bincount(tranche, appuis.sum(axis=1), nb) / np.maximum(secondes, 1e-6) * 60

    usage = [{"nom": nom, "appuis": int(appuis[:, i].sum()),
              "tenue": round(float(touches[:, i].mean() * 100), 1),
              "duree": round(float(touches[:, i].sum() / max(appuis[:, i].sum(), 1) * duree / n), 2)}
             for i, nom in enumerate(noms) if touches[:, i].any()]
    usage.sort(key=lambda t: -t["tenue"])

    return {
        "duree": round(duree, 1),
        "images": n,
        "ips": round(n / duree, 1),
        "appuis": int(appuis.sum()),
        "appuis_minute": round(float(appuis.sum() / duree * 60), 1),
        "temps_actif": round(float(actif.mean() * 100), 1),
        "pause_max": round(_plus_longue_serie(~actif, segments) * duree / n, 1),
        "certitude": round(float(np.nanmean(certitude) * 100), 1) if np.isfinite(certitude).any() else None,
        "touches": usage,
        "ensemble": _ensemble(touches > 0, noms),
        "chrono_certitude": _chrono_certitude(np.asarray(certitude, float), tranche, nb),
        "tranche_s": round(duree / nb, 2),
        "chrono_appuis": [round(float(v), 1) for v in par_minute],
        "chrono_mouvement": [round(float(v), 2) for v in np.bincount(tranche, mouvement, nb) / images_par],
        "carte": (carte / max(carte.max(), 1e-9)).round(3).tolist(),
    }


def decrire_coups(coups, touches, segments, noms, ips, humain):
    """Pour chaque coup reçu : quand, combien de vie perdue, et ce que faisait le joueur."""
    r = []
    for i, perte in coups:
        k = max(0, i - ips)
        while segments[k] != segments[i]:
            k += 1
        tenue = touches[k: i + 1].mean(axis=0)
        r.append({"image": int(i), "temps": round(i / ips, 1), "perte": round(perte * 100, 1),
                  "touches": [noms[j] for j in np.argsort(-tenue, kind="stable") if tenue[j] >= 0.3],
                  "humain": bool(humain[i])})
    return r


def decrire_infos(infos, nb):
    """Résumé de chaque zone surveillée : [(zone, valeurs)] à chaque image, sur nb tranches de temps."""
    r = []
    for z, v in infos:
        v = np.asarray(v, float) * (100 if z.type == "barre" else 1)
        connus = np.flatnonzero(np.isfinite(v))
        if not len(connus):
            continue
        # Médiane par tranche : une lecture ratée ne doit pas se voir. Un trou garde la valeur d'avant.
        chrono, avant = [], float(v[connus[0]])
        for part in np.array_split(v, nb):
            part = part[np.isfinite(part)]
            avant = float(np.median(part)) if len(part) else avant
            chrono.append(round(avant, 1))
        r.append({"nom": z.nom, "role": z.role, "type": z.type, "chrono": chrono,
                  "debut": round(float(np.median(v[connus[:8]])), 1), "fin": round(float(np.median(v[connus[-8:]])), 1),
                  "lisible": round(100 * len(connus) / len(v))})
    return r


def gain_minute(sessions, nom):
    """Progression par minute d'un score, ou None s'il n'a jamais été surveillé."""
    g = [(i["fin"] - i["debut"], s["duree"]) for s in sessions for i in s["infos"] if i["nom"] == nom]
    return sum(x for x, _ in g) * 60 / max(sum(d for _, d in g), 1) if g else None


def _remarques_scores(s, autres):
    r = []
    for i in s["infos"]:
        if i["role"] != "score":
            continue
        t = f"{i['nom']} : de {nombre(i['debut'])} à {nombre(i['fin'])}, soit {nombre(gain_minute([s], i['nom']), 1)} par minute"
        lui = gain_minute(autres, i["nom"])
        if lui is not None:
            t += f", contre {nombre(lui, 1)} pour {'toi' if s['auteur'] == 'robot' else 'le robot'}"
        r.append(t + ".")
    return r


def profil(sessions):
    """Temps de maintien moyen (%) de chaque touche, pondéré par la durée des sessions."""
    total = sum(s["images"] for s in sessions)
    somme = {}
    for s in sessions:
        for t in s["touches"]:
            somme[t["nom"]] = somme.get(t["nom"], 0) + t["tenue"] * s["images"]
    return {n: v / total for n, v in somme.items()} if total else {}


def ressemblance(a, b):
    """0 à 100 : à quel point deux profils répartissent leurs touches pareil."""
    sa, sb = sum(a.values()), sum(b.values())
    if not sa or not sb:
        return None
    return round(100 * sum(min(a.get(n, 0) / sa, b.get(n, 0) / sb) for n in a.keys() | b.keys()))


def format_duree(s):
    s = int(round(s))
    return f"{s // 60} min {s % 60:02d}" if s >= 60 else f"{s} s"


def nombre(v, decimales=0):
    return f"{v:.{decimales}f}".replace(".", ",")


def coups_minute(sessions):
    """Coups reçus par minute, sur les sessions où la vie était surveillée. None sinon."""
    s = [x for x in sessions if x["coups"] is not None]
    return sum(len(x["coups"]) for x in s) * 60 / max(sum(x["duree"] for x in s), 1) if s else None


def _remarques_coups(s, autres):
    if s["coups"] is None:
        return []
    n = len(s["coups"])
    if not n:
        return ["Aucun coup reçu. Intouchable !"]
    r = [f"{n} coup{'s' * (n > 1)} reçu{'s' * (n > 1)}, soit {nombre(coups_minute([s]), 1)} par minute."]
    lui = coups_minute(autres)
    if lui is not None:
        r[0] = r[0][:-1] + (f", contre {nombre(lui, 1)} pour {'toi' if s['auteur'] == 'robot' else 'le robot'}.")
    r.append(f"Meilleure série sans coup : {format_duree(sans_coup(s))}.")
    memes = {}
    for c in s["coups"]:
        cle = " + ".join(etiquette(t) for t in c["touches"][:2]) or "rien du tout"
        memes[cle] = memes.get(cle, 0) + 1
    cle = max(memes, key=memes.get)
    if memes[cle] >= 3:
        r.append(f"Le piège habituel : {memes[cle]} coups pris en tenant {cle}.")
    return r


def remarques(s, autres):
    """Quelques phrases tirées des chiffres. `autres` : sessions de l'autre joueur (humain/robot)."""
    from . import combat, reglages      # ici, car ces modules se servent de celui-ci
    r = []
    robot = s["auteur"] == "robot"
    qui = "Le garde" if s["garde"] else "Le bot expert" if s["expert"] else "Le robot"
    if robot and s["images_humaines"]:
        r.append(f"Tu as repris la main pendant {format_duree(s['images_humaines'] / s['ips'])} : "
                 "il en tiendra compte au prochain entraînement.")
    r += _remarques_scores(s, autres)
    r += _remarques_coups(s, autres)
    r += combat.phrases(s, autres)
    if s["images_ratees"]:
        r.append(f"Ratés signalés avec {reglages.touche('oups')} : {format_duree(s['images_ratees'] / s['ips'])}, il ne les copiera pas.")
    if not s["touches"]:
        return r + [f"{qui} n'a touché à rien. Contemplatif." if robot else "Tu n'as touché à rien. Contemplatif."]
    t = s["touches"][0]
    r.append(f"Touche préférée : {etiquette(t['nom'])}, enfoncée {nombre(t['tenue'])} % du temps.")
    if s["ensemble"]:
        noms, part = s["ensemble"][0]
        r.append(f"Combinaison favorite : {' + '.join(etiquette(n) for n in noms)}, {nombre(part)} % du temps.")
    h = s["chrono_certitude"]
    if robot and h and len(h) >= 4 and min(h) < np.mean(h) - 5:
        r.append(f"Moment où {'il' if qui == 'Le robot' else qui.lower()} hésite le plus : vers {format_duree(int(np.argmin(h)) * s['tranche_s'])}. "
                 "Montre-lui ce passage.")
    c = s["chrono_appuis"]
    if len(c) >= 4 and max(c) > 0:
        i = int(np.argmax(c))
        r.append(f"Moment le plus nerveux vers {format_duree(i * s['tranche_s'])} : "
                 f"{nombre(c[i])} appuis par minute.")
        q = max(1, len(c) // 4)
        debut, fin = np.mean(c[:q]), np.mean(c[-q:])
        if debut > 0 and abs(fin - debut) / debut >= 0.25:
            r.append(f"Le rythme {'monte' if fin > debut else 'baisse'} de "
                     f"{nombre(abs(fin - debut) / debut * 100)} % entre le début et la fin.")
    if s["pause_max"] >= 5:
        r.append(f"Plus longue période sans toucher à rien : {format_duree(s['pause_max'])}.")
    if autres:
        v = ressemblance(profil([s]), profil(autres))
        if v is not None:
            r.append(f"{f'{qui} répartit ses touches comme toi' if robot else 'Répartition des touches proche du robot'}"
                     f" à {v} %.")
    return r
