"""Prova automatica dell'eseguibile, senza finestre visibili.

    AreaPlan.exe --autotest CARTELLA

Crea in CARTELLA due planimetrie finte (nessun dato personale), le elabora con
l'interfaccia vera, colora le stanze, unisce, esporta in tutti i formati e
controlla i file. Scrive l'esito in CARTELLA/autotest_esito.txt.
Codice di uscita 0 = tutto bene.
"""
from __future__ import annotations

import os
import platform
import sys
import traceback
from pathlib import Path


def esegui(cartella: Path) -> int:
    cartella = Path(cartella)
    cartella.mkdir(parents=True, exist_ok=True)
    esito = cartella / 'autotest_esito.txt'
    righe = []

    def log(t):
        righe.append(str(t))
        esito.write_text('\n'.join(righe) + '\n', encoding='utf-8')

    try:
        os.environ['AREAPLAN_DATI'] = str(cartella / 'dati')
        os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
        log(f'Sistema: {platform.platform()}  Python {platform.python_version()}  '
            f'eseguibile={getattr(sys, "frozen", False)}')
        from PySide6.QtCore import QPointF, Qt, qVersion
        log(f'Qt {qVersion()}')
        from strumenti import sintetico as S
        from motore import geometria as G
        from motore.progetto import Impostazioni
        from interfaccia.app import crea_app, Finestra, chiudi_avvio
        chiudi_avvio()
        from interfaccia.esportazione import FinestraEsporta

        pdfs = cartella / 'planimetrie'
        S.scrivi_pdf(pdfs / 'prova_A.pdf')
        S.scrivi_pdf(pdfs / 'prova_B.pdf', pagine=2)
        (pdfs / 'rotto.pdf').write_bytes(b'%PDF-1.4 rotto')
        # destinazioni con l'OCR: nell'eseguibile Tesseract deve esserci (è incluso)
        from motore import elabora as E, ocr as O
        log(f'Tesseract: {O.trova_tesseract()}  disponibile={O.disponibile()}')
        if getattr(sys, 'frozen', False) or O.disponibile():
            assert O.disponibile(), 'Tesseract (OCR) non trovato'
            f = S.scrivi_pdf(cartella / 'ocr' / 'ocr.pdf', porte_aperte=True, etichette=True)
            nomi = sorted({p.nome for p in E.analizza_pagina(f, 0).proposte if p.nome})
            log(f'Destinazioni lette: {nomi}')
            assert 'Soggiorno' in nomi and 'Camera' in nomi, nomi
        app = crea_app([])
        w = Finestra(Impostazioni(cartella / 'dati' / 'imp.json'))
        w.show()
        w.apri(str(pdfs))
        if w._th_min:
            w._th_min.wait(60000)
        w.elabora(w.scelta.selezionate(), automatico=True)
        stati = {pl.chiave: pl.stato for pl in w.progetto.planimetrie}
        log(f'Stati dopo l\'elaborazione: {stati}')
        assert stati['rotto.pdf#0'] == 'Errore'
        assert all(v == 'Pronta' for k, v in stati.items() if k != 'rotto.pdf#0'), stati
        r = w.revisione
        ppm = r.pl.pt_per_m
        assert P_ok(r.pl.scala.rapporto), r.pl.scala.rapporto
        r.colore = 'c1'
        for nome in ('soggiorno', 'camera', 'bagno'):
            r._clic(QPointF(*S.centro_pt(nome)), Qt.NoModifier)
        r.colore = 'c4'
        r._clic(QPointF(*S.centro_pt('scala')), Qt.NoModifier)
        aree = {nome: G.area_m2(G.a_geometria(z.punti).exterior.coords[:-1], ppm) for nome, z in
                zip(('soggiorno', 'camera', 'bagno', 'scala'), r.pl.zone)}
        log('Superfici trovate: ' + ', '.join(f'{k} {v:.2f} m² (atteso {S.area_attesa(k):.2f})'
                                               for k, v in aree.items()))
        for k, v in aree.items():
            assert abs(v / S.area_attesa(k) - 1) < 0.06, k
        r.selezione = [r.pl.zone[0].id, r.pl.zone[1].id]
        r.unisci()
        assert len(r.pl.zone) == 3
        r._conferma(True)
        r.selezione = [r.pl.zone[0].id]
        r.cancella()
        assert len(r.pl.zone) == 3, 'una planimetria confermata non deve cambiare'
        d = FinestraEsporta(w.progetto, w.imp, w)
        d.e_cart.setText(str(cartella / 'uscita'))
        for unico in (False, True):
            d.r_unico.setChecked(unico)
            d.aggiorna()
            creati, errori = d.esporta(conferma=False)
            log(f'Esportazione (file unico={unico}): {[p.name for p in creati]} errori={errori}')
            assert creati and not errori
        csv = (cartella / 'uscita' / 'prova_A_superfici_colori.csv').read_bytes()
        assert csv.startswith(b'"pagina";"superficie"') and b'\r\n' in csv
        import pikepdf
        with pikepdf.open(cartella / 'uscita' / 'prova_A_MISURATA.pdf') as q:
            tipi = [str(a.Subtype) for a in q.pages[0].obj.Annots]
        assert tipi.count('/Polygon') == 3 and tipi.count('/FreeText') == 3, tipi
        from openpyxl import load_workbook
        assert load_workbook(cartella / 'uscita' / 'AreaPlan_superfici.xlsx').sheetnames == \
            ['Dettaglio zone', 'Totali per colore']
        w.grab().save(str(cartella / 'autotest_schermata.png'))
        w.close()
        # istruzioni dentro l'eseguibile e versione
        from PySide6.QtWidgets import QTextBrowser
        from interfaccia.app import FinestraIstruzioni
        from interfaccia import info
        ist = FinestraIstruzioni()
        assert 'Riapri' in ist.findChild(QTextBrowser).toPlainText(), 'istruzioni mancanti'
        ist.close()
        log(info.descrizione())
        # ripresa del lavoro
        w2 = Finestra(Impostazioni(cartella / 'dati' / 'imp.json'))
        w2.riprendi()
        assert w2.progetto.trova('prova_A.pdf#0').stato == 'Confermata'
        w2.close()
        app.processEvents()
        log('ESITO: OK')
        return 0
    except BaseException:
        log('ESITO: ERRORE')
        log(traceback.format_exc())
        return 1


def P_ok(rapporto):
    return abs(rapporto - 200) < 1


if __name__ == '__main__':
    sys.exit(esegui(Path(sys.argv[1] if len(sys.argv) > 1 else 'autotest')))
