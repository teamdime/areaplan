"""Esportazione: Excel (dettaglio + totali per colore), CSV come quelli di riferimento,
PDF colorato con annotazioni Polygon modificabili (come il file _MISURATA).

I PDF originali vengono solo letti: il PDF colorato è sempre un file nuovo.
"""
from __future__ import annotations

import csv
import datetime
import io
import math
import os
import tempfile
from dataclasses import dataclass
from pathlib import Path

import pikepdf
from pikepdf import Name, Dictionary, Array, String

from . import geometria as G
from .formati import m2 as fmt_m2, m2_csv
from .progetto import CONFERMATA

SUFFISSO_PDF = '_MISURATA'
OPACITA = 0.3
CREATORE = 'AreaPlan'          # scritto nei file creati: AreaPlan sostituisce solo i propri PDF


def creato_da_areaplan(percorso) -> bool:
    """Vero solo per i PDF creati da AreaPlan (anche dalle versioni precedenti, che
    firmavano le annotazioni). Gli originali e i PDF misurati a mano non lo sono."""
    try:
        with pikepdf.open(str(percorso)) as pdf:
            if str(pdf.docinfo.get('/Creator', '')) == CREATORE:
                return True
            for pg in pdf.pages:
                for a in pg.obj.get('/Annots', None) or []:
                    if str(a.get('/T', '')) == CREATORE:
                        return True
    except Exception:       # noqa: BLE001 - file illeggibile: non è sicuramente nostro
        return False
    return False


def _scrivi_sicuro(percorso, scrivi):
    """Scrive in un file temporaneo nella stessa cartella e poi lo mette al suo posto:
    se qualcosa va storto non resta un file a metà."""
    percorso = Path(percorso)
    fd, tmp = tempfile.mkstemp(dir=percorso.parent, prefix='.areaplan-', suffix=percorso.suffix)
    os.close(fd)
    try:
        scrivi(tmp)
        os.replace(tmp, percorso)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


@dataclass
class Riga:
    file: str
    pagina: int            # 0 = prima pagina
    numero: int            # numero della zona nella planimetria
    colore_id: str
    colore_nome: str
    colore_hex: str
    area: float
    scala: str
    stato: str
    id: str
    destinazione: str = ''


def righe(planimetrie, impostazioni):
    out = []
    for pl in planimetrie:
        ppm = pl.pt_per_m
        for n, z in enumerate(pl.zone, 1):
            c = impostazioni.colore(z.colore)
            out.append(Riga(pl.file, pl.pagina, n, z.colore, c.nome if c else 'Colore tolto',
                            (c.hex if c else '#808080').upper(), z.area_m2(ppm) if ppm else 0.0,
                            f'1:{round(pl.scala.rapporto)}' if ppm else 'mancante', pl.stato, z.id,
                            getattr(z, 'nome', '')))
    return out


def ordine_colori(impostazioni, rr):
    usati = []
    for c in impostazioni.colori:
        if any(r.colore_id == c.id for r in rr):
            usati.append((c.id, c.nome, c.hex.upper()))
    for r in rr:
        if r.colore_id not in [u[0] for u in usati]:
            usati.append((r.colore_id, r.colore_nome, r.colore_hex))
    return usati


def non_confermate(planimetrie):
    return [pl for pl in planimetrie if pl.stato != CONFERMATA]


# ====================================================================== Excel
def esporta_excel(percorso, planimetrie, impostazioni):
    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
    from openpyxl.utils import get_column_letter

    rr = righe(planimetrie, impostazioni)
    wb = Workbook()
    ws = wb.active
    ws.title = 'Dettaglio zone'
    grassetto = Font(bold=True)
    testa = PatternFill('solid', fgColor='DDE6F5')
    sottile = Side(style='thin', color='BBBBBB')
    bordo = Border(top=sottile, bottom=sottile, left=sottile, right=sottile)
    intest = ['File', 'Pagina', 'Zona', 'Destinazione', 'Colore', 'Codice colore', 'Superficie (m²)', 'Scala',
              'Stato', 'Id annotazione']
    ws.append(intest)
    for c in ws[1]:
        c.font, c.fill, c.border = grassetto, testa, bordo
    for r in rr:
        ws.append([r.file, r.pagina + 1, r.numero, r.destinazione, r.colore_nome, r.colore_hex,
                   round(r.area, 2), r.scala, r.stato, r.id])
        riga = ws.max_row
        ws.cell(riga, 6).fill = PatternFill('solid', fgColor=r.colore_hex.lstrip('#'))
        ws.cell(riga, 7).number_format = '#,##0.00'
        for c in ws[riga]:
            c.border = bordo
    for i, w in enumerate([34, 8, 7, 20, 18, 14, 16, 10, 16, 38], 1):
        ws.column_dimensions[get_column_letter(i)].width = w
    ws.freeze_panes = 'A2'
    ws.auto_filter.ref = f'A1:J{max(1, ws.max_row)}'

    # ---- totali: una riga per planimetria, una colonna per colore
    wt = wb.create_sheet('Totali per colore')
    colori = ordine_colori(impostazioni, rr)
    wt.append(['Planimetria', 'Stato'] + [nome for _, nome, _ in colori] + ['Totale'])
    for j, c in enumerate(wt[1], 1):
        c.font, c.border = grassetto, bordo
        c.alignment = Alignment(wrap_text=True, horizontal='center', vertical='center')
        c.fill = testa
        if 3 <= j < 3 + len(colori):
            c.fill = PatternFill('solid', fgColor=colori[j - 3][2].lstrip('#'))
    for pl in planimetrie:
        t = {}
        for r in rr:
            if r.file == pl.file and r.pagina == pl.pagina:
                t[r.colore_id] = t.get(r.colore_id, 0.0) + r.area
        nome = pl.file + (f' (pag. {pl.pagina + 1})' if pl.pagine_totali > 1 else '')
        wt.append([nome, pl.stato] + [round(t[cid], 2) if cid in t else None for cid, _, _ in colori]
                  + [round(sum(t.values()), 2)])
    n = wt.max_row
    wt.append(['TOTALE', ''] + [f'=SUM({get_column_letter(j)}2:{get_column_letter(j)}{n})' if n >= 2 else 0
                                for j in range(3, 4 + len(colori))])
    for riga in wt.iter_rows(min_row=2, max_row=wt.max_row):
        for c in riga:
            c.border = bordo
            if c.column >= 3:
                c.number_format = '#,##0.00'
    for c in wt[wt.max_row]:
        c.font = grassetto
    wt.column_dimensions['A'].width = 40
    wt.column_dimensions['B'].width = 16
    for j in range(3, 4 + len(colori)):
        wt.column_dimensions[get_column_letter(j)].width = 15
    wt.row_dimensions[1].height = 32
    wt.freeze_panes = 'C2'
    wb.properties.creator = CREATORE
    _scrivi_sicuro(percorso, lambda f: wb.save(str(f)))
    return percorso


# ====================================================================== CSV
INTESTAZIONE_CSV = ['pagina', 'superficie', 'colore_riferimento', 'colore_riempimento', 'tipo', 'id_annotazione']


def testo_csv(planimetrie, impostazioni, con_file=False):
    """Stesso formato dei CSV di riferimento: ; come separatore, virgola decimale,
    tutto tra virgolette, righe CRLF, UTF-8 senza BOM. Con più file si aggiunge
    in fondo la colonna "file"."""
    buf = io.StringIO()
    w = csv.writer(buf, delimiter=';', quoting=csv.QUOTE_ALL, lineterminator='\r\n')
    w.writerow(INTESTAZIONE_CSV + (['file'] if con_file else []))
    for r in righe(planimetrie, impostazioni):
        w.writerow([str(r.pagina), m2_csv(r.area), r.colore_hex, r.colore_hex, 'Area', r.id]
                   + ([r.file] if con_file else []))
    return buf.getvalue()


def esporta_csv(percorso, planimetrie, impostazioni, con_file=False):
    dati = testo_csv(planimetrie, impostazioni, con_file).encode('utf-8')
    _scrivi_sicuro(percorso, lambda f: Path(f).write_bytes(dati))
    return percorso


# ====================================================================== PDF
def _rgb(hx):
    hx = hx.lstrip('#')
    return [round(int(hx[i:i + 2], 16) / 255, 6) for i in (0, 2, 4)]


def _data_pdf():
    d = datetime.datetime.now().astimezone()
    off = d.utcoffset() or datetime.timedelta(0)
    m = int(off.total_seconds() // 60)
    return d.strftime('D:%Y%m%d%H%M%S') + f"{'+' if m >= 0 else '-'}{abs(m) // 60:02d}'{abs(m) % 60:02d}'"


class Trasformazione:
    """Da coordinate pagina (come le vede l'utente, origine in alto a sinistra)
    a coordinate PDF, tenendo conto di CropBox e rotazione."""

    def __init__(self, pagina: pikepdf.Page):
        box = pagina.obj.get('/CropBox', pagina.obj.get('/MediaBox'))
        if box is None:
            box = pagina.mediabox
        x0, y0, x1, y1 = [float(v) for v in box]
        self.x0, self.y0, self.x1, self.y1 = min(x0, x1), min(y0, y1), max(x0, x1), max(y0, y1)
        self.rot = int(pagina.obj.get('/Rotate', 0)) % 360

    def __call__(self, x, y):
        r = self.rot
        if r == 90:
            return self.x0 + y, self.y0 + x
        if r == 180:
            return self.x1 - x, self.y0 + y
        if r == 270:
            return self.x1 - y, self.y1 - x
        return self.x0 + x, self.y1 - y


def _numero_pdf(v):
    return f'{v:.3f}'.rstrip('0').rstrip('.')


# larghezze Helvetica (1/1000 em) per stimare lo spazio dell'etichetta
_LARGH = {c: 556 for c in '0123456789'}
_LARGH.update({',': 278, '.': 278, ' ': 278, 'm': 833, '²': 333})


def larghezza_testo(t, size):
    return sum(_LARGH.get(c, 600) for c in t) * size / 1000


def _font_helv(pdf):
    return pdf.make_indirect(Dictionary(Type=Name.Font, Subtype=Name.Type1, BaseFont=Name.Helvetica,
                                        Encoding=Name.WinAnsiEncoding))


def _stringa_pdf(t):
    """Testo per uno stream di contenuto con codifica WinAnsi (m² compreso)."""
    b = t.encode('cp1252')
    return '(' + b.replace(b'\\', b'\\\\').replace(b'(', b'\\(').replace(b')', b'\\)').decode('latin-1') + ')'


def _solo_latin1(t):
    return t.encode('latin-1', 'replace').decode('latin-1').replace('?', '').strip()


def _annotazioni_zona(pdf, pagina_pdf, tr, z, colore_hex, ppm, font, scala_txt):
    area = z.area_m2(ppm) if ppm else 0.0
    nome = _solo_latin1(getattr(z, 'nome', ''))
    testo = f'{nome} {fmt_m2(area)}' if nome else fmt_m2(area)
    rgb = _rgb(colore_hex)
    pts = [tr(x, y) for x, y in z.punti]
    xs, ys = [p[0] for p in pts], [p[1] for p in pts]
    rect = [min(xs) - 1, min(ys) - 1, max(xs) + 1, max(ys) + 1]
    ora = _data_pdf()
    # ---- aspetto del poligono (riempimento e bordo trasparenti)
    cs = [f'{rgb[0]} {rgb[1]} {rgb[2]} rg', f'{rgb[0]} {rgb[1]} {rgb[2]} RG', '0.5 w']
    cs.append(f'{_numero_pdf(pts[0][0])} {_numero_pdf(pts[0][1])} m')
    cs += [f'{_numero_pdf(x)} {_numero_pdf(y)} l' for x, y in pts[1:]]
    cs.append('h b*')
    ap = pikepdf.Stream(pdf, ('/GS0 gs\n' + '\n'.join(cs) + '\n').encode('latin-1'))
    ap.Type, ap.Subtype = Name.XObject, Name.Form
    ap.BBox = Array(rect)
    ap.Resources = Dictionary(ExtGState=Dictionary(GS0=Dictionary(Type=Name.ExtGState, CA=OPACITA, ca=OPACITA)))
    misura = Dictionary(
        Type=Name.Measure, Subtype=Name.RL, R=String(scala_txt),
        X=Array([Dictionary(Type=Name.NumberFormat, U=String('m'), C=round(1 / ppm, 8) if ppm else 1,
                            D=100, RD=String(','), RT=String('.'), SS=String(''))]),
        D=Array([Dictionary(Type=Name.NumberFormat, U=String('m'), C=1, D=100, RD=String(','),
                            RT=String('.'), SS=String(''))]),
        A=Array([Dictionary(Type=Name.NumberFormat, U=String('m²'), C=1, D=100, RD=String(','),
                            RT=String('.'), SS=String(''))]))
    poli = pdf.make_indirect(Dictionary(
        Type=Name.Annot, Subtype=Name.Polygon, Rect=Array(rect),
        Vertices=Array([round(v, 4) for p in pts for v in p]),
        C=Array(rgb), IC=Array(rgb), CA=OPACITA, BS=Dictionary(W=0.5),
        IT=Name.PolygonDimension, Measure=misura,
        Contents=String(testo), NM=String(z.id), Subj=String('Area'), T=String('AreaPlan'),
        M=String(ora), CreationDate=String(ora), F=4, P=pagina_pdf.obj,
        AP=Dictionary(N=ap)))
    # ---- etichetta visibile con i m² (FreeText modificabile)
    lx, ly = G.punto_etichetta(z.punti)
    cx, cy = tr(lx, ly)
    g = G.a_geometria(z.punti)
    lato = math.sqrt(max(g.area, 1))
    size = max(4.0, min(9.0, lato / 5))
    larg = larghezza_testo(testo, size) + 4
    alt = size * 1.25 + 2
    rot = tr.rot
    if rot in (90, 270):
        frect = [cx - alt / 2, cy - larg / 2, cx + alt / 2, cy + larg / 2]
    else:
        frect = [cx - larg / 2, cy - alt / 2, cx + larg / 2, cy + alt / 2]
    w, h = frect[2] - frect[0], frect[3] - frect[1]
    # testo disegnato orizzontale per chi guarda la pagina (anche se ruotata)
    if rot == 90:
        mat, bw, bh = f'0 1 -1 0 {w} 0 cm', h, w
    elif rot == 180:
        mat, bw, bh = f'-1 0 0 -1 {w} {h} cm', w, h
    elif rot == 270:
        mat, bw, bh = f'0 -1 1 0 0 {h} cm', h, w
    else:
        mat, bw, bh = '1 0 0 1 0 0 cm', w, h
    tc = (f'q {mat} 1 1 1 rg /GS1 gs 0 0 {_numero_pdf(bw)} {_numero_pdf(bh)} re f Q\n'
          f'q {mat} BT /Helv {_numero_pdf(size)} Tf 0 0 0 rg 2 {_numero_pdf((bh - size * 0.72) / 2)} Td '
          f'{_stringa_pdf(testo)} Tj ET Q\n')
    apt = pikepdf.Stream(pdf, tc.encode('latin-1'))
    apt.Type, apt.Subtype = Name.XObject, Name.Form
    apt.BBox = Array([0, 0, w, h])
    apt.Resources = Dictionary(Font=Dictionary(Helv=font),
                               ExtGState=Dictionary(GS1=Dictionary(Type=Name.ExtGState, ca=0.75)))
    etichetta = pdf.make_indirect(Dictionary(
        Type=Name.Annot, Subtype=Name.FreeText, Rect=Array(frect), Contents=String(testo),
        DA=String(f'0 0 0 rg /Helv {_numero_pdf(size)} Tf'), Q=1, BS=Dictionary(W=0), F=4,
        NM=String(z.id + '-m2'), Subj=String('Superficie'), T=String('AreaPlan'), M=String(ora),
        CreationDate=String(ora), P=pagina_pdf.obj, AP=Dictionary(N=apt)))
    return [poli, etichetta]


def _pagina_riepilogo(pdf, font, titolo, righe_tab, larghezza=595.0, altezza=842.0):
    """Aggiunge pagine di riepilogo: righe_tab = [(hex o None, testo, m² o None, grassetto)]."""
    per_pagina = 42
    pagine = [righe_tab[i:i + per_pagina] for i in range(0, max(1, len(righe_tab)), per_pagina)]
    bold = pdf.make_indirect(Dictionary(Type=Name.Font, Subtype=Name.Type1, BaseFont=Name('/Helvetica-Bold'),
                                        Encoding=Name.WinAnsiEncoding))
    for k, gruppo in enumerate(pagine):
        cs = [f'BT /F2 15 Tf 50 {altezza - 60} Td {_stringa_pdf(titolo + (f" ({k + 1})" if len(pagine) > 1 else ""))} Tj ET']
        y = altezza - 95
        for hx, testo, area, gr in gruppo:
            if hx:
                r, g, b = _rgb(hx)
                cs.append(f'{r} {g} {b} rg 0.4 G 0.5 w 50 {y - 3} 14 12 re B 0 g')
            f = 'F2' if gr else 'F1'
            cs.append(f'BT /{f} 10.5 Tf {72 if hx else 50} {y} Td {_stringa_pdf(testo)} Tj ET')
            if area is not None:
                t = fmt_m2(area)
                cs.append(f'BT /{f} 10.5 Tf {larghezza - 60 - larghezza_testo(t, 10.5):.2f} {y} Td {_stringa_pdf(t)} Tj ET')
            y -= 17
        cs.append(f'BT /F1 8 Tf 50 30 Td {_stringa_pdf("Superfici calcolate con AreaPlan dai contorni delle zone: misura geometrica, non superficie catastale ufficiale.")} Tj ET')
        pg = Dictionary(Type=Name.Page, MediaBox=Array([0, 0, larghezza, altezza]),
                        Resources=Dictionary(Font=Dictionary(F1=font, F2=bold)),
                        Contents=pikepdf.Stream(pdf, '\n'.join(cs).encode('latin-1')))
        pdf.pages.append(pikepdf.Page(pg))


def righe_riepilogo(planimetrie, impostazioni):
    rr = righe(planimetrie, impostazioni)
    tab = []
    for pl in planimetrie:
        sel = [r for r in rr if r.file == pl.file and r.pagina == pl.pagina]
        if not sel:
            continue
        intest = pl.file + (f' – pagina {pl.pagina + 1}' if pl.pagine_totali > 1 else '')
        scala = f'scala 1:{round(pl.scala.rapporto)}' if pl.pt_per_m else 'scala mancante'
        tab.append((None, f'{intest}  ({scala}, {pl.stato.lower()})', None, True))
        for cid, nome, hx in ordine_colori(impostazioni, sel):
            tab.append((hx, nome, sum(r.area for r in sel if r.colore_id == cid), False))
        tab.append((None, 'Totale', sum(r.area for r in sel), True))
        tab.append((None, '', None, False))
    if len({(r.file, r.pagina) for r in rr}) > 1:
        tab.append((None, 'TOTALE GENERALE PER COLORE', None, True))
        for cid, nome, hx in ordine_colori(impostazioni, rr):
            tab.append((hx, nome, sum(r.area for r in rr if r.colore_id == cid), False))
        tab.append((None, 'Totale', sum(r.area for r in rr), True))
    return tab


def esporta_pdf(percorso, gruppi, impostazioni, cartella, riepilogo=True, solo_pagine_misurate=False):
    """gruppi: [(nome file, [planimetrie di quel file])]. Copia le pagine dei PDF originali
    (aperti in sola lettura) in un PDF nuovo e aggiunge le annotazioni."""
    import contextlib
    with contextlib.ExitStack() as aperti:
        return _esporta_pdf(aperti, percorso, gruppi, impostazioni, cartella, riepilogo, solo_pagine_misurate)


def _esporta_pdf(aperti, percorso, gruppi, impostazioni, cartella, riepilogo, solo_pagine_misurate):
    out = pikepdf.new()
    font = _font_helv(out)
    tutte = []
    for nome, pls in gruppi:
        per_pagina = {pl.pagina: pl for pl in pls}
        src = aperti.enter_context(pikepdf.open(str(Path(cartella) / nome)))   # sola lettura
        indici = sorted(per_pagina) if solo_pagine_misurate else range(len(src.pages))
        for i in indici:
            out.pages.append(src.pages[i])
            pg = out.pages[-1]
            pl = per_pagina.get(i)
            if pl is None or not pl.zone:
                continue
            tr = Trasformazione(pg)
            ppm = pl.pt_per_m
            scala_txt = f'1:{round(pl.scala.rapporto)}' if ppm else ''
            annots = pg.obj.get('/Annots')
            if annots is None:
                pg.obj.Annots = Array()
                annots = pg.obj.Annots
            for z in pl.zone:
                c = impostazioni.colore(z.colore)
                for a in _annotazioni_zona(out, pg, tr, z, c.hex if c else '#808080', ppm, font, scala_txt):
                    annots.append(a)
        tutte += pls
    if riepilogo:
        _pagina_riepilogo(out, font, 'Riepilogo superfici per colore', righe_riepilogo(tutte, impostazioni))
    if '/AcroForm' not in out.Root:
        out.Root.AcroForm = Dictionary(DR=Dictionary(Font=Dictionary(Helv=font)), DA=String('/Helv 0 Tf 0 g'),
                                       Fields=Array())
    out.docinfo[Name.Creator] = String(CREATORE)
    out.docinfo[Name.Title] = String('Superfici misurate con AreaPlan')
    _scrivi_sicuro(percorso, lambda f: out.save(str(f)))
    return percorso


# ====================================================================== piano
@dataclass
class Opzioni:
    excel: bool = True
    csv: bool = True
    pdf: bool = True
    unico: bool = False
    cartella: str = ''
    nome_unico: str = 'AreaPlan_superfici'
    riepilogo_pdf: bool = True


def piano(planimetrie, opz: Opzioni):
    """Elenco dei file che verranno creati: [(tipo, percorso, [planimetrie])].
    Senza una cartella (assoluta) non si crea niente."""
    if not (opz.cartella or '').strip() or not Path(opz.cartella).is_absolute():
        return []
    cart = Path(opz.cartella)
    per_file = {}
    for pl in planimetrie:
        per_file.setdefault(pl.file, []).append(pl)
    out = []
    if opz.unico:
        nome = opz.nome_unico          # può contenere punti ("Rossi 12.3"): niente with_suffix
        if opz.excel:
            out.append(('excel', cart / (nome + '.xlsx'), planimetrie))
        if opz.csv:
            out.append(('csv', cart / (nome + '.csv'), planimetrie))
        if opz.pdf:
            out.append(('pdf', cart / (nome + '.pdf'), planimetrie))
    else:
        for f, pls in per_file.items():
            stem = Path(f).stem
            if opz.excel:
                out.append(('excel', cart / f'{stem}_superfici.xlsx', pls))
            if opz.csv:
                out.append(('csv', cart / f'{stem}_superfici_colori.csv', pls))
            if opz.pdf:
                out.append(('pdf', cart / f'{stem}{SUFFISSO_PDF}.pdf', pls))
    return out


def pdf_protetti(piano_file):
    """PDF già presenti che l'esportazione non sostituirà: non sono stati creati da AreaPlan
    (PDF originali, PDF misurati a mano)."""
    return [Path(f) for tipo, f, _ in piano_file
            if Path(f).suffix.lower() == '.pdf' and Path(f).exists() and not creato_da_areaplan(f)]


def esegui(planimetrie, opz: Opzioni, impostazioni, cartella_pdf, sovrascrivi=True):
    """Crea i file. Non scrive mai sopra un PDF che non è stato creato da AreaPlan
    (originali, PDF misurati a mano). Restituisce (creati, errori)."""
    creati, errori = [], []
    originali = {(Path(cartella_pdf) / pl.file).resolve() for pl in planimetrie}
    if planimetrie and (not (opz.cartella or '').strip() or not Path(opz.cartella).is_absolute()):
        return creati, [('', 'non è stata scelta la cartella dove salvare')]
    for tipo, percorso, pls in piano(planimetrie, opz):
        try:
            if Path(percorso).resolve() in originali:
                raise ValueError('il file di uscita coinciderebbe con un PDF originale')
            if Path(percorso).exists() and Path(percorso).suffix.lower() == '.pdf' \
                    and not creato_da_areaplan(percorso):
                raise FileExistsError('c\'è già un PDF con questo nome che non è stato creato da AreaPlan: '
                                      'non viene sostituito')
            if Path(percorso).exists() and not sovrascrivi:
                raise FileExistsError('esiste già')
            Path(percorso).parent.mkdir(parents=True, exist_ok=True)
            if tipo == 'excel':
                esporta_excel(percorso, pls, impostazioni)
            elif tipo == 'csv':
                esporta_csv(percorso, pls, impostazioni, con_file=opz.unico and len({p.file for p in pls}) > 1)
            else:
                gruppi = {}
                for pl in pls:
                    gruppi.setdefault(pl.file, []).append(pl)
                esporta_pdf(percorso, list(gruppi.items()), impostazioni, cartella_pdf, opz.riepilogo_pdf,
                            solo_pagine_misurate=opz.unico)
            creati.append(percorso)
        except PermissionError:
            errori.append((percorso, 'file aperto in un altro programma o cartella protetta'))
        except FileNotFoundError:
            errori.append((percorso, 'il PDF originale non si trova più nella cartella'))
        except Exception as e:      # noqa: BLE001 - l'errore va mostrato all'utente, si continua
            errori.append((percorso, str(e) or type(e).__name__))
    return creati, errori
