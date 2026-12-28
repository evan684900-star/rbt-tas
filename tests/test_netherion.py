"""Le bot de Nétherion, sans le jeu : images fabriquées."""
import numpy as np
import pytest

from robot import experts
from experts import netherion as n


def test_echelles():
    assert n.echelles(400, 660)[0] == 1
    assert n.echelles(720, 1200)[0] == 3
    assert n.echelles(1080, 1920)[0] == 4


def decor(zoom=1):
    a = np.full((270, 480, 3), 25, np.uint8)
    a[120:131, 202:262] = (70, 80, 85)
    a[120:123, 202:262] = (70, 110, 50)          # mousse d'une plateforme flottante
    a[200:211] = (70, 80, 85)
    a[200:203] = (70, 110, 50)                   # sol : pas une plateforme
    return np.repeat(np.repeat(a, zoom, 0), zoom, 1)


def test_plateformes():
    (x, y), = n.plateformes(decor().astype(np.int16))
    assert abs(x - 232) < 6 and abs(y - 120) < 4


@pytest.mark.parametrize("zoom", [1, 4])
def test_decider_ne_plante_pas(zoom):
    assert experts.trouver("Nétherion - Google Chrome").stem == "netherion"
    decider = experts.charger("Nétherion - Google Chrome")
    for _ in range(5):
        assert isinstance(decider(decor(zoom)), set)
    assert decider(np.zeros((1080, 1920, 3), np.uint8)) <= {"ENTREE"}      # cinématique
