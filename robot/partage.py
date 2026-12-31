"""Un petit film d'un passage, à garder ou à montrer à un pote."""
import numpy as np
from PIL import Image, ImageDraw, ImageFont

from .touches import etiquette

MAXI = 20           # secondes


def film(images, touches, noms, ips, debut, fin, chemin, cote=252):
    """Écrit un GIF de la partie vue par le robot, touches comprises. Renvoie sa durée en secondes."""
    debut = max(0, int(debut))
    fin = min(len(images), int(fin), debut + round(MAXI * ips))
    if fin - debut < 2:
        raise ValueError("Ce passage est trop court.")
    pas = max(1, round(ips / 8))        # 8 images par seconde suffisent et le fichier reste léger
    police, vues = ImageFont.load_default(14), []
    for i in range(debut, fin, pas):
        im = Image.new("L", (cote, cote + 26), 18)
        im.paste(Image.fromarray(np.asarray(images[i], np.uint8)).resize((cote, cote), Image.Resampling.BICUBIC), (0, 0))
        tenues = " + ".join(etiquette(n) for n, t in zip(noms, touches[i]) if t) or "-"
        ImageDraw.Draw(im).text((6, cote + 4), tenues[:34], fill=235, font=police)
        vues.append(im)
    vues[0].save(chemin, save_all=True, append_images=vues[1:], duration=round(1000 * pas / ips), loop=0, optimize=False)
    return (fin - debut) / ips
