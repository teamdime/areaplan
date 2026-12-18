# Agente superfici planimetriche

Prima versione locale per Windows. Apre PDF, calibra la scala con un riferimento noto, propone la superficie del vano selezionato con un click oppure consente di tracciare il contorno, legge le etichette con Tesseract OCR e esporta Excel e CSV.

## Installazione

Richiede Python 3.10 o successivo. Da PowerShell nella cartella `agente_superfici`:

```powershell
py -m venv .venv
.\.venv\Scripts\Activate.ps1
py -m pip install -r requirements.txt
```

L'OCR richiede Tesseract e il modello italiano `ita.traineddata`. Se Tesseract è installato, l'app prova a trovarlo; con **Configura OCR** si possono scegliere l'eseguibile e la cartella `tessdata`. Il modello può stare nella cartella locale `tessdata` accanto al programma: in quel caso l'app lo usa automaticamente.

Avvio:

```powershell
py .\agente_superfici.py
```

## Flusso di lavoro

1. Aprire il PDF e selezionare la pagina.
2. Usa la rotellina del mouse per zoomare attorno al puntatore. Premi **Adatta** per rivedere la pagina intera; trascina con il tasto centrale per spostarti quando sei ingrandito.
3. Premere **Calibra 10 m** e cliccare gli estremi di un riferimento di lunghezza nota. La distanza in metri è modificabile; 10 è il valore iniziale.
4. Eseguire **OCR pagina prima di rilevare i vani**. Le aree riconosciute come testo vengono tolte dalla maschera usata per seguire le pareti, così le scritte dentro vani piccoli non dovrebbero dividerli. Il testo e la destinazione possono essere corretti con doppio clic nella tabella.
5. Per una proposta automatica, premere **Vano da punto** e cliccare all'interno di un vano chiuso. Se la planimetria non permette di isolare il vano, usare **Traccia vano**: cliccare i vertici e chiudere con il tasto destro.
6. Se un contorno ha bisogno di correzioni, selezionare il vano e premere **Modifica vertici**. Trascinare un vertice per spostarlo, cliccare su un lato per aggiungerne uno o usare il tasto destro su un vertice per eliminarlo. La superficie si aggiorna mentre modifichi. Premere **Fine modifica**.
7. Premere **Conferma** dopo aver controllato testo e superficie.
8. Esportare. Il programma crea entrambi i file `.xlsx` e `.csv` con una riga per vano.

Le proposte generate da un punto usano una maschera di collegamento più tollerante per attraversare piccole interruzioni nelle pareti; la superficie viene poi riportata ai pixel liberi del disegno originale. Le aree testuali rilevate dall'OCR vengono escluse dai confini. Aperture ampie o linee interrotte possono comunque unire più ambienti: ogni misura è quindi marcata da verificare fino alla conferma dell'utente.

## Limiti della prima versione

- L'app non deduce da sola tutti i contorni dell'intera planimetria: propone il vano dopo un click al suo interno oppure usa il tracciamento manuale.
- L'OCR dipende dai dati lingua locali. Nessun PDF viene inviato a servizi esterni.
- Le superfici sono misure geometriche dei contorni elaborati e non sostituiscono le superfici catastali ufficiali.
