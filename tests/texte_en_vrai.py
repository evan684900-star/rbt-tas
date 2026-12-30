"""Essai réel de la lecture : le robot lit les messages d'une vraie fenêtre et suit des consignes écrites.

    python tests/texte_en_vrai.py [secondes de jeu] [dossier]
"""
import re
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE))

from robot import consignes, experts, sessions  # noqa: E402
from robot.moteur import Moteur  # noqa: E402
from robot.systeme import creer_systeme  # noqa: E402

JEU = int(sys.argv[1]) if len(sys.argv) > 1 else 60
sessions.RACINE = Path(sys.argv[2] if len(sys.argv) > 2 else tempfile.mkdtemp())
sessions.RACINE.mkdir(parents=True, exist_ok=True)
experts.charger = lambda jeu: lambda image: set()       # tout seul, il ne ferait rien : seules les consignes agissent
consignes.sauver("Messages", """fais ce que le jeu te dit
quand tu vois "Continuer", clique dessus
si y a marqué game over, appuie sur entrée
quand tu vois "Zone dangereuse", va à gauche""")
assert all(isinstance(r, consignes.Regle) for _, r in consignes.lire(consignes.charger("Messages")))

sortie = []
proc = subprocess.Popen([sys.executable, "-u", str(BASE / "jeu_test" / "messages.py")], stdout=subprocess.PIPE, text=True, encoding="utf8", errors="replace")
threading.Thread(target=lambda: sortie.extend(iter(proc.stdout.readline, "")), daemon=True).start()
s, m, fin = creer_systeme(), Moteur(), time.time() + 30
while not (fen := next((i for i, t in s.lister_fenetres() if t == "Messages"), None)):
    assert time.time() < fin, "fenêtre introuvable"
    time.sleep(0.1)
m.jouer_expert(fen, "Messages")
time.sleep(JEU)
images = m.etat.duree * 15 / JEU
m.arreter(attendre=True)
proc.kill()
print("".join(l for l in sortie if not l.startswith("bons")), end="")
print(sortie[-1].strip() if sortie else "aucun message", f"| {images:.1f} images par seconde |", m.etat.message)
bons, faux, rates = map(int, re.findall(r"=(\d+)(?: |$)", sortie[-1])[:3])
assert bons >= 5 and faux + rates <= 0.2 * (bons + faux + rates), "il lit trop mal"
