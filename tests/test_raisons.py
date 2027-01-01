import json
import time

import joueurs
import numpy as np
import pytest

from robot import infos, raisons, sessions
from robot.raisons import IPS, Raison, Reflexion
from survie import Joueur, Survie

FOND = np.random.default_rng(5).integers(0, 255, (400, 84, 84), np.uint8)


@pytest.fixture(autouse=True)
def racine(tmp_path, monkeypatch):
    monkeypatch.setattr(sessions, "RACINE", tmp_path)


def trouvees(jeu="Jeu"):
    return {r.touche: r for r in raisons.comprendre(jeu)}


@pytest.mark.parametrize("graine", range(3))
def test_retrouve_les_vraies_raisons(graine):
    joueurs.sauver("Jeu", *joueurs.partie(graine=graine, soin=0.4, recharge=2, esquive=0.9))
    r = trouvees()
    assert set(r) == {"E", "R", "L"}
    assert (r["E"].info, r["E"].signe, r["E"].effet, r["E"].sens) == ("Ma vie", "<", "Ma vie", 1)
    assert 0.3 <= r["E"].seuil <= 0.5 and 2 < r["E"].tenir < 3
    assert (r["R"].info, r["R"].signe) == ("Munitions", "<") and 1 <= r["R"].seuil <= 4
    assert r["L"].genre == "coup"


@pytest.mark.parametrize("graine", range(4))
def test_n_invente_pas_de_raison(graine):
    joueurs.sauver("Jeu", *joueurs.partie(graine=50 + graine, soin_inutile=2))
    assert not trouvees()


def test_joueur_distrait_et_plusieurs_parties():
    for g in range(2):
        joueurs.sauver("Jeu", *joueurs.partie(minutes=3, graine=g, soin=0.4, recharge=2, oubli=0.2, soin_inutile=0.5))
        time.sleep(1.1)     # une session par seconde au plus
    r = trouvees()
    assert r["E"].info == "Ma vie" and not r["E"].stricte     # il l'a parfois pressée sans raison : jamais interdite


def test_une_touche_a_deux_usages():
    """E tenu pour se soigner, E tapoté n'importe quand pour parler, comme dans Nétherion."""
    im, t, v, m = joueurs.partie(graine=4, soin=0.4)
    h, e = np.random.default_rng(1), joueurs.NOMS.index("E")
    for i in np.flatnonzero(h.random(len(t)) < 4 / 900):
        if not t[max(0, i - 20):i + 20, e].any():
            t[i:i + 3, e] = 1
    joueurs.sauver("Jeu", im, t, v, m)
    r = trouvees()["E"]
    assert r.info == "Ma vie" and r.geste == "long" and not r.stricte and r.tenir > 2 and "Tu tiens E" in str(r)


def test_sans_partie_ni_info(tmp_path):
    assert raisons.comprendre("Rien") == [] and not raisons.Reflexion.du_jeu("Rien").actif
    im, t, v, m = joueurs.partie(minutes=1)
    joueurs.sauver("Jeu", im, t, np.full_like(v, np.nan), np.full_like(m, np.nan))
    assert raisons.comprendre("Jeu") == []
    raisons._fichier("Jeu").write_text("{abîmé", encoding="utf8")
    assert raisons.charger("Jeu") == ([], {})


def test_une_raison_refusee_le_reste():
    joueurs.sauver("Jeu", *joueurs.partie(graine=1, soin=0.4, recharge=2))
    liste, habitudes = raisons.comprendre("Jeu"), raisons.charger("Jeu")[1]
    next(r for r in liste if r.touche == "E").refusee = True
    raisons.sauver("Jeu", liste, habitudes)
    assert {r.touche: r.refusee for r in raisons.comprendre("Jeu")} == {"E": True, "R": False}
    assert [r.touche for r in Reflexion.du_jeu("Jeu").raisons] == ["R"]
    json.loads(raisons._fichier("Jeu").read_text(encoding="utf8"))


# ------------------------------------------------ pendant le jeu

SOIN = dict(touche="E", genre="info", info="Ma vie", signe="<", seuil=0.4, barre=True, fois=9, total=9, tenir=2.0, effet="Ma vie", sens=1)


def jouer(r, voulues, vies, habitudes=None, fixe=False):
    """voulues : touches du réseau à chaque image, ou une fonction de l'indice. Renvoie ce qui est vraiment pressé."""
    f = Reflexion(r, habitudes or {"repetitions": {}, "fige": 2.0, "marche": ["DROITE", "GAUCHE"]})
    sortie = [f.appliquer(voulues(i) if callable(voulues) else voulues, FOND[0 if fixe else i % 400], {"Ma vie": v}, i / 15, "Ma vie")
              for i, v in enumerate(vies)]
    return f, sortie


def appuis(sortie, touche):
    t = [touche in s for s in sortie]
    return sum(b and not a for a, b in zip([False] + t, t))


def test_pas_de_soin_quand_la_vie_est_pleine():
    r = [Raison(**SOIN, stricte=True)]
    f, s = jouer(r, {"E", "DROITE"}, [1.0] * 60)
    assert all(x == {"DROITE"} for x in s) and f.bilan["inutiles"] == 1 and "E" in f.pense
    assert all("E" in x for x in jouer(r, {"E"}, [0.2] * 60)[1])        # blessé : il peut
    assert all("E" in x for x in jouer(r, {"E"}, [None] * 60)[1])       # vie cachée : il ne sait pas, donc il laisse faire
    assert all("E" in x for x in jouer([Raison(**SOIN)], {"E"}, [1.0] * 60)[1])


def test_geste_oublie_puis_abandon_si_ca_ne_sert_a_rien():
    r = [Raison(**SOIN, reflexe=2.0)]
    f, s = jouer(r, set(), [1.0] * 30 + [0.2] * 900)
    assert not any(s[:58]) and appuis(s, "E") == 3 and f.bilan["rappels"] == 3   # sans effet : trois essais, pas plus
    assert sum("E" in x for x in s[:120]) >= 28                                  # tenu jusqu'au bout
    vies = [0.2] * 70 + [0.9] * 100 + [0.2] * 70
    assert appuis(jouer(r, set(), vies)[1], "E") == 2                             # une nouvelle blessure, un nouveau soin


def test_action_longue_menee_au_bout_puis_lachee_si_gueri():
    r = [Raison(**SOIN)]
    s = jouer(r, lambda i: {"E"} if i < 5 else set(), [0.2] * 60)[1]
    assert sum("E" in x for x in s) >= 29
    s = jouer(r, lambda i: {"E"} if i < 5 else set(), [0.2] * 10 + [0.9] * 50)[1]
    assert sum("E" in x for x in s) == 10


def test_le_campeur_du_coffre():
    """Ouvrir et fermer en boucle devant le même écran : il arrête et s'en va."""
    f, s = jouer([], lambda i: {"B"} if i % 10 < 3 else set(), [1.0] * 450, {"repetitions": {"B": 1}, "fige": 60, "marche": ["DROITE"]}, fixe=True)
    assert f.bilan["boucles"] >= 1 and appuis(s, "B") <= 8 and any("DROITE" in x for x in s)
    # Le joueur aussi martelait cette touche : il a le droit.
    f, s = jouer([], lambda i: {"B"} if i % 10 < 3 else set(), [1.0] * 450, {"repetitions": {"B": 70}, "fige": 60, "marche": ["DROITE"]}, fixe=True)
    assert not f.bilan["boucles"] and appuis(s, "B") == 45


def test_coince_il_va_voir_ailleurs():
    f, s = jouer([], {"DROITE"}, [1.0] * 400, {"repetitions": {}, "fige": 2.0, "marche": ["DROITE", "GAUCHE"]}, fixe=True)
    assert f.bilan["figes"] >= 2 and any(x == {"GAUCHE"} for x in s)
    f, s = jouer([], {"DROITE"}, [1.0] * 400)
    assert not f.bilan["figes"] and all(x == {"DROITE"} for x in s)


def test_coince_dans_un_menu_il_essaie_les_autres_touches():
    """Marcher ne sert à rien dans une boutique : il essaie les touches du joueur, et s'arrête quand l'écran change."""
    h = {"repetitions": {"E": 0, "J": 1, "ENTREE": 0, "CLIC_G": 3}, "fige": 2.0, "marche": ["DROITE", "GAUCHE"]}
    f, s = jouer([], set(), [1.0] * 600, h, fixe=True)
    assert all(appuis(s, n) for n in ("E", "J", "ENTREE")) and not appuis(s, "CLIC_G")
    assert min(i for i, x in enumerate(s) if x & {"E", "J", "ENTREE"}) > 8 * 15       # pas tout de suite
    f, s = jouer([], {"DROITE"}, [1.0] * 400, h)
    assert not any(appuis(s, n) for n in ("E", "J", "ENTREE"))


def test_il_campe_malgre_une_bougie_qui_bouge():
    """Le décor ne change pas, mais un petit truc s'agite : il doit quand même partir, en sautant."""
    scene = np.repeat(FOND[:1], 60, axis=0).copy()
    for i in range(60):
        scene[i, 40:52, 8:20] = 255 * (i % 2)
    habitudes = {"repetitions": {}, "fige": 60, "lieu": 20, "sur_place": 6.8, "elan": "ESPACE", "marche": ["DROITE", "GAUCHE"]}

    def essai(h):
        f = Reflexion([], h)
        return f, [f.appliquer(set(), scene[i % 60], {}, i / 15) for i in range(600)]
    f, s = essai(habitudes)
    assert f.bilan["figes"] >= 2 and not any(s[:150])
    assert any("DROITE" in x for x in s) and any("GAUCHE" in x for x in s) and appuis(s, "ESPACE") >= 4
    f, s = essai({**habitudes, "lieu": 200, "sur_place": 200})      # jeu à décor fixe : rester là est normal
    assert not f.bilan["figes"] and not any(s)


def test_un_decor_fixe_n_ennuie_pas():
    im, t, v, m = joueurs.partie(minutes=0.6)
    joueurs.sauver("Jeu", np.repeat(im[:1], len(im), axis=0), t, v, m)
    raisons.comprendre("Jeu")
    assert Reflexion.du_jeu("Jeu").ennui > 1e6 and Reflexion.du_jeu("Jeu").campement > 1e6


def test_les_allers_retours_sont_aussi_du_camping():
    f = Reflexion([], {"repetitions": {}, "fige": 60, "lieu": 20, "sur_place": 6.8, "elan": None, "marche": ["DROITE", "GAUCHE"]})
    s = [f.appliquer({"HAUT"}, FOND[(i // 45) % 2], {}, i / 15) for i in range(900)]      # deux endroits, 3 s chacun
    assert not any("DROITE" in x for x in s[:29 * 15]) and any("DROITE" in x for x in s)
    f.reprendre()
    s = [f.appliquer({"HAUT"}, FOND[i // 45], {}, 100 + i / 15) for i in range(900)]        # toujours du nouveau
    assert all(x == {"HAUT"} for x in s)


def test_sans_rien_savoir_il_ne_touche_a_rien():
    f = Reflexion([], {})
    assert f.appliquer({"E", "B"}, FOND[0], {}, 0.0) == {"E", "B"} and f.bilan_ecrit() == ""


def test_parties_au_hasard():
    """Des milliers d'images n'importe comment : jamais de touche inconnue ni de geste interdit."""
    h = np.random.default_rng(3)
    for _ in range(25):
        r = [Raison("E", "info", "Ma vie", "<", float(h.uniform(0.1, 0.9)), True, stricte=bool(h.random() < 0.5), reflexe=float(h.choice([0, 2])),
                    tenir=float(h.uniform(0.1, 3))), Raison("L", "coup", reflexe=1.0)]
        f, avant = Reflexion(r, {"repetitions": {"J": 2}, "fige": 3.0, "marche": ["DROITE"]}), set()
        for i in range(300):
            v = None if h.random() < 0.1 else float(h.random())
            s = f.appliquer({n for n in ("E", "L", "J", "DROITE", "GAUCHE") if h.random() < 0.3}, FOND[int(h.integers(4))], {"Ma vie": v}, i / 15, "Ma vie")
            assert s <= {"E", "L", "J", "DROITE", "GAUCHE"}
            if r[0].stricte and "E" in s - avant and v is not None:
                assert v <= r[0].seuil + 0.051
            avant = s
        f.bilan_ecrit()


def enregistrer_survie(graine, minutes=9):
    s = Survie(graine)
    j, im, t, v, m = Joueur(s, graine), [], [], [], []
    for _ in range(int(minutes * 900)):
        i, a = s.infos(), j.jouer()
        im.append(s.image())
        v.append(i["Ma vie"] or 0.0)
        m.append(i["Munitions"])
        t.append([n in a for n in joueurs.NOMS])
        s.pas(a)
    joueurs.sauver("Survie", np.stack(im), np.array(t, np.uint8), np.array(v, np.float32), np.array(m, np.float32))


def jouer_survie(graine, reflexion=None, minutes=3, maladresse=0.2):
    """Un joueur qui oublie souvent ses gestes et en fait d'autres pour rien, relu ou non par la réflexion."""
    s, h = Survie(graine), np.random.default_rng(graine)
    j, echelle, avant, perdue, parasite = Joueur(s, graine), infos.Echelle.neuve("Ma vie", 0.7), set(), set(), (0, None)
    for k in range(minutes * 900):
        t, i = j.jouer(), s.infos()
        for n in t - avant - {"GAUCHE", "DROITE"}:
            (perdue.add if h.random() < maladresse else perdue.discard)(n)
        avant = set(t)
        t -= perdue
        if h.random() < 0.02:
            parasite = (k + int(h.integers(2, 35)), h.choice(["E", "R", "L", "B"]))
        if k < parasite[0]:
            t.add(str(parasite[1]))
        if reflexion:
            lues = echelle.appliquer({"Ma vie": 0.0 if i["Ma vie"] is None else i["Ma vie"] * 0.7, "Munitions": i["Munitions"]})
            t = reflexion.appliquer(t, s.image(), lues, k / 15, "Ma vie")
        s.pas(t)
    return s.bilan


def test_reflechir_aide_un_joueur_maladroit():
    enregistrer_survie(1)
    assert {r.touche for r in raisons.comprendre("Survie")} == {"E", "R", "L"}
    total = {False: np.zeros(3), True: np.zeros(3)}
    for g in range(20, 56):
        for avec in total:
            b = jouer_survie(g, Reflexion.du_jeu("Survie") if avec else None)
            total[avec] += [b["tues"], b["morts"], b["potions_perdues"] + b["recharges_inutiles"]]
    sans, avec = total[False], total[True]
    assert avec[1] < sans[1] and avec[0] - 5 * avec[1] > sans[0] - 5 * sans[1] and avec[2] < 0.3 * sans[2]


def test_une_longue_pause_ne_le_bloque_pas_pour_toujours():
    """Une heure de jeu avec une seule pause d'une minute : coincé, il doit quand même se dégager."""
    from robot import raisons as r
    h = np.random.default_rng(0)
    n = 20 * 60 * IPS
    decors = np.repeat(h.integers(0, 255, (n // (4 * IPS), 84, 84), np.uint8), 4 * IPS, axis=0)     # un nouvel endroit toutes les 4 s
    decors[6000:6000 + 90 * IPS] = decors[6000]
    touches = {"DROITE": np.ones(n, bool), "ESPACE": np.arange(n) % 30 < 5, "J": np.arange(n) % 20 < 3}
    p = {"n": n, "images": decors, "humain": np.ones(n, bool), "segments": np.zeros(n, int), "touches": touches}
    habitudes = r._habitudes([p], sorted(touches))
    assert habitudes["lieu"] < 10 and habitudes["sur_place"] < 10 and habitudes["fige"] < 10
    assert habitudes["elans"] == ["J", "ESPACE"]
    f = Reflexion([], habitudes)
    presse, mur = set(), h.integers(0, 255, (84, 84), np.uint8)
    for i in range(25 * IPS):
        presse |= f.appliquer({"DROITE"}, mur, {}, i / IPS)
    assert presse == {"DROITE", "J", "ESPACE"} and f.bilan["figes"] >= 1
    p["images"] = np.repeat(mur[None], n, axis=0)       # un jeu à décor fixe : rester là est normal
    assert r._habitudes([p], sorted(touches))["lieu"] >= 1000


def test_de_vieilles_habitudes_sont_recalculees(tmp_path, monkeypatch):
    from robot import raisons as r
    monkeypatch.setattr(sessions, "RACINE", tmp_path)
    r.sauver("Jeu", [], {"repetitions": {}, "fige": 1.0, "lieu": 67.0})
    assert not r.existe("Jeu")
    r.sauver("Jeu", [], {"v": r.VERSION})
    assert r.existe("Jeu")
