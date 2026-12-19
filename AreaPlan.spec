import os
import sys
# Compilazione:  pyinstaller AreaPlan.spec  ->  dist/AreaPlan.exe (un solo file)
from PyInstaller.utils.hooks import collect_data_files

dati = [('risorse/areaplan.png', 'risorse'), ('risorse/istruzioni.html', 'risorse')]
if os.path.exists('risorse/compilazione.txt'):          # data e codice, scritti da GitHub Actions
    dati.append(('risorse/compilazione.txt', 'risorse'))
dati += collect_data_files('pdfminer')
# Tesseract (OCR delle destinazioni) con il solo italiano, preparato da GitHub Actions
if os.path.isdir('tesseract_win'):
    dati.append(('tesseract_win', 'tesseract'))

a = Analysis(
    ['AreaPlan.py'],
    pathex=['.'],
    datas=dati,
    hiddenimports=['autotest', 'strumenti.sintetico'],
    excludes=['tkinter', 'matplotlib', 'IPython', 'pytest', 'scipy', 'pandas',
              'PySide6.QtNetwork', 'PySide6.QtQml', 'PySide6.QtQuick', 'PySide6.QtSql',
              'PySide6.QtTest', 'PySide6.QtXml', 'PySide6.QtOpenGL', 'PySide6.QtDBus'],
    noarchive=False,
)
pyz = PYZ(a.pure)
# Finestrella "Avvio in corso" mentre l'eseguibile si scompatta (solo Windows).
if sys.platform == 'win32':
    splash = Splash('risorse/avvio.png', binaries=a.binaries, datas=a.datas, always_on_top=False)
    extra = [splash, splash.binaries]
else:
    extra = []
exe = EXE(
    pyz, a.scripts, a.binaries, a.datas, *extra,
    name='AreaPlan',
    console=False,
    icon='risorse/areaplan.ico',
    upx=False,
    version='versione.txt',
)
