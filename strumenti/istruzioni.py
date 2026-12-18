"""Crea 'Istruzioni AreaPlan.pdf' (una pagina A4) da risorse/istruzioni.html.

    python -m strumenti.istruzioni CARTELLA_DI_USCITA
"""
import os
import sys
from pathlib import Path

QUI = Path(__file__).resolve().parent.parent


def crea(uscita: Path) -> tuple[Path, int]:
    os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
    from PySide6.QtCore import QMarginsF, QRectF, QSizeF
    from PySide6.QtGui import QGuiApplication, QPageLayout, QPageSize, QPainter, QPdfWriter, QTextDocument
    app = QGuiApplication.instance() or QGuiApplication([])
    uscita.mkdir(parents=True, exist_ok=True)
    pdf = uscita / 'Istruzioni AreaPlan.pdf'
    w = QPdfWriter(str(pdf))
    w.setTitle('AreaPlan - istruzioni')
    w.setPageLayout(QPageLayout(QPageSize(QPageSize.A4), QPageLayout.Portrait,
                                QMarginsF(15, 12, 15, 12), QPageLayout.Millimeter))
    w.setResolution(300)
    doc = QTextDocument()
    doc.setDocumentMargin(0)
    doc.setHtml((QUI / 'risorse' / 'istruzioni.html').read_text(encoding='utf-8'))
    # impaginazione a 96 punti per pollice (come sullo schermo), poi ingrandita alla risoluzione del PDF
    f = w.resolution() / 96
    r = w.pageLayout().paintRectPixels(w.resolution())
    doc.setPageSize(QSizeF(r.width() / f, r.height() / f))
    pagine = doc.pageCount()
    p = QPainter(w)
    p.scale(f, f)
    for i in range(pagine):
        if i:
            w.newPage()
            p.translate(0, -doc.pageSize().height())
        doc.drawContents(p, QRectF(0, i * doc.pageSize().height(), doc.pageSize().width(), doc.pageSize().height()))
    p.end()
    del app
    return pdf, pagine


if __name__ == '__main__':
    pdf, n = crea(Path(sys.argv[1] if len(sys.argv) > 1 else 'dist'))
    print(f'{pdf.name}: {n} pagina/e')
    sys.exit(0 if n == 1 else 1)
