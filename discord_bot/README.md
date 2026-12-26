# Bot Discord per Renaissance Kingdoms

`.posizione <nome>` risponde con l'ultimo avvistamento registrato da
[RK-Tools](https://www.ryence.de/RK/evaluation/index.php):

```
Data: 2026-12-22
Città: Ravensburg
Principato: Grafschaft von Augsburg
Regno: SRING
```

`.posizione <nome> <numero>` elenca gli ultimi avvistamenti, uno per riga con
data, città e provincia: `.posizione Frastornata 50` mostra i 50 più recenti. Il
sito ne conserva al massimo 200 per personaggio.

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
