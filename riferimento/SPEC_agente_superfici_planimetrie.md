# Agente per la misurazione delle planimetrie catastali

## Obiettivo

Elaborare una planimetria catastale in PDF, riconoscere la destinazione riportata nei vani, calcolare la superficie di ciascun vano e preparare un riepilogo esportabile in Excel e CSV.

## Flusso previsto

1. L'utente apre un PDF e seleziona la pagina da elaborare.
2. L'app mostra la planimetria e consente di impostare la scala cliccando gli estremi di un riferimento noto di 10 m. L'app mostra la distanza rilevata in pixel e chiede conferma prima di calcolare.
3. Il sistema propone i contorni dei vani e legge le etichette con OCR. Associa ogni testo al vano che lo contiene, mostrando il testo riconosciuto e un indicatore di affidabilità.
4. L'utente corregge le destinazioni OCR e i contorni dei vani prima di confermare le misure.
5. L'app calcola l'area in m² a partire dai contorni e dalla scala impostata, quindi esporta i risultati.

## File di uscita

- Excel `.xlsx` e CSV `.csv`.
- Una riga per vano, con almeno: pagina, identificativo, destinazione OCR, testo originale, superficie in m², stato della revisione e affidabilità del riconoscimento.
- Opzionale: una copia annotata della planimetria con contorni, identificativi e superfici.

## Principi di elaborazione

- Elaborazione locale sul PC, senza invio della planimetria a servizi esterni.
- La scala è registrata insieme alle misure per rendere il calcolo verificabile.
- I vani o le etichette con bassa affidabilità sono evidenziati per la revisione.
- La misura è basata sul contorno effettivamente tracciato o confermato dall'utente; il riconoscimento automatico non viene considerato affidabile finché non è verificato su planimetrie di esempio.

## Dati necessari per la prima versione

Il campione ricevuto consente di impostare la prima versione per PDF A4 con disegno raster, testi scansionati e tacche di riferimento. Se vengono usati altri modelli (vettoriali, ruotati o con scansioni di qualità diversa), sarà utile aggiungere un campione anonimizzato per verificare OCR e segmentazione.

## Riscontro sul campione ricevuto

- Il campione ha una pagina A4 e la planimetria è un'immagine raster monocromatica incorporata nel PDF; il testo estraibile riguarda soprattutto i metadati e non fornisce le etichette dei vani.
- La pagina riporta la scala 1:200 e mostra tacche lungo il bordo. La calibrazione resta interattiva: l'utente seleziona due estremi di un riferimento noto, impostato inizialmente a 10 m.
- Il disegno presenta alcune etichette leggibili (ad esempio locali indicati come W.C.) ma non tutte le aree hanno una destinazione testuale. Il sistema deve consentire la correzione manuale dell'OCR e la compilazione della destinazione quando manca.
- Per questa tipologia, il flusso iniziale propone una regione chiusa dopo un click all'interno del vano e consente di tracciare il contorno a mano se le pareti o le aperture impediscono la segmentazione.
- Tesseract è disponibile come eseguibile nel PC, ma al momento non risultano installati i modelli lingua. L'app richiede i dati locali italiano e inglese per attivare l'OCR.

## Decisioni provvisorie

- Applicazione desktop autonoma per Windows.
- Elaborazione di PDF sia digitali sia acquisiti da scansione.
- Suggerimenti automatici per singolo vano, con revisione manuale prima dell'esportazione.
- Esportazione sia Excel sia CSV.
