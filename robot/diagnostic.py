"""« Tout vérifier » : ce qui marche, ce qui coince, et un rapport à copier. Rien n'est envoyé nulle part."""
import platform
import shutil
import sys
import time
import traceback
from datetime import datetime
from importlib import metadata
from pathlib import Path

import numpy as np

from . import sessions

BON, MOYEN, MAUVAIS = "bon", "moyen", "mauvais"
TAILLE_JOURNAL = 60_000


def _journal():
    return sessions.RACINE / "erreurs.log"


def noter_erreur(quoi):
    """Garde la trace de l'erreur en cours. Ne doit jamais en provoquer une autre."""
    try:
        f = _journal()
        f.parent.mkdir(parents=True, exist_ok=True)
        avant = f.read_text(encoding="utf8", errors="replace") if f.exists() else ""
        neuf = f"--- {datetime.now():%Y-%m-%d %H:%M:%S} {quoi}\n{traceback.format_exc()}\n"
        f.write_text((avant + neuf)[-TAILLE_JOURNAL:], encoding="utf8")
    except OSError:
        pass


def derniere_erreur():
    try:
        t = _journal().read_text(encoding="utf8", errors="replace")
    except OSError:
        return ""
    return ("--- " + t.rsplit("--- ", 1)[1]).strip() if "--- " in t else ""


def _place():
    racine = sessions.RACINE if sessions.RACINE.exists() else sessions.RACINE.parent
    libre = shutil.disk_usage(racine).free / 1e9
    t = f"{libre:.1f} Go libres sur le disque".replace(".", ",")
    if libre < 0.15:
        return MAUVAIS, t + " : je ne peux plus enregistrer de partie. Fais de la place."
    return (MOYEN, t + " : c'est juste. Une partie de 10 minutes prend environ 40 Mo.") if libre < 1 else (BON, t + ".")


def _ecriture():
    f = sessions.RACINE / "essai.tmp"
    try:
        sessions.RACINE.mkdir(parents=True, exist_ok=True)
        f.write_text("ok", encoding="utf8")
        f.unlink()
    except OSError as x:
        return MAUVAIS, f"Je ne peux pas écrire dans mon dossier ({x.strerror}). Déplace-le, par exemple dans tes Documents."
    return BON, "J'arrive à écrire dans mon dossier."


def _fenetre(systeme, capteur, fenetre):
    if fenetre is None:
        return MOYEN, "Aucune fenêtre de jeu choisie : je n'ai pas pu vérifier l'image."
    systeme, capteur = systeme(), capteur()
    zone = systeme.zone(fenetre) if systeme.existe(fenetre) else None
    if zone is None:
        return MAUVAIS, "La fenêtre du jeu est fermée ou réduite. Ouvre-la et clique sur « Actualiser »."
    t = time.perf_counter()
    for _ in range(5):
        image = capteur.capturer(zone)
        petite = np.asarray(capteur.reduire(image))
    ms = (time.perf_counter() - t) * 200
    if int(petite.max()) - int(petite.min()) <= 3:
        return MAUVAIS, "Je ne vois qu'un écran noir ou uni. Mets le jeu en mode fenêtré, ou fenêtré sans bordure."
    t = f"Je vois le jeu : {image.width} x {image.height}, {ms:.0f} ms par image."
    return (MOYEN, t + " C'est lent : réduis la fenêtre du jeu.") if ms > 45 else (BON, t)


def _vitesse():
    """Le réseau doit répondre en bien moins d'une image, soit 67 ms."""
    import torch

    from .cerveau import PILE, Reseau
    torch.set_num_threads(max(1, min(2, torch.get_num_threads())))
    r = Reseau(12).eval()
    x = torch.zeros(1, PILE, 84, 84)
    with torch.no_grad():
        r(x)
        t = time.perf_counter()
        for _ in range(10):
            r(x)
    ms = (time.perf_counter() - t) * 100
    t = f"Mon cerveau réfléchit en {max(1, ms):.0f} ms par image."
    return (MOYEN, t + " C'est lent : ferme d'autres applis quand je joue.") if ms > 35 else (BON, t)


def _manette():
    from . import manette
    return (BON, "Manette détectée.") if manette.Manette().tenues() is not None else (BON, "Pas de manette branchée, ce n'est pas grave.")


def _lecture():
    """Le lecteur de texte sait-il encore lire ?"""
    from PIL import Image, ImageDraw, ImageFont

    from . import chiffres
    im = Image.new("RGB", (90, 44), (20, 25, 50))
    ImageDraw.Draw(im).text((14, 6), "128", fill="white", font=ImageFont.load_default(28))
    v = chiffres.lire_nombre(im)
    return (BON, "Je sais lire les nombres à l'écran.") if v == 128 else (MAUVAIS, f"Je lis mal les nombres : {v} au lieu de 128.")


def _ia(jeu):
    from . import but, ia
    pourquoi, n = but.eteinte(jeu), sum(ia.utilisees().values())
    if pourquoi:
        return MOYEN, f"L'IA est éteinte : {pourquoi}"
    b = but.charger(jeu)
    return BON, f"L'IA est prête : étape {min(b.faites + 1, max(1, len(b.etapes)))} sur {max(1, len(b.etapes))}, {n} questions posées aujourd'hui."


def verifier(systeme=None, capteur=None, fenetre=None, jeu=""):
    """[(état, phrase)]. systeme et capteur : de quoi les créer, dans le fil qui s'en sert. Une vérification qui plante est un problème à montrer, pas une raison de s'arrêter."""
    tests = [("le disque", _place), ("mon dossier", _ecriture), ("la lecture", _lecture), ("ma vitesse", _vitesse), ("la manette", _manette)]
    if systeme:
        tests.insert(0, ("l'image du jeu", lambda: _fenetre(systeme, capteur, fenetre)))
    r = []
    for nom, f in tests:
        try:
            r.append(f())
        except Exception as x:
            noter_erreur(f"vérification : {nom}")
            r.append((MAUVAIS, f"Je n'ai pas pu vérifier {nom} : {x}"))
    if jeu:
        try:
            r.append(_ia(jeu))
        except Exception as x:
            noter_erreur("vérification : l'IA")
            r.append((MAUVAIS, f"Je n'ai pas pu vérifier l'IA : {x}"))
        s = sessions.lister(jeu)
        montre = sum(x["images_humaines"] / x["ips"] for x in s) / 60
        if montre < 5:
            r.append((MOYEN, f"Tu m'as montré {montre:.0f} min de ce jeu. À partir de 10 min, je joue bien mieux."))
        else:
            r.append((BON, f"Tu m'as montré {montre:.0f} min de ce jeu."))
    return r


def _anonyme(t):
    """Le nom du dossier personnel n'a rien à faire dans un rapport qu'on envoie."""
    return t.replace(str(Path.home()), "~").replace(str(Path.home()).replace("\\", "/"), "~")


def rapport(resultats):
    from . import maj
    signes = {BON: "OK ", MOYEN: "?? ", MAUVAIS: "NON"}
    l = [f"RBT-TAS version {maj.version() or 'inconnue'}", f"{platform.system()} {platform.release()}, Python {sys.version.split()[0]}"]
    for p in ("torch", "PySide6", "opencv-python-headless", "onnxruntime"):
        try:
            l.append(f"{p} {metadata.version(p)}")
        except metadata.PackageNotFoundError:
            l.append(f"{p} : absent")
    l += [f"{signes[e]} {t}" for e, t in resultats]
    d = derniere_erreur()
    return _anonyme("\n".join(l + (["", "Dernière erreur :", d] if d else [])))
