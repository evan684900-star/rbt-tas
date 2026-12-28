"""Les recettes de Territory Control 2, lues dans les fichiers du jeu installé."""
import math
from dataclasses import dataclass, field
from pathlib import Path

import hjson

from .objets import _simple, _traductions


@dataclass
class Option:
    nom: str
    besoins: dict                             # {clé de l'objet: quantité pour une fabrication}
    autres: list = field(default_factory=list)  # pièces que le robot ne sait pas reconnaître


@dataclass
class Etape:
    nom: str
    options: list


@dataclass
class Recette:
    cle: str
    nom: str
    anglais: str
    etapes: list
    tags: set = field(default_factory=set)

    def besoins(self, choix=(), fois=1):
        """({clé: quantité arrondie au-dessus}, [autres pièces]) pour les options choisies, étape par étape."""
        total, autres = {}, []
        for k, e in enumerate(self.etapes):
            o = e.options[choix[k] if k < len(choix) else 0]
            for cle, n in o.besoins.items():
                total[cle] = total.get(cle, 0) + n * fois
            autres += o.autres
        return {cle: math.ceil(n - 1e-6) for cle, n in total.items()}, autres


def _liste(d, cle):
    v = d.get(cle)
    return [x for x in v if isinstance(x, dict)] if isinstance(v, list) else []


def _mots(v):
    return {m.strip() for m in str(v or "").split(",")} - {"", "none"}


def _option(nom, exigences):
    besoins, autres = {}, []
    for q in exigences:
        n = q.get("amount")
        if q.get("type") == "resource" and q.get("material") and isinstance(n, (int, float)) and n > 0:
            besoins[q["material"]] = besoins.get(q["material"], 0) + n
        elif q.get("type") == "prefab":
            autres.append(str(q.get("prefab") or "pièce"))
    return Option(nom, besoins, autres)


def _lire(d, cle, francais):
    etapes = []
    fixe = _option("", _liste(d, "requirements"))
    if fixe.besoins or fixe.autres:
        etapes.append(Etape("", [fixe]))
    for s in _liste(d, "stages"):
        base = _liste(s, "requirements")
        options = [_option(str(o.get("name", "")), base + _liste(o, "requirements")) for o in _liste(s, "options")]
        options = options or [_option("", base)]
        if any(o.besoins or o.autres for o in options):
            etapes.append(Etape(str(s.get("name", "")), options))
    nom = str(d.get("name") or cle).strip()
    return Recette(cle, francais.get(nom.lower()) or nom, nom, etapes, _mots(d.get("tags")))


class Livre:
    def __init__(self, dossier):
        dossier = Path(dossier)
        self.francais = _traductions(dossier)
        contenu = dossier / "mods"
        self.recettes, self.ateliers = [], {}
        for f in sorted(contenu.rglob("recipe.*.hjson")):
            d = self._ouvrir(f)
            if d and d.get("type") == "workshop":
                r = _lire(d, f.stem[len("recipe."):], self.francais)
                if r.etapes:
                    self.recettes.append(r)
        self.recettes.sort(key=lambda r: _simple(r.nom))
        for f in sorted(contenu.rglob("Buildings/*/prefab.*.hjson")):
            d = self._ouvrir(f)
            filtre = d and isinstance(d.get("shop"), dict) and d["shop"].get("tags_filter")
            if isinstance(filtre, dict):
                self.ateliers[str(d.get("$name") or f.stem)] = _mots(filtre.get("include")), _mots(filtre.get("exclude"))

    @staticmethod
    def _ouvrir(f):
        try:
            d = hjson.loads(f.read_text(encoding="utf-8-sig", errors="replace"))
        except (OSError, ValueError):  # un fichier abîmé ne doit pas priver de tous les autres
            return None
        return d if isinstance(d, dict) else None

    def nommees(self, texte):
        t = _simple(texte)
        return [r for r in self.recettes if t in _simple(r.nom) or t in _simple(r.anglais)]

    def convient(self, recette, batiment):
        """Le bâtiment semble-t-il fait pour cette recette ? Sert seulement à proposer le plus probable d'abord."""
        inclus, exclus = self.ateliers.get(batiment, (set(), set()))
        return bool(recette.tags & inclus) and not recette.tags & exclus

    def traduire(self, nom):
        return self.francais.get(nom.strip().lower()) or nom
