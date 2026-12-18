"""Registro degli errori imprevisti.

Contiene solo il tipo di errore e le righe di codice coinvolte: niente nomi di file,
testi o dati delle planimetrie (che contengono dati personali)."""
from __future__ import annotations

import datetime
import sys
import traceback

from motore.progetto import cartella_dati


def percorso():
    return cartella_dati() / 'registro_errori.txt'


def errore(contesto: str, exc_info=None):
    try:
        tipo, valore, tb = exc_info or sys.exc_info()
        if tipo is None:
            return
        # solo nome del modulo e riga, mai i valori o il messaggio (può contenere percorsi)
        import os
        pulite = [f'{os.path.basename(f.filename)}:{f.lineno} {f.name}' for f in traceback.extract_tb(tb)]
        testo = (f'[{datetime.datetime.now():%Y-%m-%d %H:%M:%S}] {contesto}: {tipo.__name__}\n'
                 + ''.join(f'    {r}\n' for r in pulite))
        p = percorso()
        vecchio = p.read_text(encoding='utf-8')[-200_000:] if p.exists() else ''
        p.write_text(vecchio + testo, encoding='utf-8')
    except Exception:
        pass
