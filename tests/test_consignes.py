import random
from pathlib import Path

import pytest

from robot import consignes, infos, interface, sessions
from robot.consignes import Consignes, Regle, comprendre
from test_interface import fenetre  # noqa: F401
from test_moteur import attendre, jeu  # noqa: F401

ZONES = [infos.Zone("Ma vie", "vie", "barre", (0, 0, 1, 1)), infos.Zone("Munitions", "info", "nombre", (0, 0, 1, 1))]


@pytest.mark.parametrize("ligne, attendu", [
    ("N'appuie jamais sur E", Regle("interdire", "E")),
    ("n'utilise pas la touche « e », parce que ça ouvre le stockage", Regle("interdire", "E")),
    ("ne saute jamais", Regle("interdire", "ESPACE")),
    ("jamais de clic droit !", Regle("interdire", "CLIC_D")),
    ("n’appuie pas sur E plus d'une fois toutes les 10 secondes", Regle("espacer", "E", 10)),
    ("pas plus d'un E toutes les 2 minutes", Regle("espacer", "E", 120)),
    ("appuie sur R toutes les 30 secondes", Regle("repeter", "R", 30)),
    ("Si ma vie passe sous 30%, recule", Regle("si", info="Ma vie", signe="<", seuil=30, action="reculer", barre=True)),
    ("quand munitions = 0, appuie sur R", Regle("si", "R", info="Munitions", signe="=", seuil=0, action="touche")),
    ("si mes munitions dépassent 50 alors arrête-toi", Regle("si", info="Munitions", signe=">", seuil=50, action="arreter")),
])
def test_comprendre(ligne, attendu):
    assert comprendre(ligne, ZONES) == attendu and str(attendu)


@pytest.mark.parametrize("ligne, indice", [
    ("il y a des ratons la nuit", "montre-le-moi"), ("sois plus malin", "pas compris"), ("si le mana passe sous 3, recule", "Je connais : Ma vie"),
    ("si munitions est bas, recule", "nombre"), ("appuie sur E", "Quand"), ("si ma vie passe sous 30, danse", "Apprends-la-moi"),
    ("explore tout le niveau", "montre-le-moi"), ("évite les pièges", "montre-le-moi"), ("recharger = beaucoup", "Quelle touche"),
])
def test_dire_quand_on_ne_comprend_pas(ligne, indice):
    assert indice in comprendre(ligne, ZONES)


VIE = {"info": "Ma vie", "barre": True}
JEU = consignes.actions("netherion")


@pytest.mark.parametrize("ligne, attendu", [
    ("attaque sans arrêt", Regle("repeter", "J", 0.5)),
    ("attak tlt", Regle("repeter", "J", 0.5)),
    ("cours tout le temps", Regle("tenir", "MAJ")),
    ("arrête de sauter", Regle("interdire", "ESPACE")),
    ("ne parle à personne", Regle("interdire", "E")),
    ("n'utilise jamais la griffe", Regle("interdire", "C")),
    ("utilise l'onde toutes les dix secondes", Regle("repeter", "R", 10)),
    ("soigne-toi quand t'es blessé", Regle("si", "E", action="touche", tenir=2.6, seuil=60, **VIE)),
    ("si ma vie est à 50% ou moins, soigne toi", Regle("si", "E", action="touche", tenir=2.6, seuil=50, **VIE)),
    ("quand il me reste moins de 20% de vie fuis", Regle("si", action="reculer", seuil=20, **VIE)),
    ("quand je prends un coup, esquive", Regle("si", "L", action="touche", signe="coup", **VIE)),
    ("ne saute pas quand ma vie est basse", Regle("si", "ESPACE", action="interdire", seuil=30, **VIE)),
    ("reste immobile si je suis presque mort", Regle("si", action="immobile", seuil=20, **VIE)),
    ("va à droite", Regle("aller", sens=1)),
    ("ne va jamais à gauche", Regle("interdire", sens=-1)),
    ("arrête-toi après une demi-heure", Regle("duree", delai=1800)),
])
def test_comprendre_ses_mots_a_lui(ligne, attendu):
    assert comprendre(ligne, ZONES, JEU) == attendu and str(attendu)


def test_ses_propres_mots_et_plusieurs_ordres():
    lues = consignes.lire("invoque toutes les 20 secondes\ninvoquer = T\nsi je suis presque mort, recule et n'attaque pas", ZONES, JEU)
    assert [r for _, r in lues] == [
        Regle("repeter", "T", 20), Regle("definir", "T", info="invoquer"),
        Regle("si", action="reculer", seuil=20, **VIE), Regle("si", "J", action="interdire", seuil=20, **VIE)]


def test_les_exemples_sont_tous_compris():
    for texte, jeu_ in ((consignes.EXEMPLES, "Jeu"), (consignes.EXEMPLES_ACTIONS, "netherion")):
        for phrase, r in consignes.lire(texte, ZONES, consignes.actions(jeu_)):
            assert isinstance(r, Regle), (phrase, r)


def resume(r):
    """Une règle en quelques mots, comme dans consignes.txt."""
    if not isinstance(r, Regle):
        return "?"
    plus = (f" x{r.fois}" if r.fois > 1 else "") + (f" {r.pendant:g}s" if r.pendant else "") + (" garde" if r.maintenir else "") + (f" apres {r.depuis:g}s" if r.depuis else "")
    if r.genre == "si":
        quoi = {"touche": r.touche, "interdire": f"interdire{r.sens}" if r.sens else f"interdire {r.touche}", "cliquer": f"cliquer [{r.cible}]",
                "aller": f"aller{r.sens}", "seulement": f"seulement {r.touche}", "que": f"que {r.touche}"}.get(r.action, r.action)
        dites = [signe if signe in ("coup", "calme", "bloque") else f"{signe} [{info}]" if signe in ("texte", "absent", "geste") else f"{signe} {seuil:g}"
                 for info, signe, seuil, _ in r.conditions]
        return f"si {quoi}{plus} {' & '.join(dites)}" + (f" /{r.delai:g}" if r.delai else "")
    if r.genre in ("immobile", "obeir"):
        return r.genre
    if r.genre == "duree" or r.sens:
        return f"duree {r.delai:g}" if r.genre == "duree" else f"{r.genre}{r.sens}" + (f"{plus} {r.delai:g}" if r.genre == "repeter" else "")
    return f"{r.genre} {r.touche}{plus}" + (f" {r.delai:g}" if r.genre in ("repeter", "espacer") and r.delai != 0.5 else "")


AUTRE_JEU = [infos.Zone(n, r, t, (0, 0, 1, 1)) for n, r, t in (
    ("Ma vie", "vie", "nombre"), ("Énergie", "info", "barre"), ("Argent", "score", "nombre"),
    ("Munitions", "info", "nombre"), ("Munitions lourdes", "info", "nombre"))]


@pytest.mark.parametrize("fichier, zones, connues", [("consignes", ZONES, JEU), ("consignes_autre_jeu", AUTRE_JEU, {})])
def test_des_centaines_de_phrases(fichier, zones, connues):
    """Mieux vaut avouer qu'on ne comprend pas que comprendre de travers."""
    rates = []
    for ligne in (Path(__file__).parent / f"{fichier}.txt").read_text(encoding="utf8").splitlines()[1:]:
        phrase, attendu = ligne.rsplit("|", 1)
        lu = [resume(r) for _, r in consignes.lire(phrase, zones, connues)]
        if lu != attendu.split(";") and not (attendu == "?" and set(lu) <= {"?"}):
            rates.append((phrase, attendu, lu))
    assert not rates


def test_parties_au_hasard():
    """Des consignes tirées au sort, même contradictoires : jamais une touche interdite, jamais un appui trop tôt."""
    lignes = (Path(__file__).parent / "consignes.txt").read_text(encoding="utf8").splitlines()[1:]
    bonnes = [l.rsplit("|", 1)[0] for l in lignes if not l.endswith("|?")]
    hasard = random.Random(3)
    for _ in range(150):
        regles = [r for _, r in consignes.lire("\n".join(hasard.sample(bonnes, 8)), ZONES, JEU) if isinstance(r, Regle)]
        c, vie, dernier = Consignes(regles), 1.0, {}
        for k in range(150):
            t, vie = k / 15, min(1, max(0, vie + hasard.choice([0] * 20 + [-0.1, 0.05])))
            lues, avant = {"Ma vie": hasard.choice([vie] * 9 + [None]), "Munitions": hasard.choice([None, 0, 3, 40])}, c.avant
            touches = c.appliquer({x for x in ("Q", "D", "ESPACE", "J", "L", "E", "C", "MAJ") if hasard.random() < 0.25}, lues, t)
            for n, r in enumerate(regles):
                active = r.genre == "interdire" or r.genre == "si" and r.action == "interdire" and c._vraie(r, lues, t)
                if active:
                    assert not touches & ({p[r.sens > 0] for p in c.paires} if r.sens else {r.touche}), (r, touches)
                if r.genre == "espacer" and r.touche in touches and r.touche not in avant:
                    assert t - dernier.get(n, -1e9) >= r.delai, r
                    dernier[n] = t


def test_echelle_de_vie(tmp_path, monkeypatch):
    monkeypatch.setattr(sessions, "RACINE", tmp_path)

    def lire(e, *valeurs):
        return [e.appliquer({"Ma vie": v, "Munitions": 3})["Ma vie"] for v in valeurs]
    e = infos.Echelle("Jeu", ZONES)
    assert lire(e, *[0.72] * 6)[-1] == 1.0                                  # pleine : 100 %, même si la zone déborde
    assert lire(e, *[0.36] * 6)[-1] == pytest.approx(0.5)
    assert set(lire(e, 0.0, 0.36, 0.0, 0.0, 0.36)) == {0.5}                 # la barre clignote : même vie
    assert lire(e, *[0.0] * 16)[-1] is None                                 # caché pour de bon
    assert set(lire(e, 0.0, 0.0, 0.24, 0.3, 0.36, 0.36)) == {None}          # retour en fondu : on attend
    lire(e, *[0.36] * 5)
    assert min(lire(e, 0.36, 0.36, 0.36, 0.1, 0.36, 0.36, 0.36, 0.36)) == pytest.approx(0.5)  # clignotement ignoré
    assert lire(e, *[0.05] * 5, 0.0)[-1] == 0.0                             # vraie mort
    assert lire(infos.Echelle("Jeu", ZONES), *[0.36] * 5)[-1] == pytest.approx(0.5)  # échelle retenue
    assert infos.Echelle("Jeu", ZONES).appliquer({"Ma vie": None, "Munitions": 3}) == {"Ma vie": None, "Munitions": 3}


def test_contradictions():
    def soucis(texte):
        return consignes.contradictions(consignes.lire(texte, ZONES, JEU))
    assert "J est interdit" in soucis("attaque sans arrêt\nn'attaque jamais")[0]
    assert len(soucis("va à droite\nva à gauche")) == 1 and "côté" in soucis("va à droite\nne va jamais à droite")[0]
    assert not soucis("attaque sans arrêt\nva à droite\nsi je suis presque mort, n'attaque pas")


def jouer(textes, touches, lues=None, images=60):
    c = Consignes([comprendre(t, ZONES, JEU) for t in textes])
    return c, [c.appliquer(touches, lues or {}, 100 + k / 15) for k in range(images)]


def test_interdire_espacer_repeter():
    assert all(t == {"D"} for t in jouer(["jamais E"], {"E", "D"})[1])
    c = Consignes([comprendre("pas plus d'un E toutes les 2 secondes")])  # le robot matraque E, une image sur deux
    appuis = [c.appliquer({"E"} if k % 2 else set(), {}, k / 15) for k in range(90)]
    assert sum("E" in a for a in appuis) == 3
    appuis = ["R" in t for t in jouer(["appuie sur R toutes les 1 secondes"], set(), images=45)[1]]
    assert sum(b and not a for a, b in zip([False] + appuis, appuis)) == 2 and not appuis[0]
    assert not any("R" in t for t in jouer(["appuie sur R toutes les 1 secondes", "jamais R"], set())[1])


def test_conditions():
    assert jouer(["si ma vie passe sous 30, recule"], {"D"}, {"Ma vie": 0.8})[1][-1] == {"D"}
    assert all(t == {"Q"} for t in jouer(["si ma vie passe sous 30, recule"], {"D"}, {"Ma vie": 0.2})[1])
    assert jouer(["si ma vie passe sous 30, recule"], {"D"}, {"Ma vie": None})[1][-1] == {"D"}
    c, t = jouer(["si munitions = 0, appuie sur R", "si munitions est à 0, arrête-toi"], set(), {"Munitions": 0})
    assert t[0] == {"R"} and t[5] == set() and "Munitions" in c.arret


def test_se_soigner_sans_bouger():
    """E reste enfoncé 2,6 s sans bouger, une fois toutes les 5 s, même si la vie remonte entre-temps."""
    _, t = jouer(["soigne-toi quand tu es blessé"], {"D", "J"}, {"Ma vie": 0.4}, images=75)
    assert all(x == {"E", "J"} for x in t[:38]) and all(x == {"D", "J"} for x in t[42:])


def test_condition_avec_un_rythme():
    _, t = jouer(["si ma vie est basse, esquive toutes les 2 secondes"], {"D"}, {"Ma vie": 0.2}, images=89)
    appuis = ["L" in x for x in t]
    assert appuis[0] and sum(b and not a for a, b in zip([False] + appuis, appuis)) == 3


def test_reagir_a_un_coup():
    c = Consignes([comprendre("quand je prends un coup, esquive", ZONES, JEU)])
    vies = [0.9] * 10 + [0.7] * 30 + [None] * 5 + [0.9] * 10  # un coup, puis la barre disparaît et la vie remonte
    t = [c.appliquer({"D"}, {"Ma vie": v}, 5 + k / 15) for k, v in enumerate(vies)]
    assert not any("L" in x for x in t[:10]) and "L" in t[10] and not any("L" in x for x in t[26:])


def test_direction_course_et_duree():
    assert jouer(["va à droite"], {"Q"})[1][-1] == {"D"} and jouer(["va à droite"], {"GAUCHE", "J"})[1][-1] == {"DROITE", "J"}
    assert jouer(["ne va jamais à gauche"], {"Q", "J"})[1][-1] == {"J"}
    assert all("MAJ" in t for t in jouer(["cours tout le temps"], {"D"})[1])
    c = Consignes([comprendre("va à droite")])     # il garde les touches de déplacement du robot
    assert [c.appliquer(t, {}, k) for k, t in enumerate(({"GAUCHE"}, set()))] == [{"DROITE"}, {"DROITE"}]
    c, _ = jouer(["joue 2 secondes"], {"D"}, images=25)
    assert c.arret is None
    c, _ = jouer(["joue 2 secondes"], {"D"}, images=35)
    assert "2 s" in c.arret


def test_le_robot_obeit(jeu):  # noqa: F811
    m, s = jeu
    consignes.sauver("Jeu", "n'utilise jamais la flèche droite\nappuie sur R toutes les 0,3 secondes")
    m.jouer_expert(1, "Jeu")
    attendre(lambda: ("R", True) in s.envois and ("R", False) in s.envois)
    assert "DROITE" not in {n for n, _ in s.envois}


def test_dialogue(fenetre):  # noqa: F811
    d = interface.DialogueConsignes(fenetre, "Jeu")
    d.texte.setPlainText("jamais E\nblabla")
    assert "✓ Je n'utiliserai jamais E." in d.compris.text() and "✗ « blabla »" in d.compris.text()
    d.accept()
    assert consignes.charger("Jeu") == "jamais E\nblabla" and sessions.dossier_jeu("Jeu").exists()
