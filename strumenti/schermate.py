"""Apre AreaPlan senza finestre (offscreen), esegue alcuni passi e salva gli screenshot.

Uso: python strumenti/schermate.py CARTELLA_PDF CARTELLA_SCHERMATE [passi...]
I dati di lavoro vanno in una cartella temporanea (non tocca quelli veri).
"""
import os
import sys
import tempfile
from pathlib import Path

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
os.environ.setdefault('AREAPLAN_DATI', tempfile.mkdtemp(prefix='areaplan-dati-'))
RAD = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAD))

from PySide6.QtCore import QTimer, QEventLoop  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from interfaccia.app import crea_app, Finestra  # noqa: E402


def attendi(ms):
    loop = QEventLoop()
    QTimer.singleShot(ms, loop.quit)
    loop.exec()


def scatta(w, percorso, ritardo=300):
    attendi(ritardo)
    w.grab().save(str(percorso))
    print('salvata', percorso)


def main():
    cartella, uscita = Path(sys.argv[1]), Path(sys.argv[2])
    uscita.mkdir(parents=True, exist_ok=True)
    app = crea_app([])
    w = Finestra()
    w.resize(1500, 950)
    w.show()
    w.apri(str(cartella))
    if w._th_min:
        w._th_min.wait(60000)
    scatta(w, uscita / '1_scelta.png', 800)
    w.elabora(w.scelta.selezionate(), automatico=True)
    scatta(w, uscita / '2_revisione.png', 800)
    passi = sys.argv[3:]
    ns = {'w': w, 'r': w.revisione, 'attendi': attendi, 'scatta': scatta, 'uscita': uscita, 'app': app}
    for p in passi:
        exec(Path(p).read_text(encoding='utf-8'), ns)
    w.close()


if __name__ == '__main__':
    main()
