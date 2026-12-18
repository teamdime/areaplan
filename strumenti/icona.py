"""Disegna l'icona del programma (risorse/areaplan.ico e .png). Serve Pillow."""
from pathlib import Path
from PIL import Image, ImageDraw

QUI = Path(__file__).resolve().parent.parent / 'risorse'


def disegna(n=256):
    im = Image.new('RGBA', (n, n), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    s = n / 256
    d.rounded_rectangle([8 * s, 8 * s, 248 * s, 248 * s], radius=36 * s, fill=(255, 255, 255, 255),
                        outline=(40, 60, 90, 255), width=int(10 * s))
    # tre zone colorate come una piccola planimetria
    d.rectangle([40 * s, 40 * s, 140 * s, 150 * s], fill=(255, 173, 91, 255))
    d.rectangle([140 * s, 40 * s, 216 * s, 110 * s], fill=(50, 205, 50, 255))
    d.rectangle([140 * s, 110 * s, 216 * s, 216 * s], fill=(123, 123, 192, 255))
    d.rectangle([40 * s, 150 * s, 140 * s, 216 * s], fill=(255, 215, 0, 255))
    w = int(8 * s)
    for r in ([40, 40, 216, 216],):
        d.rectangle([x * s for x in r], outline=(30, 30, 30, 255), width=w)
    d.line([140 * s, 40 * s, 140 * s, 216 * s], fill=(30, 30, 30, 255), width=w)
    d.line([40 * s, 150 * s, 140 * s, 150 * s], fill=(30, 30, 30, 255), width=w)
    d.line([140 * s, 110 * s, 216 * s, 110 * s], fill=(30, 30, 30, 255), width=w)
    return im


if __name__ == '__main__':
    QUI.mkdir(exist_ok=True)
    im = disegna()
    im.save(QUI / 'areaplan.png')
    im.save(QUI / 'areaplan.ico', sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)])
    print('ok')
