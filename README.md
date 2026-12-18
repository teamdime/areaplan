# AreaPlan

Programma desktop (Windows) per misurare le superfici delle planimetrie catastali in PDF.
Funziona offline, senza servizi esterni. Interfaccia in italiano (PySide6).

- `motore/`: lettura del PDF, scala dalla quota vettoriale "10 metri", vani con le
  componenti connesse, geometria delle zone, progetto con salvataggio automatico, esportazione
  (Excel, CSV `;`, PDF con annotazioni Polygon). Non dipende dall'interfaccia.
- `interfaccia/`: finestre (scelta della cartella, elaborazione, revisione, zone, esportazione).
- `test/`: test con planimetrie sintetiche (nessun dato personale); `test/confronto.py`
  confronta il motore con le zone misurate a mano (servono i PDF in `campioni/`, non salvati
  nel repository perché contengono dati personali).
- `strumenti/`: planimetria sintetica, icona, istruzioni in PDF, schermate offscreen.

## Uso da sorgente

```
pip install -r requirements.txt
python AreaPlan.py
python -m pytest
```

## Eseguibile Windows

Lo compila GitHub Actions (`.github/workflows/windows.yml`) a ogni push: test, PyInstaller
(`AreaPlan.spec`, un solo file `AreaPlan.exe`), prova automatica dell'eseguibile
(`AreaPlan.exe --autotest CARTELLA`) e istruzioni di una pagina (`Istruzioni AreaPlan.pdf`).
Si scaricano dalla pagina dell'esecuzione, sezione *Artifacts*, archivio `AreaPlan-Windows`
(gli Artifacts scadono dopo 90 giorni). Da `main` l'eseguibile viene anche pubblicato fra le
versioni del repository (*Releases*, `AreaPlan-Windows.zip`), dove resta: la versione è in
`interfaccia/info.py` e in `versione.txt`, e con la stessa versione il file viene sostituito.
