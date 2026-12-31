"""De petits sons, pour savoir ce que fait le robot sans quitter le jeu des yeux."""
import queue
import sys
import threading

# (fréquence en hertz, durée en millisecondes)
AIRS = {
    "depart": ((660, 90), (880, 120)),
    "a_toi": ((880, 90), (660, 140)),
    "a_moi": ((660, 90), (880, 140)),
    "oups": ((330, 160),),
    "fin": ((880, 90), (660, 90), (440, 160)),
    "question": ((660, 90), (660, 90), (990, 160)),
    "alerte": ((300, 220), (300, 220)),
}
_file, _fil = queue.Queue(maxsize=4), None


def _tourner():
    import winsound
    while True:
        for f, d in AIRS[_file.get()]:
            try:
                winsound.Beep(f, d)
            except RuntimeError:        # pas de carte son
                break


def jouer(nom, actif=True):
    """Ne fait jamais attendre le jeu. Si trop de sons attendent déjà, on se tait."""
    global _fil
    if not actif or sys.platform != "win32":
        return
    if _fil is None:
        _fil = threading.Thread(target=_tourner, daemon=True)
        _fil.start()
    try:
        _file.put_nowait(nom)
    except queue.Full:
        pass
