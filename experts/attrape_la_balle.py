"""Bot expert pour le petit jeu d'essai : repère la balle et le panier par leur couleur."""
import numpy as np

NOM = "Attrape la balle"  # doit être identique au nom du profil dans l'appli


def decider(image):
    """image : capture en couleur (H, L, 3). Renvoie les touches à tenir enfoncées."""
    a = image[::4, ::4].astype(int)
    balle = np.flatnonzero(((a[..., 0] > 200) & (a[..., 2] < 90)).any(axis=0))
    panier = np.flatnonzero((a[-9:] > 230).all(axis=-1).any(axis=0))
    if not len(balle) or not len(panier):
        return set()
    ecart = (balle.mean() - panier.mean()) / a.shape[1]
    return {"DROITE"} if ecart > 0.04 else {"GAUCHE"} if ecart < -0.04 else set()
