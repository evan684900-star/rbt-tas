import hashlib
import io
import json
import zipfile

import pytest

from robot import maj


def archive(**fichiers):
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w") as z:
        for nom, contenu in fichiers.items():
            z.writestr(nom.replace("__", "/").replace("_py", ".py").replace("_txt", ".txt"), contenu)
    return b.getvalue()


@pytest.fixture
def appli(tmp_path, monkeypatch):
    (tmp_path / "main.py").write_text("vieux")
    (tmp_path / "parties").mkdir()
    (tmp_path / "parties" / "a.txt").write_text("precieux")
    neuf = archive(main_py="neuf", version_txt="7", robot__x_py="x", parties__a_txt="ecrase")
    reponses = {"zip": neuf}
    infos = {"tag_name": "v7", "assets": [{"name": maj.FICHIER, "browser_download_url": "zip",
                                           "digest": "sha256:" + hashlib.sha256(neuf).hexdigest()}]}
    monkeypatch.setattr(maj, "_telecharger", lambda url, _: json.dumps(infos).encode() if url == maj.ADRESSE else reponses[url])
    return tmp_path, reponses


def test_mise_a_jour(appli):
    base, _ = appli
    assert maj.mettre_a_jour(base)
    assert (base / "main.py").read_text() == "neuf" and (base / "robot" / "x.py").exists()
    assert (base / "parties" / "a.txt").read_text() == "precieux"
    assert maj.version(base) == 7
    assert not maj.mettre_a_jour(base)  # déjà à jour


def test_fichier_abime_ou_piege(appli):
    base, reponses = appli
    reponses["zip"] += b"x"
    with pytest.raises(ValueError):
        maj.mettre_a_jour(base)
    piege = io.BytesIO()
    with zipfile.ZipFile(piege, "w") as z:
        z.writestr("main.py", "")
        z.writestr("version.txt", "9")
        z.writestr("../dehors.py", "")
    with pytest.raises(ValueError):
        maj.installer(piege.getvalue(), base)
    assert (base / "main.py").read_text() == "vieux" and not (base.parent / "dehors.py").exists()


def test_panne_en_cours_de_route(appli, monkeypatch):
    base, _ = appli
    (base / "robot").write_text("un fichier la ou il faut un dossier")
    with pytest.raises(OSError):
        maj.mettre_a_jour(base)
    assert (base / "main.py").read_text() == "vieux" and maj.version(base) == 0
