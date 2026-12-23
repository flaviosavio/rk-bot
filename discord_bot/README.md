# Bot Discord: posizione dei personaggi

`!posizione <nome>` risponde con l'ultimo avvistamento registrato da
[RK-Tools](https://www.ryence.de/RK/evaluation/index.php):

```
Data: 2026-12-22
Città: Ravensburg
Principato: Grafschaft von Augsburg
Regno: SRING
```

La data dice quanto è recente l'informazione: il sito conosce solo gli
avvistamenti che i suoi utenti hanno caricato. Il bot non accede al gioco e
non usa le credenziali di alcun personaggio.

## Avvio

Serve Python 3.10 o successivo.

1. Nel [portale sviluppatori di Discord](https://discord.com/developers/applications)
   crea un'applicazione. Nella pagina **Bot** attiva **Message Content Intent**
   e genera il token. Il token è una password: non condividerlo e non
   salvarlo nel repository.
2. In **OAuth2 > URL Generator** scegli `bot` e i permessi **View Channels** e
   **Send Messages**, poi apri il link per invitarlo nel tuo server. Se il
   canale è privato, aggiungi il bot anche ai permessi del canale.
3. In Discord attiva **Impostazioni > Avanzate > Modalità sviluppatore**, poi
   clic destro sul canale e **Copia ID canale**. Il bot risponde solo lì.
4. Da questa cartella:

   Windows (PowerShell):

   ```powershell
   py -m pip install -r requirements.txt
   $env:DISCORD_TOKEN = "il-tuo-token"
   $env:DISCORD_CHANNEL_ID = "id-del-canale"
   py bot.py
   ```

   Linux o macOS:

   ```sh
   python3 -m pip install -r requirements.txt
   DISCORD_TOKEN="il-tuo-token" DISCORD_CHANNEL_ID="id-del-canale" python3 bot.py
   ```

Il bot risponde finché il programma resta aperto.

## Test

```sh
python3 -m unittest discover -s tests -t .
```
