import sys
from pathlib import Path

RAD = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAD))
sys.path.insert(0, str(RAD / 'test'))

import shutil  # noqa: E402

from motore import elabora as E, pdf as P  # noqa: E402
from motore.progetto import (Progetto, Planimetria, Zona, Impostazioni, CONFERMATA, DA_CONTROLLARE,  # noqa: E402
                             PRONTA, nuovo_id, zone_per_colore_altrove)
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
    # solo l'ora di modifica cambia (copia, chiavetta): il contenuto è lo stesso
    os.utime(f, (time.time() + 100, time.time() + 100))
    p.aggiorna_elenco({'a.pdf': 1, 'b.pdf': 2})
    assert pl.stato == CONFERMATA and not pl.motivi
    # il contenuto cambia davvero
    S.scrivi_pdf(f, con_scala=False)
    os.utime(f, (time.time() + 300, time.time() + 300))
    p.aggiorna_elenco({'a.pdf': 1, 'b.pdf': 2})
    assert pl.stato == DA_CONTROLLARE and any('cambiato' in m for m in pl.motivi)


def test_file_ora_legale_su_salvataggi_vecchi(tmp_path):
    """Salvataggi senza impronta del contenuto: un'ora esatta di differenza (ora legale
    sulle chiavette FAT) o 2 secondi (arrotondamento FAT) non sono un file cambiato."""
    import os
    cart, p = prepara(tmp_path)
    pl = p.planimetrie[0]
    p.applica_risultato(pl, E.analizza_pagina(cart / 'a.pdf', 0))
    pl.stato, pl.hash = CONFERMATA, ''
    f = cart / 'a.pdf'
    t = f.stat().st_mtime
    for spostamento in (3600, 2, -3600):
        os.utime(f, (t + spostamento, t + spostamento))
        p.aggiorna_elenco({'a.pdf': 1, 'b.pdf': 2})
        assert pl.stato == CONFERMATA, spostamento
        pl.hash = ''
    os.utime(f, (t + 500, t + 500))
    p.aggiorna_elenco({'a.pdf': 1, 'b.pdf': 2})
    assert pl.stato == DA_CONTROLLARE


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


def test_salvataggio_rovinato_usa_la_copia_di_sicurezza(tmp_path):
    cart, p = prepara(tmp_path)
    pl = p.planimetrie[0]
    pl.zone.append(Zona('c1', [(0, 0), (10, 0), (10, 10)]))
    p.salva()
    pl.zone.append(Zona('c2', [(20, 0), (30, 0), (30, 10)]))
    p.salva()                                 # il salvataggio precedente diventa la copia
    assert p.percorso_copia.exists()
    p.percorso.write_text('{rotto', encoding='utf-8')
    q = Progetto.apri(cart, p.percorso)
    assert 'copia di sicurezza' in q.avviso
    assert len(q.trova('a.pdf#0').zone) == 1
    assert (p.percorso.parent / 'p.rovinato.json').exists()
    # rovinati tutti e due: si riparte da capo, ma i file restano per un eventuale recupero
    p.percorso.write_text('rotto', encoding='utf-8')
    p.percorso_copia.write_text('rotto anche lei', encoding='utf-8')
    q = Progetto.apri(cart, p.percorso)
    assert q.planimetrie == [] and 'da capo' in q.avviso
    assert (p.percorso.parent / 'p.bak.rovinato.json').exists()


def test_rielaborare_una_planimetria_confermata(tmp_path):
    cart, p = prepara(tmp_path)
    pl = p.planimetrie[0]
    p.applica_risultato(pl, E.analizza_pagina(cart / 'a.pdf', 0))
    pl.zone.append(Zona('c1', pl.proposte[0].punti))
    pl.stato, pl.motivi = CONFERMATA, []
    # stessa scala: resta confermata con le sue zone
    p.applica_risultato(pl, E.analizza_pagina(cart / 'a.pdf', 0))
    assert pl.stato == CONFERMATA and len(pl.zone) == 1
    # scala diversa: da controllare, con il motivo scritto
    r = E.analizza_pagina(cart / 'a.pdf', 0)
    s = r.scala
    r.scala = P.Scala(s.x1, s.y1, s.x2, s.y1 + (s.y2 - s.y1) * 1.1, s.metri, 'pdf')
    p.applica_risultato(pl, r)
    assert pl.stato == DA_CONTROLLARE and any('scala è diversa' in m for m in pl.motivi)
    # la scala sistemata a mano resta
    pl.scala = P.Scala(s.x1, s.y1, s.x2, s.y2, 5.0, 'manuale')
    pl.stato, pl.motivi = CONFERMATA, []
    p.applica_risultato(pl, E.analizza_pagina(cart / 'a.pdf', 0))
    assert pl.scala.fonte == 'manuale' and pl.scala.metri == 5.0 and pl.stato == CONFERMATA
    # senza zone la rielaborazione riparte da zero
    q = p.trova('b.pdf#0')
    p.applica_risultato(q, E.analizza_pagina(cart / 'b.pdf', 0))
    assert q.stato == PRONTA


def test_lavoro_ritrovato_se_la_cartella_cambia(tmp_path, monkeypatch):
    monkeypatch.setenv('AREAPLAN_DATI', str(tmp_path / 'dati'))
    cart = tmp_path / 'vecchia'
    S.scrivi_pdf(cart / 'a.pdf')
    S.scrivi_pdf(cart / 'b.pdf', pagine=2)
    p = Progetto.apri(cart)
    assert p.nuovo
    p.aggiorna_elenco({'a.pdf': 1, 'b.pdf': 2})
    pl = p.trova('a.pdf#0')
    p.applica_risultato(pl, E.analizza_pagina(cart / 'a.pdf', 0))
    pl.zone.append(Zona('c1', pl.proposte[0].punti))
    p.cartella_export = str(cart.resolve() / 'Misure X')       # assoluta, come nelle versioni vecchie
    p.salva()
    nuova = tmp_path / 'nuova'
    shutil.move(str(cart), str(nuova))
    q = Progetto.apri(nuova)
    assert q.nuovo and not q.planimetrie
    info = Progetto.cerca_lavoro_spostato(nuova, ['a.pdf', 'b.pdf'])
    assert info and not info['esiste'] and info['zone'] == 1 and info['planimetrie'] == 1
    q.riprendi_lavoro(info)
    q.aggiorna_elenco({'a.pdf': 1, 'b.pdf': 2})
    r = q.trova('a.pdf#0')
    assert len(r.zone) == 1 and r.stato == pl.stato and not any('cambiato' in m for m in r.motivi)
    assert q.cartella_esportazione() == nuova.resolve() / 'Misure X'
    q.salva()
    assert not Progetto.apri(nuova).nuovo
    # stessi nomi ma PDF diversi: non è lo stesso lavoro
    altra = tmp_path / 'altra'
    S.scrivi_pdf(altra / 'a.pdf', con_scala=False)
    S.scrivi_pdf(altra / 'b.pdf', con_scala=False)
    assert Progetto.cerca_lavoro_spostato(altra, ['a.pdf', 'b.pdf']) is None


def test_salvataggi_della_versione_1_0_ricevono_l_impronta_del_contenuto(tmp_path):
    """La versione 1.0 non salvava l'impronta del contenuto: alla prima apertura, se il PDF
    non è cambiato, la si aggiunge (serve a ritrovare il lavoro se la cartella si sposta)."""
    cart, p = prepara(tmp_path)
    pl = p.planimetrie[0]
    p.applica_risultato(pl, E.analizza_pagina(cart / 'a.pdf', 0))
    pl.zone.append(Zona('c1', pl.proposte[0].punti))
    pl.stato = CONFERMATA
    pl.hash = ''
    p.salva()
    q = Progetto.apri(cart, tmp_path / 'dati' / 'p.json')
    assert not q.trova('a.pdf#0').hash
    q.aggiorna_elenco({'a.pdf': 1, 'b.pdf': 2})
    r = q.trova('a.pdf#0')
    assert r.hash == P.hash_file(cart / 'a.pdf')
    assert r.stato == CONFERMATA and len(r.zone) == 1 and not r.motivi
    assert not q.trova('b.pdf#0').hash          # mai elaborata: niente da ricordare


def test_colori_usati_nelle_altre_cartelle(tmp_path, monkeypatch):
    monkeypatch.setenv('AREAPLAN_DATI', str(tmp_path / 'dati'))
    for nome, colore in (('uno', 'c1'), ('due', 'c3')):
        p = Progetto(tmp_path / nome)
        p.planimetrie = [Planimetria('a.pdf', 0, stato=PRONTA,
                                     zone=[Zona(colore, [(0, 0), (9, 0), (9, 9)]),
                                           Zona(colore, [(20, 0), (29, 0), (29, 9)])])]
        p.salva()
    p.salva()                                   # con la copia di sicurezza: non va contata due volte
    altrove = zone_per_colore_altrove(escludi=Progetto.percorso_predefinito(tmp_path / 'uno'))
    assert altrove == {'c3': [('due', 2)]}
