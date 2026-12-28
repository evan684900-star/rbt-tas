import sys

import torch  # noqa: F401  (à charger avant Qt : évite un conflit de DLL sous Windows)

from robot.interface import lancer

if __name__ == "__main__":
    sys.exit(lancer())
