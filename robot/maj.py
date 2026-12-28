"""Mises à jour automatiques depuis les versions publiées sur GitHub.

Lancé par lancer.bat avant l'appli. Code de sortie 10 : une nouvelle version vient d'être
installée. N'utilise que la bibliothèque standard. Les dossiers parties/ et .venv/ ne sont
jamais touchés, et une panne laisse l'ancienne version en place.
"""
import hashlib
import io
import json
import shutil
import sys
import urllib.request
import zipfile
from pathlib import Path, PurePosixPath

BASE = Path(__file__).resolve().parent.parent
ADRESSE = "https://api.github.com/repos/evan684900-star/rbt-tas/releases/latest"
FICHIER = "rbt-tas.zip"
INTOUCHABLES = {"parties", ".venv", ".git", ".maj"}
TAILLE_MAXI = 50_000_000


def version(base=None):
    try:
        return int(((base or BASE) / "version.txt").read_text(encoding="utf8").strip())
    except (OSError, ValueError):
        return 0


def _telecharger(url, delai):
    r = urllib.request.Request(url, headers={"User-Agent": "rbt-tas"})
    with urllib.request.urlopen(r, timeout=delai) as f:
        d = f.read(TAILLE_MAXI + 1)
    if len(d) > TAILLE_MAXI:
        raise ValueError("fichier trop gros")
    return d


def derniere():
    """(numéro, adresse du zip, empreinte sha256) de la dernière version publiée."""
    d = json.loads(_telecharger(ADRESSE, 5))
    a = next(a for a in d["assets"] if a["name"] == FICHIER)
    genre, _, empreinte = (a.get("digest") or "").partition(":")
    if genre != "sha256" or not empreinte:
        raise ValueError("empreinte absente")
    return int(d["tag_name"].lstrip("v")), a["browser_download_url"], empreinte


def installer(archive, base):
    """Remplace les fichiers de l'appli. En cas de souci, remet les anciens."""
    with zipfile.ZipFile(io.BytesIO(archive)) as z:
        fichiers = {}
        for i in z.infolist():
            p = PurePosixPath(i.filename)
            if i.is_dir():
                continue
            if p.is_absolute() or ".." in p.parts or "\\" in i.filename or ":" in i.filename:
                raise ValueError(f"chemin interdit : {i.filename}")
            if p.parts[0] not in INTOUCHABLES:
                fichiers[p] = z.read(i)
    if not {PurePosixPath("main.py"), PurePosixPath("version.txt")} <= fichiers.keys():
        raise ValueError("archive incomplète")
    sauvegarde = base / ".maj"
    shutil.rmtree(sauvegarde, ignore_errors=True)
    faits = []
    # version.txt en dernier : tant qu'il n'est pas écrit, la mise à jour sera retentée.
    try:
        for p in sorted(fichiers, key=lambda p: p.name == "version.txt"):
            cible, vieux = base / p, sauvegarde / p
            existait = cible.exists()
            if existait:
                vieux.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(cible, vieux)
            faits.append((cible, vieux, existait))
            cible.parent.mkdir(parents=True, exist_ok=True)
            cible.write_bytes(fichiers[p])
    except OSError:
        for cible, vieux, existait in reversed(faits):
            try:  # un fichier impossible à remettre ne doit pas empêcher les autres
                if existait:
                    shutil.copy2(vieux, cible)
                else:
                    cible.unlink(missing_ok=True)
            except OSError:
                pass
        raise


def mettre_a_jour(base=None):
    """Installe la dernière version s'il y en a une plus récente. Renvoie True si c'est fait."""
    base = base or BASE
    if (base / ".git").exists():  # dossier de développement
        return False
    numero, url, empreinte = derniere()
    if numero <= version(base):
        return False
    print(f"Nouvelle version {numero} : je me mets a jour...", flush=True)
    archive = _telecharger(url, 60)
    if hashlib.sha256(archive).hexdigest() != empreinte:
        raise ValueError("fichier abîmé")
    installer(archive, base)
    return True


if __name__ == "__main__":
    try:
        fait = mettre_a_jour()
    except Exception as x:  # sans connexion ou en cas de pépin, on lance la version actuelle
        print(f"Pas de mise a jour cette fois ({type(x).__name__}).")
        fait = False
    sys.exit(10 if fait else 0)
