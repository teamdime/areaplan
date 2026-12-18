import sys
from pathlib import Path

RAD = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAD))
sys.path.insert(0, str(RAD / 'test'))

from motore import elabora as E  # noqa: E402
from motore.progetto import Progetto, Zona, Impostazioni, CONFERMATA, DA_CONTROLLARE, nuovo_id  # noqa: E402
from strumenti import sintetico as S  # noqa: E402


def prepara(tmp_path):
    cart = tmp_path / 'pdf'
    S.scrivi_pdf(cart / 'a.pdf')
    S.scrivi_pdf(cart / 'b.pdf', pagine=2)
    p = Progetto.apri(cart, tmp_path / 'dati' / 'p.json')
    p.aggiorna_elenco({'a.pdf': 1, 'b.pdf': 2})
    return cart, p


def test_salva_e_riprendi(tmp_path):
    cart, p = prepara(tmp_path)
    assert [pl.chiave for pl in p.planimetrie] == ['a.pdf#0', 'b.pdf#0', 'b.pdf#1']
    pl = p.planimetrie[0]
    p.applica_risultato(pl, E.analizza_pagina(cart / 'a.pdf', 0))
    pl.zone.append(Zona('c1', pl.proposte[0].punti))
    pl.stato = CONFERMATA
    p.ultima = pl.chiave
    p.salva()
    q = Progetto.apri(cart, tmp_path / 'dati' / 'p.json')
    q.aggiorna_elenco({'a.pdf': 1, 'b.pdf': 2})
    r = q.trova('a.pdf#0')
    assert r.stato == CONFERMATA and len(r.zone) == 1
    assert abs(r.zone[0].area_m2(r.pt_per_m) - pl.zone[0].area_m2(pl.pt_per_m)) < 1e-3
    assert q.ultima == 'a.pdf#0'
    assert not q.trova('b.pdf#1').elaborata


def test_file_cambiato_da_controllare(tmp_path):
    import os, time
    cart, p = prepara(tmp_path)
    pl = p.planimetrie[0]
    p.applica_risultato(pl, E.analizza_pagina(cart / 'a.pdf', 0))
    pl.stato = CONFERMATA
    f = cart / 'a.pdf'
    os.utime(f, (time.time() + 100, time.time() + 100))
    p.aggiorna_elenco({'a.pdf': 1, 'b.pdf': 2})
    assert pl.stato == DA_CONTROLLARE and any('cambiato' in m for m in pl.motivi)


def test_annulla_ripeti(tmp_path):
    cart, p = prepara(tmp_path)
    pl = p.planimetrie[0]
    pl.memorizza()
    pl.zone.append(Zona('c1', [(0, 0), (10, 0), (10, 10)]))
    pl.memorizza()
    pl.zone[0].colore = 'c2'
    assert pl.annulla() and pl.zone[0].colore == 'c1'
    assert pl.annulla() and pl.zone == []
    assert not pl.annulla()
    assert pl.ripeti() and len(pl.zone) == 1
    assert pl.ripeti() and pl.zone[0].colore == 'c2'


def test_salvataggio_rovinato_non_blocca(tmp_path):
    f = tmp_path / 'p.json'
    f.write_text('{rotto', encoding='utf-8')
    p = Progetto.apri(tmp_path, f)
    assert p.planimetrie == []
    assert (tmp_path / 'p.rovinato.json').exists()


def test_impostazioni_colori(tmp_path):
    imp = Impostazioni(tmp_path / 'imp.json')
    assert [c.hex for c in imp.colori] == ['#FFAD5B', '#FF0000', '#7B7BC0', '#32CD32',
                                           '#7FFFD4', '#FFC0CB', '#FFD700', '#A52A00']
    imp.colori[0].nome = 'Abitazione'
    c = imp.nuovo_colore('Prova', '#123456')
    imp.salva()
    imp2 = Impostazioni(tmp_path / 'imp.json')
    assert imp2.colori[0].nome == 'Abitazione' and imp2.colore(c.id).hex == '#123456'


def test_formato_id():
    i = nuovo_id()
    assert [len(x) for x in i.split('-')] == [8, 4, 4, 16]
