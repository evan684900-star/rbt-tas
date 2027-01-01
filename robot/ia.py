"""Parler à une IA en ligne (Gemini) : une question et des images du jeu, une réponse rangée dans des cases.

La clé reste sur ce PC, à côté des réglages : elle n'est ni dans les sauvegardes de jeu, ni dans les rapports, ni dans les messages d'erreur.
Sous Windows, elle est chiffrée avec le compte de l'utilisateur : copier le dossier sur un autre PC ne la donne pas.
"""
import base64
import io
import json
import queue
import re
import sys
import threading
import time
import urllib.error
import urllib.request
from collections import deque
from datetime import datetime, timedelta, timezone

from PIL import Image

from . import sessions

URL = "https://generativelanguage.googleapis.com/v1beta/openai/chat/completions"
RAPIDE, MALIN = "gemini-3.5-flash-lite", "gemini-3.6-flash"
SECOURS = ("gemini-3.1-flash-lite", "gemini-3-flash-preview")      # quand le rapide est débordé : mesuré, une fois sur deux certains jours
PAR_MINUTE = {RAPIDE: 12, SECOURS[0]: 12}       # un peu moins que la limite gratuite (15). Les autres : 4, pour une limite de 5
COTE = 768              # plus grand côté des images envoyées
DELAI = 12              # secondes avant d'abandonner une question : au-delà, l'image est trop vieille

RELAIS = 2.5            # secondes sans réponse avant d'en demander une à un deuxième modèle en parallèle
REPOS = 40              # secondes pendant lesquelles un modèle débordé passe en dernier
_verrou = threading.Lock()
_recents = {}           # modèle -> moments des dernières questions
_fatigues = {}          # modèle -> moment où on peut le remettre en premier, après une panne
_finis = {}             # modèle -> jour où son quota s'est épuisé, ou « retiré »


class Panne(Exception):
    """genre : cle, jour (quota du jour fini), minute (trop vite), reseau ou autre. attendre : secondes avant de réessayer."""

    def __init__(self, genre, dit, attendre=0.0):
        super().__init__(dit)
        self.genre, self.attendre = genre, attendre


# ---------------------------------------------------------------- la clé

def _fichier():
    return sessions.RACINE / "cle_ia.bin"


def _dpapi(octets, proteger):
    """Chiffre ou déchiffre avec le compte Windows. Ailleurs, rend les octets tels quels."""
    if sys.platform != "win32":
        return octets
    import ctypes
    from ctypes import wintypes

    class Bloc(ctypes.Structure):
        _fields_ = [("n", wintypes.DWORD), ("p", ctypes.POINTER(ctypes.c_char))]

    entree, sortie = Bloc(len(octets), ctypes.create_string_buffer(octets, len(octets))), Bloc()
    f = ctypes.windll.crypt32.CryptProtectData if proteger else ctypes.windll.crypt32.CryptUnprotectData
    if not f(ctypes.byref(entree), None, None, None, None, 1, ctypes.byref(sortie)):
        raise OSError("Windows refuse de protéger la clé.")
    try:
        return ctypes.string_at(sortie.p, sortie.n)
    finally:
        ctypes.windll.kernel32.LocalFree(ctypes.cast(sortie.p, ctypes.c_void_p))


def cle():
    try:
        return _dpapi(_fichier().read_bytes(), False).decode("ascii")
    except (OSError, ValueError):
        return ""


def changer_cle(texte):
    """Garde la clé, ou l'efface si le texte est vide."""
    texte = "".join(texte.split())
    if not texte:
        _fichier().unlink(missing_ok=True)
        return
    if not re.fullmatch(r"[\x21-\x7e]{20,300}", texte):
        raise ValueError("Ça ne ressemble pas à une clé : copie-la en entier depuis Google AI Studio.")
    _fichier().parent.mkdir(parents=True, exist_ok=True)
    tmp = _fichier().with_suffix(".tmp")
    tmp.write_bytes(_dpapi(texte.encode("ascii"), True))
    tmp.replace(_fichier())


# ---------------------------------------------------------------- le compteur

def _jour():
    """Les limites de Google repartent à minuit, heure de Californie."""
    return (datetime.now(timezone.utc) - timedelta(hours=8)).strftime("%Y-%m-%d")


def utilisees():
    """{modèle: questions posées aujourd'hui depuis cette appli}."""
    try:
        d = json.loads((sessions.RACINE / "ia.json").read_text(encoding="utf8"))
        return dict(d["n"]) if d["jour"] == _jour() else {}
    except (OSError, ValueError, KeyError, TypeError):
        return {}


def _compter(modele):
    n = utilisees()
    n[modele] = n.get(modele, 0) + 1
    try:
        sessions.RACINE.mkdir(parents=True, exist_ok=True)
        (sessions.RACINE / "ia.json").write_text(json.dumps({"jour": _jour(), "n": n}), encoding="utf8")
    except OSError:
        pass


# ---------------------------------------------------------------- les questions

def _jpeg(image):
    im = image.convert("RGB")
    im.thumbnail((COTE, COTE), Image.Resampling.BILINEAR)
    b = io.BytesIO()
    im.save(b, "JPEG", quality=80)
    return base64.b64encode(b.getvalue()).decode("ascii")


def _traduire(code, corps):
    """La panne que raconte une réponse d'erreur. Ne recopie jamais le message : il pourrait citer la clé."""
    bas = corps.lower()
    if code in (401, 403) or "api key" in bas or "api_key" in bas:
        return Panne("cle", "Google refuse la clé. Vérifie-la dans Réglages.")
    if code == 429:
        if re.search(r"per[ _]?day", bas) or "daily" in bas or "quota_exceeded" in bas:
            return Panne("jour", "Le quota gratuit du jour est fini pour ce modèle.")
        m = re.search(r"retry(?: in|delay)\D{0,6}(\d+(?:\.\d+)?)", bas)
        return Panne("minute", "Trop de questions à la minute.", min(90.0, float(m[1]) + 1) if m else 30.0)
    if code >= 500:
        return Panne("reseau", "L'IA est débordée.", 6.0)
    return Panne("retire" if code == 404 else "autre", f"L'IA a répondu par une erreur {code}.", 30.0)


def _ralentir(modele):
    """Refuse une question qui dépasserait la limite par minute, plutôt que de la gaspiller."""
    with _verrou:
        r, t = _recents.setdefault(modele, deque()), time.monotonic()
        while r and t - r[0] > 60:
            r.popleft()
        if len(r) >= PAR_MINUTE.get(modele, 4):
            raise Panne("minute", "Trop de questions à la minute.", 61 - (t - r[0]))
        r.append(t)


def demander(texte, images=(), schema=None, modele=RAPIDE, cle_=None, effort="minimal", delai=DELAI):
    """Pose la question. Renvoie la réponse, lue comme un dictionnaire s'il y a un schéma. Lève Panne."""
    secrete = cle_ or cle()
    if not secrete:
        raise Panne("cle", "Il me manque ta clé : mets-la dans Réglages.")
    _ralentir(modele)
    contenu = [{"type": "text", "text": texte}]
    contenu += [{"type": "image_url", "image_url": {"url": "data:image/jpeg;base64," + _jpeg(i)}} for i in images]
    d = {"model": modele, "reasoning_effort": effort, "max_tokens": 1500 if effort == "minimal" else 4000,
         "messages": [{"role": "user", "content": contenu}]}
    if schema:
        d["response_format"] = {"type": "json_schema", "json_schema": {"name": "reponse", "schema": schema}}
    requete = urllib.request.Request(URL, json.dumps(d).encode(), {"Content-Type": "application/json", "Authorization": "Bearer " + secrete})
    _compter(modele)
    try:
        with urllib.request.urlopen(requete, timeout=delai) as r:
            x = json.load(r)
    except urllib.error.HTTPError as e:
        try:
            corps = e.read(20_000).decode("utf8", "replace")
        except OSError:
            corps = ""
        raise _traduire(e.code, corps) from None
    except (OSError, ValueError):       # pas d'internet, délai dépassé, réponse coupée
        raise Panne("reseau", "Je n'arrive pas à joindre l'IA.", 15.0) from None
    try:
        dit = x["choices"][0]["message"]["content"] or ""
        if not schema:
            return dit.strip()
        r = json.loads(re.sub(r"^```\w*|```$", "", dit.strip()))
    except (KeyError, IndexError, TypeError, ValueError):
        raise Panne("autre", "L'IA a répondu de travers.", 5.0) from None
    if not isinstance(r, dict):
        raise Panne("autre", "L'IA a répondu de travers.", 5.0)
    return r


def insister(texte, images=(), schema=None, modeles=(RAPIDE, *SECOURS), relais=None, **k):
    """Comme demander, mais passe au modèle suivant quand l'un est débordé, épuisé ou retiré. Lève la panne la moins grave.
    relais : au bout de tant de secondes sans réponse, un deuxième modèle part en parallèle et la première bonne réponse gagne."""
    pannes, arrivees, en_course = [], queue.SimpleQueue(), 0
    # Un modèle débordé à l'instant le sera sûrement encore : il passe en dernier, le temps de souffler.
    attente = sorted(modeles, key=lambda m: _fatigues.get(m, 0) > time.monotonic())

    def courir(m):
        try:
            arrivees.put((m, demander(texte, images, schema, m, **k), None))
        except Exception as x:
            arrivees.put((m, None, x))

    while attente or en_course:
        if attente:
            m = attente.pop(0)
            if _finis.get(m) in (_jour(), "retiré"):
                pannes.append(Panne("jour", "Le quota gratuit du jour est fini."))
                continue
            threading.Thread(target=courir, args=(m,), daemon=True).start()
            en_course += 1
        try:        # deux à la fois, pas plus : chaque question compte dans le quota
            m, r, x = arrivees.get(timeout=relais if relais and attente and en_course < 2 else None)
        except queue.Empty:
            continue
        en_course -= 1
        if x is None:
            _fatigues.pop(m, None)
            return r
        if not isinstance(x, Panne) or x.genre == "cle":
            raise x
        if x.genre in ("jour", "retire"):
            _finis[m] = _jour() if x.genre == "jour" else "retiré"
            x = Panne("jour", "Le quota gratuit du jour est fini.")
        elif x.genre in ("reseau", "minute"):
            _fatigues[m] = time.monotonic() + max(REPOS, x.attendre if x.genre == "minute" else 0)
        pannes.append(x)
    raise min(pannes, key=lambda x: (x.genre == "jour", x.attendre))
