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


ETICHETTE = {'soggiorno': 'SOGGIORNO', 'camera': 'CAMERA', 'bagno': 'BAGNO'}


def m2px(x, y):
    return (int(round((ORIGINE[0] + x * PT_PER_M) * K)), int(round((ORIGINE[1] + y * PT_PER_M) * K)))


def m2pt(x, y):
    return (ORIGINE[0] + x * PT_PER_M, ORIGINE[1] + y * PT_PER_M)


def disegno(porte_aperte=False, nord=False, etichette=False):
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
    # porte: apertura nel muro chiusa da una linea sottile (o lasciata aperta)
    cv2.rectangle(img, m2px(6.0, 1.5), m2px(6.3, 2.4), 255, -1)
    if not porte_aperte:
        linea(6.15, 1.5, 6.15, 2.4)
    else:
        # ingresso dall'esterno senza linea
        cv2.rectangle(img, m2px(0, 3.0), m2px(0.3, 3.9), 255, -1)
    cv2.rectangle(img, m2px(7.8, 4.0), m2px(8.7, 4.3), 255, -1)
    linea(7.8, 4.15, 8.7, 4.15)
    # gradini della scala: una linea ogni 0,28 m e il corrimano centrale
    y = 4.3 + 0.28
    while y < 7.7 - 0.1:
        linea(6.3, y, 9.0, y)
        y += 0.28
    linea(7.65, 4.3, 7.65, 7.7)
    # numeri o nomi nelle stanze (testo scansionato)
    for nome, (x0, y0, x1, y1) in STANZE.items():
        if nome in ('scala', 'cavedio'):
            continue
        cx, cy = m2px((x0 + x1) / 2, (y0 + y1) / 2)
        if etichette:
            testo = ETICHETTE[nome]
            (tw, th), _ = cv2.getTextSize(testo, cv2.FONT_HERSHEY_DUPLEX, 0.7, 2)
            if nome == 'camera':
                # scritta in verticale, come capita spesso nelle planimetrie
                tmp = np.full((th + 12, tw + 8), 255, np.uint8)
                cv2.putText(tmp, testo, (4, th + 4), cv2.FONT_HERSHEY_DUPLEX, 0.7, nero, 2)
                tmp = cv2.rotate(tmp, cv2.ROTATE_90_COUNTERCLOCKWISE)
                h, w = tmp.shape
                img[cy - h // 2:cy - h // 2 + h, cx - w // 2:cx - w // 2 + w] &= tmp
            else:
                cv2.putText(img, testo, (cx - tw // 2, cy + th // 2), cv2.FONT_HERSHEY_DUPLEX, 0.7, nero, 2)
        else:
            cv2.putText(img, '1', (cx, cy), cv2.FONT_HERSHEY_SIMPLEX, 1.2, nero, 3)
    if nord:
        # rosa dei venti: cerchio con una freccia, fuori dall'edificio
        c = m2px(14.5, 11.0)
        cv2.circle(img, c, 45, nero, 2)
        cv2.circle(img, c, 38, nero, 1)
        tri = np.array([[c[0], c[1] - 38], [c[0] - 14, c[1] + 25], [c[0] + 14, c[1] + 25]], np.int32)
        cv2.polylines(img, [tri], True, nero, 2)
        cv2.line(img, (c[0], c[1] - 38), (c[0], c[1] + 25), nero, 1)
    # cortile: area esterna recintata da una sola linea sottile
    cv2.rectangle(img, m2px(0, 9.0), m2px(8, 13.0), nero, 1)
    return img


def scrivi_pdf(percorso, con_scala=True, pagine=1, riduzione=1.0, **opzioni):
    """riduzione: come quando il catasto stampa in A4 un foglio A3 (1.5): scansione più fitta e
    i due formati scritti in fondo."""
    img = disegno(**opzioni)
    if riduzione != 1:
        img = cv2.resize(img, None, fx=riduzione, fy=riduzione, interpolation=cv2.INTER_NEAREST)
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
        if riduzione != 1:
            cs += ('BT /F1 6 Tf 20 12 Td (Formato di acquisizione: A3\\(297x420\\) - '
                   'Formato stampa richiesto: A4\\(210x297\\)) Tj ET\n')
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


# ---------------------------------------------------------------- disegno vettoriale (CAD)
# Pianta disegnata come nei PDF CAD: muri a doppia linea sottile, porte senza linea,
# cabine con le "T" in testa ai divisori, rosa dei venti, nomi delle stanze come testo.
VETT = {
    # nome: (x0, y0, x1, y1) interno in metri, dall'origine dell'edificio
    'camera': (0.3, 0.3, 4.5, 4.0),
    'bagno': (4.6, 0.3, 7.0, 2.5),
    'disimpegno': (0.3, 4.1, 11.7, 5.3),
    'soggiorno': (7.1, 0.3, 11.7, 4.0),
    'cabina1': (0.3, 5.4, 2.0, 7.7),
    'cabina2': (2.1, 5.4, 3.8, 7.7),
    'cabina3': (3.9, 5.4, 5.6, 7.7),
}
NOMI_VETT = {'camera': 'Camera', 'bagno': 'Bagno', 'disimpegno': 'Disimpegno',
             'soggiorno': 'Soggiorno', 'cabina1': 'Cabina', 'cabina2': 'Cabina', 'cabina3': 'Cabina'}


def scrivi_pdf_vettoriale(percorso, angolo=0.0, nord=True, testo=True):
    """Planimetria vettoriale 1:200 con porte aperte. angolo: rotazione dell'edificio (gradi)
    attorno al suo angolo in alto a sinistra."""
    import math
    ox, oy = ORIGINE
    c, s_ = math.cos(math.radians(angolo)), math.sin(math.radians(angolo))

    def P(x, y):               # metri -> punti PDF (origine in basso a sinistra)
        X, Y = x * PT_PER_M, y * PT_PER_M
        X, Y = X * c - Y * s_, X * s_ + Y * c
        return ox + X, H_PT - (oy + Y)

    cs = []

    def linea(x0, y0, x1, y1, w=0.25):
        a, b = P(x0, y0), P(x1, y1)
        cs.append(f'{w} w {a[0]:.3f} {a[1]:.3f} m {b[0]:.3f} {b[1]:.3f} l S')

    def muro(x0, y0, x1, y1, aperture=()):
        """Muro a doppia linea fra (x0,y0) e (x1,y1), orizzontale o verticale, spessore 0.1
        verso l'esterno del rettangolo; aperture: lista di (da, a) lungo il muro."""
        orizz = y0 == y1
        lun0, lun1 = (x0, x1) if orizz else (y0, y1)
        tratti, inizio = [], lun0
        for a, b in sorted(aperture):
            tratti.append((inizio, a)); inizio = b
        tratti.append((inizio, lun1))
        for a, b in tratti:
            if b - a <= 0:
                continue
            if orizz:
                linea(a, y0, b, y0); linea(a, y0 - 0.1, b, y0 - 0.1)
                linea(a, y0 - 0.1, a, y0); linea(b, y0 - 0.1, b, y0)
            else:
                linea(x0, a, x0, b); linea(x0 - 0.1, a, x0 - 0.1, b)
                linea(x0 - 0.1, a, x0, a); linea(x0 - 0.1, b, x0, b)

    # perimetro esterno (spesso 0.3: tre linee) con ingresso aperto sul disimpegno
    for d in (0.0, 0.15, 0.3):
        pass
    linea(0, 0, 12, 0); linea(0.3, 0.3, 11.7, 0.3)
    linea(0, 8, 12, 8); linea(0.3, 7.7, 11.7, 7.7)
    linea(0, 0, 0, 4.3); linea(0, 5.1, 0, 8); linea(0.3, 0.3, 0.3, 4.3); linea(0.3, 5.1, 0.3, 7.7)
    linea(0, 4.3, 0.3, 4.3); linea(0, 5.1, 0.3, 5.1)                 # ingresso aperto (0,8 m)
    linea(12, 0, 12, 8); linea(11.7, 0.3, 11.7, 7.7)
    # muri interni a doppia linea con porte aperte (varchi senza linea)
    muro(4.6, 0.3, 4.6, 4.0, [(1.0, 1.8)])                 # camera | bagno (porta 0,8)
    muro(7.1, 0.3, 7.1, 4.0)                               # bagno | soggiorno
    muro(4.6, 2.6, 7.1, 2.6)                               # sotto il bagno
    muro(0.3, 4.1, 4.6, 4.1, [(2.0, 2.9)])                 # camera | disimpegno (porta 0,9)
    muro(4.6, 4.1, 11.7, 4.1, [(5.0, 5.8), (8.5, 9.5)])    # bagno e soggiorno | disimpegno
    muro(0.3, 5.4, 11.7, 5.4, [(0.6, 1.6), (2.4, 3.4), (4.2, 5.2), (5.7, 11.7)])  # cabine
    # divisori fra le cabine e fondo del locale dopo le cabine
    muro(2.1, 5.4, 2.1, 7.7); muro(3.9, 5.4, 3.9, 7.7); muro(5.7, 5.4, 5.7, 7.7)
    if nord:
        cx, cy = P(14.5, 11.0)
        r = 12.0
        cs.append(f'0.4 w {cx + r:.2f} {cy:.2f} m')
        k = 0.5523 * r
        cs.append(f'{cx + r:.2f} {cy + k:.2f} {cx + k:.2f} {cy + r:.2f} {cx:.2f} {cy + r:.2f} c '
                  f'{cx - k:.2f} {cy + r:.2f} {cx - r:.2f} {cy + k:.2f} {cx - r:.2f} {cy:.2f} c '
                  f'{cx - r:.2f} {cy - k:.2f} {cx - k:.2f} {cy - r:.2f} {cx:.2f} {cy - r:.2f} c '
                  f'{cx + k:.2f} {cy - r:.2f} {cx + r:.2f} {cy - k:.2f} {cx + r:.2f} {cy:.2f} c S')
        cs.append(f'{cx:.2f} {cy + r - 1:.2f} m {cx - 4:.2f} {cy - 7:.2f} l {cx + 4:.2f} {cy - 7:.2f} l h S')
    if testo:
        for nome, (x0, y0, x1, y1) in VETT.items():
            X, Y = P((x0 + x1) / 2, (y0 + y1) / 2)
            t = NOMI_VETT[nome]
            cs.append(f'BT /F1 7 Tf {X - len(t) * 1.7:.2f} {Y - 2:.2f} Td ({t}) Tj ET')
    # quota della scala, come nei PDF veri
    x = 560.0
    ya, yb = 200.0, 200.0 + 10 * PT_PER_M
    cs.append('0 0 1 RG 0.5 w')
    cs.append(f'{x} {H_PT - ya} m {x} {H_PT - yb} l S')
    for yy in (ya, yb):
        cs.append(f'{x - 3} {H_PT - yy - 3} m {x + 3} {H_PT - yy + 3} l S')
    cs.append(f'BT /F1 7 Tf 0 -1 1 0 {x + 4} {H_PT - (ya + yb) / 2 + 15} Tm (10 metri) Tj ET')
    pdf = pikepdf.new()
    font = pikepdf.Dictionary(Type=pikepdf.Name.Font, Subtype=pikepdf.Name.Type1,
                              BaseFont=pikepdf.Name.Helvetica)
    page = pikepdf.Dictionary(
        Type=pikepdf.Name.Page, MediaBox=[0, 0, W_PT, H_PT],
        Resources=pikepdf.Dictionary(Font=pikepdf.Dictionary(F1=font)),
        Contents=pikepdf.Stream(pdf, ('0 G\n' + '\n'.join(cs) + '\n').encode('latin-1')))
    pdf.pages.append(pikepdf.Page(page))
    Path(percorso).parent.mkdir(parents=True, exist_ok=True)
    pdf.save(str(percorso))
    return percorso


def centro_vett_pt(nome, angolo=0.0):
    import math
    x0, y0, x1, y1 = VETT[nome]
    x, y = (x0 + x1) / 2 * PT_PER_M, (y0 + y1) / 2 * PT_PER_M
    c, s_ = math.cos(math.radians(angolo)), math.sin(math.radians(angolo))
    return ORIGINE[0] + x * c - y * s_, ORIGINE[1] + x * s_ + y * c


def area_vett(nome):
    x0, y0, x1, y1 = VETT[nome]
    return (x1 - x0) * (y1 - y0)
