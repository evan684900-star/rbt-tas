"""Rien ne se perd : la partie en cours est mise à l'abri chaque minute, et retrouvée après un plantage.

parties/<jeu>/en_cours/<date>/ contient meta.json et un morceau par minute. Le dossier disparaît
une fois la partie enregistrée pour de bon.
"""
import json
import os
import queue
import shutil
import threading
from datetime import datetime

import numpy as np

from . import infos, sessions

TABLEAUX = ("images", "touches", "temps", "segments", "humain", "rates", "souris", "lectures")


class Secours:
    """Écrit les morceaux dans un autre fil : le jeu n'attend jamais le disque."""

    def __init__(self, jeu, auteur, noms, zones, ips, expert=False, garde=False):
        self.dossier = sessions.dossier_jeu(jeu) / "en_cours" / f"{datetime.now():%Y-%m-%d_%H-%M-%S-%f}"
        self.meta = {"auteur": auteur, "noms": list(noms), "zones": [infos.asdict(z) for z in zones], "ips": ips, "expert": expert,
                     "garde": garde, "pid": os.getpid(), "date": datetime.now().isoformat(timespec="seconds")}
        self.fait, self.numero, self.erreur = 0, 0, None
        self.file = queue.Queue()
        self.fil = threading.Thread(target=self._ecrire, daemon=True)
        self.fil.start()

    def _ecrire(self):
        while (x := self.file.get()) is not None:
            if self.erreur:
                continue
            try:
                self.dossier.mkdir(parents=True, exist_ok=True)
                m = self.dossier / "meta.json"
                if not m.exists():
                    m.write_text(json.dumps(self.meta, ensure_ascii=False), encoding="utf8")
                numero, d = x
                tmp = self.dossier / f"{numero:04d}.tmp"
                with open(tmp, "wb") as f:
                    np.savez_compressed(f, **d)
                tmp.replace(self.dossier / f"{numero:04d}.npz")
            except OSError as e:
                self.erreur = e

    def abriter(self, **listes):
        """listes : tout ce qui a été noté depuis le début. Seule la suite est écrite."""
        n = len(listes["images"])
        if n == self.fait:
            return
        d = {k: np.asarray(v[self.fait: n]) for k, v in listes.items()}
        d["debut"] = np.array(self.fait)
        self.file.put((self.numero, d))
        self.fait, self.numero = n, self.numero + 1

    def finir(self, garder=False):
        """garder : la partie n'a pas pu être enregistrée, on laisse les morceaux pour la prochaine fois."""
        self.file.put(None)
        self.fil.join()
        if not garder:
            shutil.rmtree(self.dossier, ignore_errors=True)
            try:
                self.dossier.parent.rmdir()
            except OSError:
                pass


def _vivant(pid):
    if pid == os.getpid():
        return True
    try:
        if os.name == "nt":
            import ctypes
            k = ctypes.WinDLL("kernel32")
            k.OpenProcess.restype = ctypes.c_void_p
            h = k.OpenProcess(0x1000, False, pid)
            if not h:
                return False
            code = ctypes.c_ulong()
            k.GetExitCodeProcess(ctypes.c_void_p(h), ctypes.byref(code))
            k.CloseHandle(ctypes.c_void_p(h))
            return code.value == 259
        os.kill(pid, 0)
        return True
    except (OSError, OverflowError, TypeError):
        return False


def _relire(dossier):
    """Recolle les morceaux lisibles. S'arrête au premier trou : la suite ne correspondrait plus."""
    meta, parts, n = json.loads((dossier / "meta.json").read_text(encoding="utf8")), [], 0
    for f in sorted(dossier.glob("*.npz")):
        try:
            with np.load(f) as z:
                d = {k: z[k] for k in z.files}
        except (OSError, ValueError, KeyError, EOFError, __import__("zipfile").BadZipFile):
            break
        if int(d["debut"]) != n:
            break
        n += len(d["images"])
        parts.append(d)
    return meta, {k: np.concatenate([p[k] for p in parts]) for k in TABLEAUX} if parts else None


def recuperer(vivant=_vivant):
    """À l'ouverture de l'appli : enregistre les parties coupées par un plantage. Renvoie [(jeu, secondes)]."""
    trouvees = []
    if not sessions.RACINE.exists():
        return trouvees
    for dossier in sorted(sessions.RACINE.glob("*/en_cours/*")):
        jeu = dossier.parent.parent.name
        try:
            meta, d = _relire(dossier)
        except (OSError, ValueError, KeyError):
            meta, d = None, None
        if meta and vivant(meta.get("pid", 0)):     # une autre fenêtre de l'appli s'en occupe
            continue
        try:
            if d is not None and len(d["images"]) >= 2 * meta["ips"]:
                zones = [infos.Zone(**{**z, "zone": tuple(z["zone"])}) for z in meta["zones"]]
                k = next((k for k, z in enumerate(zones) if z.role == "vie"), None)
                sessions.enregistrer(
                    jeu, meta["auteur"], d["images"], d["touches"], d["temps"], d["segments"], meta["noms"], np.array([], np.float32),
                    None, meta["ips"], d["humain"], meta["expert"], d["rates"], None if k is None else d["lectures"][:, k], (),
                    k is not None and zones[k].type == "nombre", list(zip(zones, d["lectures"].T)), d["souris"], meta["garde"],
                    quand=datetime.fromisoformat(meta["date"]))
                trouvees.append((jeu, len(d["images"]) / meta["ips"]))
        except OSError:     # disque plein : on réessaiera
            continue
        except Exception:   # morceaux incohérents : on ne bloque pas l'appli
            import traceback
            traceback.print_exc()
        shutil.rmtree(dossier, ignore_errors=True)
        try:
            dossier.parent.rmdir()
        except OSError:
            pass
    return trouvees
