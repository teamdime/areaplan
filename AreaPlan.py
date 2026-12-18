"""AreaPlan: misura delle superfici delle planimetrie catastali.

Avvio:  python AreaPlan.py
Prova automatica senza finestre (usata dalla compilazione su Windows):
        AreaPlan.exe --autotest CARTELLA_DI_LAVORO
"""
import sys
import os


def _autotest(cartella):
    """Crea una planimetria di prova, la elabora, assegna zone ed esporta. Codice 0 se tutto va."""
    os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
    from pathlib import Path
    from autotest import esegui
    return esegui(Path(cartella))


if __name__ == '__main__':
    if len(sys.argv) >= 3 and sys.argv[1] == '--autotest':
        sys.exit(_autotest(sys.argv[2]))
    from interfaccia.app import main
    sys.exit(main())
