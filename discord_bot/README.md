# Bot Discord per Renaissance Kingdoms

`.posizione <nome>` risponde con l'ultimo avvistamento registrato da
[RK-Tools](https://www.ryence.de/RK/evaluation/index.php):

```
Data: 2026-12-22
Città: Ravensburg
Principato: Grafschaft von Augsburg
Regno: SRING
```

`.profilo <nome>` mostra il link alla scheda e le statistiche pubblicate dallo
stesso sito: residenza, livello, mestiere, campi, studi e stato. Il link compare
anche quando il sito non ha dati su quel nome; la scheda si apre a chi è
collegato al gioco. "Dati della
città" è la data dell'ultimo caricamento per la città di residenza.

`.mappa` mostra nel canale la mappa dei Regni e il link alla fonte,
[kralstvata.com](https://kralstvata.com/?t=map). `.mappa italia` mostra solo
l'Italia, con i nomi delle città leggibili. Le immagini restano nella cartella
`mappe` e vengono rifatte se hanno più di una settimana.

`.notizie <regno o provincia>` elenca i 10 articoli più recenti del
[giornale dei Regni](https://www.degloriaregni.com/KAP/index.php), per esempio
`.notizie Ducato di Milano`. Basta una parte del nome (`.notizie Milano`), e per
i regni vale anche il nome italiano (`.notizie Francia`). Con un regno mostra le
notizie nazionali; quelle locali stanno sotto le singole province. Se
regno e provincia hanno lo stesso nome, per la seconda si scrive
`.notizie provincia Venezia`. `.notizie` da solo elenca i regni.

`.percorso Milano - La Spezia` calcola i giorni di viaggio via terra tra due
città e mostra quelle attraversate, con le strade e le regole del
[calcolatore di kralstvata.com](https://kralstvata.com/?t=pathfind): due caselle
al giorno, tre con Nobiltà di spada. Vale anche `.percorso da Milano a La Spezia`. Se
i percorsi più brevi sono più di uno, mostra quello che tocca più città. Non
calcola i viaggi in nave.

`.oggetto <nome>` mostra la descrizione di un oggetto con i testi italiani
[pubblicati dal gioco](https://www.renaissancekingdoms.com/FragmentsRAR.php?lan=it).
Se c'è `conoscenza.db`, aggiunge dalla wiki ingredienti, peso e prezzo minimo e
massimo, quando la scheda li riporta: non sono i prezzi correnti del mercato.
Basta una parte del nome; se gli oggetti sono più di uno, li elenca.

`.cibo <caratteristica>` elenca cibi e bevande che aumentano fame (cioè la
sazietà), forza, carisma, intelligenza, felicità o alcol, dal più efficace.

`.mestiere <nome>` elenca gli oggetti prodotti da un artigiano, per esempio
`.mestiere fabbro`. Compaiono solo quelli la cui descrizione nomina l'artigiano.

`.chiedi <domanda>` risponde in italiano su regole e storia del gioco, con i
link alle pagine usate. Un'AI (Google Gemini, piano gratuito) cerca in un
archivio locale con tutte le voci della
[wiki ufficiale](https://wiki.renaissancekingdoms.com), in inglese e francese, e
le schede storiche di `storia.md`. Se l'archivio non contiene la risposta, lo
dice. Può comunque sbagliare: per le cose importanti apri le fonti.

- La chiave si crea su [Google AI Studio](https://aistudio.google.com/apikey) e
  va in `chiave-ai.txt` (o in `GEMINI_API_KEY`). È personale come il token.
- Risponde solo al proprietario del bot: nell'UE il
  [piano gratuito](https://ai.google.dev/gemini-api/terms) non si può offrire ad
  altri utenti. A Google arrivano la domanda e i brani dell'archivio.
- Google limita le richieste giornaliere del piano gratuito.
- `conoscenza.db` non è nel repository, perché la wiki non indica una licenza.
  Si crea o si aggiorna con `aggiorna-archivio.bat`, oppure con
  `python3 raccogli.py`.

Per `.posizione` e `.profilo`, la data dice quanto è recente l'informazione:
RK-Tools conosce solo gli avvistamenti che i suoi utenti hanno caricato. Il bot
non accede al gioco e non usa le credenziali di alcun personaggio.

## Avvio

Serve Python 3.10 o successivo.

1. Nel [portale sviluppatori di Discord](https://discord.com/developers/applications)
   crea un'applicazione. Nella pagina **Bot** attiva **Message Content Intent**
   e genera il token. Il token è una password: non condividerlo e non
   salvarlo nel repository.
2. In **OAuth2 > URL Generator** scegli `bot` e i permessi **View Channels**,
   **Send Messages**, **Embed Links** e **Attach Files**, poi apri il link per invitarlo nel tuo server. Se il
   canale è privato, aggiungi il bot anche ai permessi del canale.
3. Avvia il bot:

   **Windows:** doppio clic su `avvia.bat`. La prima volta installa ciò che
   serve e apre `token.txt` nel Blocco note: incolla il token, salva e chiudi.
   Per cambiarlo, modifica quel file. Risponde nel canale `Test`; se
   non lo trova, elenca i canali e chiede quale usare. La scelta resta in
   `canale.txt`: per cambiare canale, cancella quel file.

   **Linux o macOS**, da questa cartella:

   ```sh
   python3 -m pip install -r requirements.txt
   DISCORD_CHANNEL="Test" DISCORD_TOKEN="il-tuo-token" python3 bot.py
   ```

`DISCORD_CHANNEL` accetta il nome del canale o il suo ID; il bot risponde solo
lì. Il token si legge da `DISCORD_TOKEN` oppure da `token.txt`, che resta sul tuo
computer ed è escluso da Git: chi lo ottiene controlla il bot, quindi non
condividere la cartella con quel file dentro.

Il bot risponde finché il programma resta aperto.

## Test

```sh
python3 -m unittest discover -s tests -t .
```
