"""Lavori in sottofondo: miniature ed elaborazione in blocco."""
from __future__ import annotations

import traceback
from pathlib import Path

from PySide6.QtCore import QThread, Signal

from motore import elabora as E, pdf as P
from . import registro


class Miniature(QThread):
    pronta = Signal(str, int, object)        # file, pagina, PIL.Image
    pagine = Signal(str, int)                # file, numero pagine (o -1 se illeggibile)

    def __init__(self, cartella, files, dpi=28, parent=None):
        super().__init__(parent)
        self.cartella, self.files, self.dpi = Path(cartella), list(files), dpi
        self._stop = False

    def ferma(self):
        self._stop = True

    def run(self):
        for f in self.files:
            if self._stop:
                return
            try:
                n = P.numero_pagine(self.cartella / f)
            except Exception:
                self.pagine.emit(f, -1)
                continue
            self.pagine.emit(f, n)
            for i in range(n):
                if self._stop:
                    return
                try:
                    self.pronta.emit(f, i, P.immagine_pagina(self.cartella / f, i, dpi=self.dpi))
                except Exception:
                    registro.errore('miniatura')


class Elaborazione(QThread):
    """Elabora le planimetrie una per una; un errore non ferma le altre."""
    avanzamento = Signal(int, int, str)              # fatte, totale, nome
    risultato = Signal(str, object)                  # chiave, Risultato
    errore = Signal(str, str)                        # chiave, messaggio per l'utente
    finito = Signal(bool)                            # True se interrotto

    def __init__(self, lavori, parent=None):
        """lavori: lista di (chiave, percorso, pagina, nome)."""
        super().__init__(parent)
        self.lavori = lavori
        self._stop = False

    def ferma(self):
        self._stop = True

    def run(self):
        tot = len(self.lavori)
        for k, (chiave, percorso, pagina, nome) in enumerate(self.lavori):
            if self._stop:
                self.finito.emit(True)
                return
            self.avanzamento.emit(k, tot, nome)
            try:
                r = E.analizza_pagina(percorso, pagina)
                self.risultato.emit(chiave, r)
            except P.ErrorePDF as e:
                self.errore.emit(chiave, str(e))
            except MemoryError:
                self.errore.emit(chiave, 'Memoria insufficiente per questa planimetria')
            except Exception:
                registro.errore('elaborazione')
                self.errore.emit(chiave, 'Errore imprevisto durante l\'analisi (dettagli nel registro errori)')
        self.avanzamento.emit(tot, tot, '')
        self.finito.emit(False)
