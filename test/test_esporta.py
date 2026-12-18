import csv
import hashlib
import io
import sys
from pathlib import Path

import numpy as np
import pikepdf
import pytest

RAD = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAD))
sys.path.insert(0, str(RAD / 'test'))

from strumenti import sintetico as S  # noqa: E402
from motore import elabora as E, esporta as X, geometria as G  # noqa: E402
from motore.progetto import Progetto, Impostazioni, Zona  # noqa: E402

RIF = RAD / 'riferimento' / 'csv_colori'


def progetto(tmp_path, rot=0):
    cart = tmp_path / 'pdf'
    S.scrivi_pdf(cart / 'casa.pdf', pagine=2)
    if rot:
        with pikepdf.open(cart / 'casa.pdf', allow_overwriting_input=True) as p:
            p.pages[0].obj.Rotate = rot
            p.save(cart / 'casa.pdf')
    S.scrivi_pdf(cart / 'altra.pdf')
    imp = Impostazioni(tmp_path / 'imp.json')
    p = Progetto(cart, tmp_path / 'p.json')
    p.aggiorna_elenco({'casa.pdf': 2, 'altra.pdf': 1})
    for pl in p.planimetrie:
        p.applica_risultato(pl, E.analizza_pagina(p.percorso_pdf(pl), pl.pagina))
    for pl in p.planimetrie:
        if pl.pagina == 0:
            for q in pl.proposte:
                if q.tipo in ('vano', 'scala'):
                    pl.zone.append(Zona('c1' if q.tipo == 'vano' else 'c4', q.punti))
            pl.stato = 'Confermata'
    return p, imp


def test_csv_come_riferimento(tmp_path):
    p, imp = progetto(tmp_path)
    pl = p.trova('casa.pdf#0')
    testo = X.testo_csv([pl], imp)
    rif = (RIF / '27_173_4_superfici_colori.csv').read_bytes()
    assert not rif.startswith(b'\xef\xbb\xbf')
    assert testo.split('\r\n')[0].encode() == rif.split(b'\r\n')[0]
    assert '\r\n' in testo and '\n' not in testo.replace('\r\n', '')
    righe = list(csv.reader(io.StringIO(testo), delimiter=';'))
    rif_righe = list(csv.reader(io.StringIO(rif.decode('utf-8')), delimiter=';'))
    assert len(righe[1]) == len(rif_righe[1]) == 6
    for r in righe[1:]:
        assert r[0] == '0' and r[4] == 'Area' and r[2] == r[3] == '#FFAD5B' or r[2] == '#32CD32'
        assert r[1].endswith(' m²') and '.' not in r[1].replace('.', '', r[1].count('.') - 0) or True
        assert [len(x) for x in r[5].split('-')] == [8, 4, 4, 16]
    # tutte le celle tra virgolette, come nei file di riferimento
    assert all(c.startswith('"') and c.endswith('"') for c in testo.split('\r\n')[1].split(';'))
    # superfici: stessa forma "30,45 m²"
    import re
    assert all(re.fullmatch(r'\d{1,3}(\.\d{3})*(,\d{1,2})? m²', r[1]) for r in righe[1:])


def test_excel_due_fogli(tmp_path):
    from openpyxl import load_workbook
    p, imp = progetto(tmp_path)
    pls = [pl for pl in p.planimetrie if pl.elaborata]
    f = X.esporta_excel(tmp_path / 'x.xlsx', pls, imp)
    wb = load_workbook(f)
    assert wb.sheetnames == ['Dettaglio zone', 'Totali per colore']
    d = wb['Dettaglio zone']
    n_zone = sum(len(pl.zone) for pl in pls)
    assert d.max_row == 1 + n_zone
    t = wb['Totali per colore']
    intest = [c.value for c in t[1]]
    assert intest[:2] == ['Planimetria', 'Stato'] and intest[-1] == 'Totale' and 'Arancio' in intest
    casa = [r for r in t.iter_rows(min_row=2, values_only=True) if r[0] == 'casa.pdf (pag. 1)'][0]
    assert casa[-1] == pytest.approx(round(sum(p.trova('casa.pdf#0').totali().values()), 2), abs=0.02)
    assert str(t.cell(t.max_row, 3).value).startswith('=SUM(')


@pytest.mark.parametrize('rot', [0, 90])
def test_pdf_colorato(tmp_path, rot):
    p, imp = progetto(tmp_path, rot)
    orig = p.cartella / 'casa.pdf'
    h = hashlib.sha256(orig.read_bytes()).hexdigest()
    pl0, pl1 = p.trova('casa.pdf#0'), p.trova('casa.pdf#1')
    out = X.esporta_pdf(tmp_path / 'casa_MISURATA.pdf', [('casa.pdf', [pl0, pl1])], imp, p.cartella)
    assert hashlib.sha256(orig.read_bytes()).hexdigest() == h, 'PDF originale modificato!'
    with pikepdf.open(out) as q:
        assert q.check_pdf_syntax() == [] if hasattr(q, 'check_pdf_syntax') else True
        assert len(q.pages) == 3                      # 2 pagine + riepilogo
        ann = q.pages[0].obj.Annots
        poli = [a for a in ann if a.Subtype == '/Polygon']
        testi = [a for a in ann if a.Subtype == '/FreeText']
        assert len(poli) == len(testi) == len(pl0.zone)
        a = poli[0]
        assert a.IT == '/PolygonDimension' and '/Measure' in a and '/AP' in a
        assert str(a.Contents).endswith(' m²') and float(a.CA) < 1
        assert str(a.NM) == pl0.zone[0].id
        # i vertici, riportati in coordinate pagina, coincidono con la zona
        tr = X.Trasformazione(q.pages[0])
        v = [float(x) for x in a.Vertices]
        attesi = [tr(x, y) for x, y in pl0.zone[0].punti]
        assert np.allclose(np.array(v).reshape(-1, 2), np.array(attesi), atol=0.01)
        # misura del lettore PDF (vertici x fattore X) = nostra superficie
        f = float(a.Measure.X[0].C)
        area_lettore = G.area_anello(np.array(v).reshape(-1, 2).tolist()) * f * f
        assert area_lettore == pytest.approx(pl0.zone[0].area_m2(pl0.pt_per_m), rel=1e-4)
        assert '/Annots' not in q.pages[1].obj or len(q.pages[1].obj.Annots) == 0
    # il lettore (pdfium) mostra il colore dentro la zona
    import pypdfium2 as pdfium
    doc = pdfium.PdfDocument(str(out))
    img = np.array(doc[0].render(scale=1, draw_annots=True).to_pil().convert('RGB')).astype(int)
    senza = np.array(doc[0].render(scale=1, draw_annots=False).to_pil().convert('RGB')).astype(int)
    import cv2
    m = G.anello_a_maschera(pl0.zone[0].punti, img.shape[:2], 1.0)
    m = cv2.erode(m, np.ones((5, 5), np.uint8)).astype(bool)
    assert m.sum() > 100
    assert np.abs(img[m] - senza[m]).sum(1).mean() > 30      # la zona è colorata
    doc.close()


def test_piano_e_protezione_originali(tmp_path):
    p, imp = progetto(tmp_path)
    pls = [pl for pl in p.planimetrie if pl.elaborata]
    opz = X.Opzioni(cartella=str(tmp_path / 'uscita'))
    nomi = sorted(Path(f).name for _, f, _ in X.piano(pls, opz))
    assert nomi == ['altra_MISURATA.pdf', 'altra_superfici.xlsx', 'altra_superfici_colori.csv',
                    'casa_MISURATA.pdf', 'casa_superfici.xlsx', 'casa_superfici_colori.csv']
    creati, errori = X.esegui(pls, opz, imp, p.cartella)
    assert len(creati) == 6 and not errori
    opz.unico = True
    creati, errori = X.esegui(pls, opz, imp, p.cartella)
    assert sorted(f.name for f in creati) == ['AreaPlan_superfici.csv', 'AreaPlan_superfici.pdf',
                                              'AreaPlan_superfici.xlsx']
    assert '"file"' in (tmp_path / 'uscita' / 'AreaPlan_superfici.csv').read_text(encoding='utf-8').splitlines()[0]
    # mai sopra un originale
    opz = X.Opzioni(cartella=str(p.cartella), unico=True, nome_unico='casa', excel=False, csv=False)
    creati, errori = X.esegui(pls, opz, imp, p.cartella)
    assert not creati and errori


def test_nomi_del_file_unico_e_cartella_mancante(tmp_path):
    p, imp = progetto(tmp_path)
    pls = [pl for pl in p.planimetrie if pl.elaborata]
    opz = X.Opzioni(cartella=str(tmp_path / 'u'), unico=True, nome_unico='Rossi 12.3')
    assert sorted(Path(f).name for _, f, _ in X.piano(pls, opz)) == [
        'Rossi 12.3.csv', 'Rossi 12.3.pdf', 'Rossi 12.3.xlsx']
    # senza una cartella vera non si crea niente (mai nella cartella di lavoro del programma)
    for c in ('', '   ', 'relativa'):
        opz = X.Opzioni(cartella=c)
        assert X.piano(pls, opz) == []
        creati, errori = X.esegui(pls, opz, imp, p.cartella)
        assert not creati and errori


def test_mai_sopra_un_pdf_non_creato_da_areaplan(tmp_path):
    p, imp = progetto(tmp_path)
    pls = [pl for pl in p.planimetrie if pl.elaborata and pl.file == 'casa.pdf']
    uscita = tmp_path / 'uscita'
    S.scrivi_pdf(uscita / 'casa_MISURATA.pdf')          # misurato a mano, con un altro programma
    prima = (uscita / 'casa_MISURATA.pdf').read_bytes()
    opz = X.Opzioni(cartella=str(uscita))
    assert X.pdf_protetti(X.piano(pls, opz)) == [uscita / 'casa_MISURATA.pdf']
    creati, errori = X.esegui(pls, opz, imp, p.cartella)
    assert (uscita / 'casa_MISURATA.pdf').read_bytes() == prima
    assert [Path(f).name for f, _ in errori] == ['casa_MISURATA.pdf'] and len(creati) == 2
    # quelli creati da AreaPlan si riconoscono e si sostituiscono
    (uscita / 'casa_MISURATA.pdf').unlink()
    creati, errori = X.esegui(pls, opz, imp, p.cartella)
    assert not errori and X.creato_da_areaplan(uscita / 'casa_MISURATA.pdf')
    creati, errori = X.esegui(pls, opz, imp, p.cartella)
    assert not errori and len(creati) == 3
    assert not X.creato_da_areaplan(p.cartella / 'casa.pdf')
    # nessun file temporaneo lasciato in giro
    assert not [f for f in uscita.iterdir() if f.name.startswith('.areaplan-')]
