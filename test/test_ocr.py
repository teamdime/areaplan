"""Destinazioni dei vani: dizionario, scritte del PDF, OCR con Tesseract (se installato)."""
import sys
from pathlib import Path

import pytest

RAD = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAD))

from motore import elabora as E, geometria as G, ocr as O, progetto as PR  # noqa: E402
from strumenti import sintetico as S  # noqa: E402


@pytest.mark.parametrize('testo,atteso', [
    ('CAMERA', 'Camera'), ('Letto', 'Camera'), ('camera 2', 'Camera'), ('W.C.', 'W.C.'), ('wc', 'W.C.'),
    ('Rip.', 'Ripostiglio'), ('DIS.', 'Disimpegno'), ('Soggiomo', 'Soggiorno'), ('Cucina', 'Cucina'),
    ('BAGNO', 'Bagno'), ('Cabina', 'Cabina'), ('Balcone', 'Balcone'), ('Ingresso', 'Ingresso'),
])
def test_destinazioni_riconosciute(testo, atteso):
    assert O.destinazione(testo) == atteso


@pytest.mark.parametrize('testo', ['Via Roma', '12', 'Foglio', 'Particella', 'sub', 'Rossi', 'h', ''])
def test_altre_scritte_ignorate(testo):
    assert O.destinazione(testo) is None


def test_frase_di_due_parole():
    parole = [O._Parola('Vano', 0, 0, 10, 4, ('r', 1)), O._Parola('scala', 12, 0, 22, 4, ('r', 1))]
    assert [e.nome for e in O._etichette_da_parole(parole)] == ['Vano scala']


def test_scritte_vere_del_pdf_danno_il_nome_ai_vani(tmp_path):
    f = S.scrivi_pdf_vettoriale(tmp_path / 'v.pdf', angolo=30)
    r = E.analizza_pagina(f, 0)
    for nome, atteso in (('camera', 'Camera'), ('bagno', 'Bagno'), ('soggiorno', 'Soggiorno'),
                         ('cabina2', 'Cabina'), ('disimpegno', 'Disimpegno')):
        x, y = S.centro_vett_pt(nome, 30)
        p = [p for p in r.proposte if G.contiene(p.punti, x, y)][0]
        assert p.nome == atteso


def test_etichette_salvate_e_nome_delle_zone(tmp_path):
    f = S.scrivi_pdf_vettoriale(tmp_path / 'v.pdf')
    r = E.analizza_pagina(f, 0)
    pl = PR.Planimetria('v.pdf', 0)
    PR.Progetto(tmp_path, tmp_path / 'lavoro.json').applica_risultato(pl, r)
    copia = PR.Planimetria.from_dict(pl.to_dict())
    assert {e.nome for e in copia.etichette} >= {'Camera', 'Bagno', 'Soggiorno'}
    # zona che comprende camera e bagno: entrambi i nomi
    x0, y0 = S.centro_vett_pt('camera')
    x1, y1 = S.centro_vett_pt('bagno')
    giro = [(x0 - 5, y0 - 30), (x1 + 5, y0 - 30), (x1 + 5, y0 + 5), (x0 - 5, y0 + 5)]
    assert set(copia.nome_per(giro).split(' + ')) == {'Camera', 'Bagno'}
    z = PR.Zona('c1', giro, nome='Camera + Bagno')
    assert PR.Zona.from_dict(z.to_dict()).nome == 'Camera + Bagno'


@pytest.mark.skipif(not O.disponibile(), reason='Tesseract non installato')
def test_ocr_sulla_scansione_anche_in_verticale(tmp_path):
    f = S.scrivi_pdf(tmp_path / 'a.pdf', porte_aperte=True, etichette=True)
    r = E.analizza_pagina(f, 0)
    nomi = {}
    for nome in ('soggiorno', 'camera'):           # CAMERA è scritta in verticale
        x, y = S.centro_pt(nome)
        nomi[nome] = [p.nome for p in r.proposte if G.contiene(p.punti, x, y)][0]
    assert nomi == {'soggiorno': 'Soggiorno', 'camera': 'Camera'}


def test_senza_tesseract_il_programma_funziona(tmp_path, monkeypatch):
    monkeypatch.setattr(O, 'trova_tesseract', lambda: None)
    f = S.scrivi_pdf(tmp_path / 'a.pdf', etichette=True)
    r = E.analizza_pagina(f, 0)
    assert r.proposte and r.stato == E.PRONTA
