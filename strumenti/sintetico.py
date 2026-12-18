"""Genera planimetrie finte, simili a quelle del catasto, per i test automatici.

Scansione 1 bit a 200 dpi + quota "10 metri" vettoriale con due tacche oblique,
come nei PDF veri, ma senza alcun dato personale.
Scala 1:200 su A4 verticale. Coordinate del disegno in metri dall'angolo
in alto a sinistra dell'edificio (ORIGINE, in punti pagina).
"""
from __future__ import annotations

import zlib
from pathlib import Path

import numpy as np
import cv2
import pikepdf

W_PT, H_PT = 595.0, 842.0
DPI = 200
K = DPI / 72
SCALA = 200
PT_PER_M = 72 / 0.0254 / SCALA          # 14.173
PX_PER_M = PT_PER_M * K                 # 39.37
ORIGINE = (120.0, 300.0)                # angolo dell'edificio in punti pagina

# superfici attese (interne, in m²)
STANZE = {
    'soggiorno': (0.3, 0.3, 6.0, 7.7),    # x0, y0, x1, y1 in metri (interno dei muri)
    'camera': (6.3, 0.3, 11.7, 4.0),
    'scala': (6.3, 4.3, 9.0, 7.7),
    'bagno': (9.3, 4.3, 11.7, 6.9),
    'cavedio': (9.3, 7.0, 10.0, 7.7),     # 0.49 m²: vano piccolo
}


def m2px(x, y):
    return (int(round((ORIGINE[0] + x * PT_PER_M) * K)), int(round((ORIGINE[1] + y * PT_PER_M) * K)))


def m2pt(x, y):
    return (ORIGINE[0] + x * PT_PER_M, ORIGINE[1] + y * PT_PER_M)


def disegno():
    Wp, Hp = round(W_PT * K), round(H_PT * K)
    img = np.full((Hp, Wp), 255, np.uint8)
    nero = 0

    def rett_pieno(x0, y0, x1, y1):
        cv2.rectangle(img, m2px(x0, y0), m2px(x1, y1), nero, -1)

    def linea(x0, y0, x1, y1, t=1):
        cv2.line(img, m2px(x0, y0), m2px(x1, y1), nero, t)

    # cornice della scheda e intestazione (fuori dalla cornice, con "testo")
    cv2.rectangle(img, (60, 420), (Wp - 60, Hp - 80), nero, 2)
    cv2.rectangle(img, (500, 80), (Wp - 60, 380), nero, 2)
    cv2.line(img, (500, 230), (Wp - 60, 230), nero, 2)
    rng = np.random.default_rng(0)
    for riga in range(6):
        for c in range(40):
            if rng.random() < .8:
                x, y = 530 + c * 22, 110 + riga * 45
                cv2.rectangle(img, (x, y), (x + 12, y + 20), nero, 2)
    # muri esterni 0.3 m (pieni) e interni
    rett_pieno(0, 0, 12, 0.3); rett_pieno(0, 7.7, 12, 8.0)
    rett_pieno(0, 0, 0.3, 8.0); rett_pieno(11.7, 0, 12, 8.0)
    rett_pieno(6.0, 0, 6.3, 8.0)
    rett_pieno(6.3, 4.0, 12, 4.3)
    rett_pieno(9.0, 4.3, 9.3, 7.7)
    rett_pieno(9.3, 6.9, 11.7, 7.0)
    rett_pieno(10.0, 7.0, 10.1, 7.7)
    # porte: apertura nel muro chiusa da una linea sottile
    cv2.rectangle(img, m2px(6.0, 1.5), m2px(6.3, 2.4), 255, -1)
    linea(6.15, 1.5, 6.15, 2.4)
    cv2.rectangle(img, m2px(7.8, 4.0), m2px(8.7, 4.3), 255, -1)
    linea(7.8, 4.15, 8.7, 4.15)
    # gradini della scala: una linea ogni 0,28 m e il corrimano centrale
    y = 4.3 + 0.28
    while y < 7.7 - 0.1:
        linea(6.3, y, 9.0, y)
        y += 0.28
    linea(7.65, 4.3, 7.65, 7.7)
    # numeri nelle stanze (testo scansionato)
    for nome, (x0, y0, x1, y1) in STANZE.items():
        if nome in ('scala', 'cavedio'):
            continue
        cx, cy = m2px((x0 + x1) / 2, (y0 + y1) / 2)
        cv2.putText(img, '1', (cx, cy), cv2.FONT_HERSHEY_SIMPLEX, 1.2, nero, 3)
    # cortile: area esterna recintata da una sola linea sottile
    cv2.rectangle(img, m2px(0, 9.0), m2px(8, 13.0), nero, 1)
    return img


def scrivi_pdf(percorso, con_scala=True, pagine=1):
    img = disegno()
    pdf = pikepdf.new()
    bits = np.packbits(img > 127, axis=1)
    for _ in range(pagine):
        immagine = pikepdf.Stream(pdf, zlib.compress(bits.tobytes()))
        immagine.Type = pikepdf.Name.XObject
        immagine.Subtype = pikepdf.Name.Image
        immagine.Width, immagine.Height = img.shape[1], img.shape[0]
        immagine.ColorSpace = pikepdf.Name.DeviceGray
        immagine.BitsPerComponent = 1
        immagine.Filter = pikepdf.Name.FlateDecode
        cs = f'q {W_PT} 0 0 {H_PT} 0 0 cm /Im0 Do Q\n'
        if con_scala:
            # quota verticale sul bordo destro: due tacche oblique distanti 10 m
            x = 560.0
            ya, yb = 200.0, 200.0 + 10 * PT_PER_M
            cs += '0 0 1 RG 0.5 w\n'
            cs += f'{x} {H_PT - ya} m {x} {H_PT - yb} l S\n'
            for yy in (ya, yb):
                cs += f'{x - 3} {H_PT - yy - 3} m {x + 3} {H_PT - yy + 3} l S\n'
            ym = (ya + yb) / 2
            cs += f'BT /F1 7 Tf 0 -1 1 0 {x + 4} {H_PT - ym + 15} Tm (10 metri) Tj ET\n'
        cs += f'BT /F1 6 Tf 20 20 Td (Planimetria di prova AreaPlan) Tj ET\n'
        font = pikepdf.Dictionary(Type=pikepdf.Name.Font, Subtype=pikepdf.Name.Type1,
                                  BaseFont=pikepdf.Name.Helvetica)
        page = pikepdf.Dictionary(
            Type=pikepdf.Name.Page, MediaBox=[0, 0, W_PT, H_PT],
            Resources=pikepdf.Dictionary(XObject=pikepdf.Dictionary(Im0=immagine),
                                         Font=pikepdf.Dictionary(F1=font)),
            Contents=pikepdf.Stream(pdf, cs.encode('latin-1')))
        pdf.pages.append(pikepdf.Page(page))
    Path(percorso).parent.mkdir(parents=True, exist_ok=True)
    pdf.save(str(percorso))
    return percorso


def area_attesa(nome):
    x0, y0, x1, y1 = STANZE[nome]
    return (x1 - x0) * (y1 - y0)


def centro_pt(nome):
    x0, y0, x1, y1 = STANZE[nome]
    return m2pt((x0 + x1) / 2, (y0 + y1) / 2)


if __name__ == '__main__':
    import sys
    scrivi_pdf(sys.argv[1] if len(sys.argv) > 1 else 'prova.pdf')
