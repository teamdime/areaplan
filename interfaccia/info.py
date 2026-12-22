"""Versione del programma e dati della compilazione."""
from __future__ import annotations

import sys
from pathlib import Path

VERSIONE = '1.3.0'


def cartella_risorse() -> Path:
    return Path(getattr(sys, '_MEIPASS', Path(__file__).resolve().parent.parent)) / 'risorse'


def compilazione() -> str:
    """Data e codice della compilazione: il file lo scrive GitHub Actions prima di creare l'exe."""
    try:
        return (cartella_risorse() / 'compilazione.txt').read_text(encoding='utf-8-sig').strip()
    except OSError:
        return ''


def descrizione() -> str:
    c = compilazione()
    return f'AreaPlan versione {VERSIONE}' + (f', compilata il {c}' if c else '')
