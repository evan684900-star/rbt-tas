"""Sauvegarder un jeu dans un .zip, le remettre, faire de la place, reprendre les réglages d'un autre jeu."""
import json
import shutil
import zipfile
from pathlib import Path, PurePosixPath

from . import sessions

MARQUE = "rbt-tas.json"         # reconnaît nos fichiers
IGNORES = {"en_cours"}
REGLAGES = {"infos.json": "Infos à l'écran", "vie.json": "Infos à l'écran", "vie_pleine.json": "Infos à l'écran",
            "consignes.txt": "Consignes", "manette.json": "Manette", "garde": "Garde", "robot.json": "Caractère"}


def poids(dossier):
    return sum(f.stat().st_size for f in Path(dossier).rglob("*") if f.is_file()) if Path(dossier).exists() else 0


def place():
    """[(jeu, octets, octets qu'on peut libérer)], du plus gros au plus petit."""
    r = [(j, poids(sessions.dossier_jeu(j)), sum(p for _, p in _allegeables(j))) for j in sessions.lister_jeux()]
    return sorted(r, key=lambda x: -x[1])


def _allegeables(jeu, garder=3):
    """Parties du robot sans correction du joueur, sauf les plus récentes : elles n'apprennent rien à personne."""
    robot = [s for s in sessions.lister(jeu) if s["auteur"] == "robot"]
    r = []
    for s in robot[:-garder] if garder else robot:
        f = Path(s["dossier"]) / "donnees.npz"
        if not s["images_corrigees"] and f.exists():
            r.append((s, f.stat().st_size))
    return r


def alleger(jeu, garder=3):
    """Enlève les images des vieilles parties du robot. Leurs analyses restent. Renvoie les octets libérés."""
    total = 0
    for s, p in _allegeables(jeu, garder):
        (Path(s["dossier"]) / "donnees.npz").unlink()
        total += p
    return total


def exporter(jeu, chemin, parties=True):
    """parties=False : seulement le cerveau et les réglages, pour un fichier léger."""
    base, chemin = sessions.dossier_jeu(jeu), Path(chemin)
    tmp = chemin.with_name(chemin.name + ".tmp")
    try:
        with zipfile.ZipFile(tmp, "w", zipfile.ZIP_STORED) as z:       # tout est déjà compressé
            z.writestr(MARQUE, json.dumps({"jeu": base.name, "format": 1}, ensure_ascii=False))
            (base / "sessions").mkdir(parents=True, exist_ok=True)
            for f in sorted(base.rglob("*")):
                p = f.relative_to(base)
                if not f.is_file() or p.parts[0] in IGNORES or f.suffix == ".tmp" or any(x.endswith(".tmp") for x in p.parts):
                    continue
                if not parties and p.parts[0] in ("sessions", "carte.npz", "entrainement.pt"):
                    continue
                z.write(f, PurePosixPath("jeu", *p.parts).as_posix())
        tmp.replace(chemin)
    finally:
        tmp.unlink(missing_ok=True)
    return chemin.stat().st_size


def _nom_libre(jeu):
    nom, k = sessions.nettoyer_nom(jeu), 2
    base = nom
    while (sessions.RACINE / nom).exists():
        nom, k = f"{base[:54]} ({k})", k + 1
    return nom


def importer(chemin):
    """Remet un jeu sauvegardé, sous un nom libre : rien n'est jamais écrasé. Renvoie ce nom."""
    try:
        with zipfile.ZipFile(chemin) as z:
            jeu = json.loads(z.read(MARQUE))["jeu"]
            fichiers = []
            for i in z.infolist():
                p = PurePosixPath(i.filename)
                if i.is_dir() or i.filename == MARQUE:
                    continue
                if p.is_absolute() or ".." in p.parts or "\\" in i.filename or ":" in i.filename or p.parts[0] != "jeu" or len(p.parts) < 2:
                    raise ValueError("chemin interdit")
                fichiers.append((i, p))
            libre = shutil.disk_usage(sessions.RACINE if sessions.RACINE.exists() else sessions.RACINE.parent).free
            if sum(i.file_size for i, _ in fichiers) > libre - 200_000_000:
                raise OSError("Il n'y a pas assez de place sur le disque.")
            nom = _nom_libre(str(jeu))
            cible = sessions.RACINE / nom
            tmp = sessions.RACINE / f"{nom}.import"
            shutil.rmtree(tmp, ignore_errors=True)
            try:
                (tmp / "sessions").mkdir(parents=True)
                for i, p in fichiers:
                    f = tmp.joinpath(*p.parts[1:])
                    f.parent.mkdir(parents=True, exist_ok=True)
                    with z.open(i) as a, open(f, "wb") as b:
                        shutil.copyfileobj(a, b)
                tmp.rename(cible)
            finally:
                shutil.rmtree(tmp, ignore_errors=True)
            return nom
    except (zipfile.BadZipFile, KeyError, ValueError, TypeError) as x:
        raise ValueError("Ce fichier n'est pas une sauvegarde de RBT-TAS, ou il est abîmé.") from x


def reglages_copiables(jeu):
    base = sessions.dossier_jeu(jeu)
    return list(dict.fromkeys(t for n, t in REGLAGES.items() if (base / n).exists()))


def copier_reglages(source, cible):
    """Reprend les zones, consignes, manette, garde et caractère d'un autre jeu. Ses parties et son cerveau restent chez lui."""
    a, b, faits = sessions.dossier_jeu(source), sessions.dossier_jeu(cible), []
    if a == b:
        return faits
    b.mkdir(parents=True, exist_ok=True)
    for nom, titre in REGLAGES.items():
        if (a / nom).is_dir():
            shutil.rmtree(b / nom, ignore_errors=True)
            shutil.copytree(a / nom, b / nom)
        elif (a / nom).is_file():
            shutil.copy2(a / nom, b / nom)
        else:
            continue
        faits.append(titre)
    return list(dict.fromkeys(faits))
