<h1 align="center">GEOinROAD - PRO</h1>

<p align="center">
  <img src="docs/screenshots/presentazione.gif" width="260" alt="Presentazione dell'app: accesso, statistiche del mese, stima">
</p>

> **App non ufficiale, non affiliata a Geoin ROAD né all'azienda. Ognuno usa le proprie credenziali, e i dati restano solo sul proprio telefono.**

## Cos'è, in due parole

**GEOinROAD - PRO** è un'app per telefoni **Android** che rende più comodo il portale **Geoin ROAD**, quello del diario e del calendario dei turni.

- **Entra da sola** nel portale: la password la scrivi una volta sola, poi basta l'**impronta**.
- Ti mostra le **ore del mese**, giorno per giorno, con i colori di **turni, ferie, riposi, malattia e festivi**.
- Ti fa una **stima di quanto prendi** nel mese: indicativa, **non è la busta paga**.
- È **gratuita**, e **i tuoi dati restano sul tuo telefono**: non passano da nessun altro server.

Non sostituisce il portale: lo usa al posto tuo e mette in ordine le informazioni.

## Come si presenta

<p align="center">
  <img src="docs/screenshots/accesso.png" width="190" alt="Schermata di accesso">
  <img src="docs/screenshots/statistiche-mese.png" width="190" alt="Statistiche del mese">
  <img src="docs/screenshots/stima.png" width="190" alt="Stima del mese">
  <img src="docs/screenshots/stima-cifre.png" width="190" alt="Cifre della stima">
</p>

<p align="center"><i>Schermate dell'app con dati di esempio inventati, non di una persona reale.</i></p>

## Per i colleghi: come installarla

### 1. Scarica l'APK

1. Dal telefono apri la pagina [Releases](https://github.com/parifede/geoinroad-pro/releases/latest).
2. Nella versione più recente, sotto **Assets**, tocca il file che finisce con `.apk` (per esempio `geoinroad-pro-v1.4.1.apk`). Lascia stare le versioni segnate **Pre-release**: sono di prova.
3. Aspetta la fine del download (circa 75 MB).

### 2. Consenti l'installazione da origini sconosciute

L'app non viene dal Play Store, quindi Android la blocca la prima volta.

1. Apri il file scaricato, dalla notifica del download o dall'app **File** / **Download**.
2. Se compare l'avviso sulle origini sconosciute, tocca **Impostazioni** e attiva **Consenti da questa fonte** per l'app con cui hai aperto il file (Chrome, File...).
3. Torna indietro e tocca **Installa**.
4. Se Play Protect avvisa che l'app non è riconosciuta, tocca **Altri dettagli** e poi **Installa comunque**.

I nomi delle voci cambiano un po' da telefono a telefono.

### 3. Primo accesso

1. Apri **Geoinroad Pro** e inserisci utente e password del portale Geoin ROAD, le stesse che usi sul sito. Tocca **Salva ed Entra**.
2. Se il telefono ha impronta o PIN, Android ti chiede di confermare: serve a proteggere le credenziali salvate. Da lì in poi te lo chiede a ogni apertura dell'app.
3. Si apre il diario. Il menu rapido è il pulsante in basso a sinistra; da lì apri **Statistiche lavoro**.
4. La prima volta le statistiche si riempiono da sole: prima il mese in corso, poi i mesi passati, uno alla volta. Ci vuole un po', e puoi usare l'app nel frattempo.
5. Facoltativo: in **Statistiche** → scheda **Stima** → **Imposta** puoi inserire paga oraria, ore settimanali da contratto, paga straordinaria e diaria per vedere una stima lorda del mese. Le cifre restano sul telefono. È una stima indicativa, non è la busta paga: la scheda spiega cosa non viene calcolato.

### Aggiornare

- Scarica il nuovo APK dalle Releases e installalo sopra quello vecchio: credenziali e dati restano.
- **Se hai la 1.3.0 o una versione precedente** (anche una pre-release), Android rifiuta l'aggiornamento: quelle versioni erano firmate con un'altra chiave. Disinstalla la vecchia app una volta, installa la nuova e rifai l'accesso. Dalla V1.3.1 in poi gli aggiornamenti si installano sopra senza problemi.

### Uscire

Menu rapido → **Log out**: cancella dal telefono credenziali, statistiche e cifre della stima.

La **segnalazione bug** parte solo se la invii tu su WhatsApp. Contiene dati tecnici (versione dell'app, pagina aperta, stato dello storico) e le ore e i tipi di giornata del periodo che stai guardando. Non contiene mai la password, il tuo nome o il tuo numero dipendente: vengono tolti prima dell'invio.

---

Un'app Android non ufficiale, costruita con Python e Flet, nata per rendere più comodo l'uso quotidiano del portale Geoin ROAD da smartphone.

## Caso Studio

L'idea è nata da un problema molto concreto: il sito Geoin ROAD funzionava, ma per un driver era scomodo da usare ogni giorno. Le informazioni importanti erano sparse tra diario, calendario e rotte assegnate; le statistiche di lavoro richiedevano controlli manuali; alcune azioni frequenti, come ricaricare la pagina, aprire le statistiche o segnalare un problema, non erano immediate da mobile.

L'obiettivo non era riscrivere il portale, ma costruire un wrapper Android leggero intorno al sito esistente:

- accesso automatico con credenziali salvate sul dispositivo;
- WebView a tutto schermo con barra di caricamento superiore rosa;
- menu rapido flottante in basso a sinistra;
- segnalazione bug tramite WhatsApp con report già compilato;
- dashboard locale con ore e giorni lavorati;
- salvataggio locale dei dati per rendere le statistiche più veloci;
- tema e splash coerenti con il brand.

## Problema

Il punto più delicato era il calcolo delle ore lavorate. Il sito espone i dati in più viste, soprattutto diario e calendario, e non sempre mostra una rotta completa per ogni giorno. Inoltre il calendario può mostrare turni futuri già programmati, che non devono essere contati come ore lavorate.

La prima soluzione basata solo sulla pagina corrente non bastava: leggeva bene il giorno visibile, ma non ricostruiva correttamente settimane e mesi.

## Soluzione

La soluzione finale usa una WebView controllata dall'app:

1. L'app effettua il login nel portale.
2. Uno script JavaScript locale legge diario, calendario e righe disponibili dal sito.
3. I dati vengono passati al codice Python tramite bridge.
4. Python normalizza turni, date e durate.
5. I dati vengono salvati in un archivio locale collegato all'account.
6. La dashboard legge prima il database locale, così si apre velocemente.

Per evitare conteggi sbagliati, l'app ignora i giorni futuri rispetto al giorno dello scraping, ma mantiene tutti i giorni precedenti e il giorno corrente. In questo modo un turno pianificato per domani non viene sommato alle ore già lavorate.

## Funzioni Principali

- Login automatico con fallback locale.
- Drawer flottante con ricarica, statistiche lavoro, segnala bug e logout.
- Logout con cancellazione credenziali e dati locali dell'account.
- Statistiche del mese con il tipo di ogni giornata (sigle del portale: S, W, A, F/FA, GF, AA, M, I, corsi, visite, permessi, riposi) e lo storico dei mesi passati scaricato una volta sola.
- Scheda Stima: stima lorda del mese con paga, straordinari e diaria inseriti dall'utente.
- Credenziali nel vault protetto del telefono (impronta o PIN), mai in chiaro.
- Conteggio ore in formato orario reale, non decimale.
- Splash screen con logo animato.
- Tasto back Android: indietro nel portale, dalle statistiche torna al diario.
- Test automatici per scraping, dashboard, credenziali, logout e navigazione.

## Stack Tecnico

- Python
- Flet
- Flutter generato da Flet
- WebView Android
- JavaScript injection controllata
- SQLite locale
- unittest

## Avvio in Sviluppo

Installa le dipendenze Python e avvia l'app in debug Flet:

```powershell
.\.uv-venv\Scripts\flet.exe debug android --device-id emulator-5554 --yes --skip-flutter-doctor --no-rich-output .
```

Esegui i test:

```powershell
.\.uv-venv\Scripts\python.exe -m unittest discover -s tests -v
```

## Distribuzione

L'APK viene costruito e pubblicato automaticamente da GitHub Actions a ogni
tag `v*`, con la `v` minuscola (un tag `V1.3.1` maiuscolo non avvia nulla).
Prima di creare il tag, `APP_VERSION` in `app_config.py` e `version` in
`pyproject.toml` devono avere la stessa versione. Per rilasciare:

```bash
git tag v1.4.0
git push origin v1.4.0
```

Dopo circa 20 minuti l'APK compare nella pagina
[Releases](https://github.com/parifede/geoinroad-pro/releases): basta
condividere il link ai colleghi, che possono scaricarlo e installarlo
direttamente (serve consentire l'installazione da origini sconosciute).
Un tag con suffisso, ad esempio `v1.2.0-rc1`, viene pubblicato come
pre-release di prova.

## Sicurezza e test (versione 1.4.1)

Prima della versione 1.4 l'app è stata controllata seguendo gli standard
ufficiali per le app mobili: **OWASP MASVS v2** (lo standard di verifica
della sicurezza delle app mobili) e **OWASP Mobile Top 10 (2024)** (i dieci
rischi più comuni). A questi si aggiungono due strumenti automatici molto
usati: **Bandit** (analisi del codice Python) e **pip-audit** (vulnerabilità
note nelle librerie).

> La revisione è stata fatta con l'aiuto di un'intelligenza artificiale
> (Claude), sul codice e con test automatici. È seria, ma **non sostituisce
> un audit di un professionista certificato**.

### In breve

| Rischio (OWASP Mobile Top 10) | Cosa fa l'app | Esito |
|---|---|---|
| M1 Uso improprio delle credenziali | Utente e password stanno solo nel vault cifrato di Android (Keystore), mai in chiaro. Chi aggiorna dalla 1.3 viene spostato in automatico e la vecchia copia viene cancellata. | ✅ |
| M2 Catena di fornitura | Librerie bloccate a versioni precise; pip-audit: **0 vulnerabilità note**. Nessuna chiave di firma nel repository né nella sua storia. | ✅ |
| M3 Autenticazione | Con il blocco schermo attivo, all'apertura servono impronta o PIN. Se cambiano le impronte, la chiave si annulla e la password va reinserita. | ✅ |
| M4 Validazione di input e output | Utente e password entrano nello script del portale con una codifica sicura: virgolette o caratteri strani non possono "uscire" dal testo. Query al database solo con parametri. | ✅ corretto in questa revisione |
| M5 Comunicazione | L'app scambia dati solo con il portale `geoinroad.dimetior.com`, sempre in HTTPS. | ✅ |
| M6 Privacy | Nessun server dell'app: i dati restano sul telefono. La segnalazione bug parte solo se la invii tu e non contiene mai password, nome o numero dipendente. | ✅ corretto in questa revisione |
| M7 Protezione del file APK | Nessuna protezione contro chi modifica l'APK (offuscamento, anti-manomissione). Accettato: app non ufficiale, distribuita solo dalle Releases di questo repository. | ⚠️ accettato |
| M8 Configurazione | Backup di Android disattivato: credenziali e dati non finiscono nel cloud. Lo script con le credenziali gira **solo** sulle pagine `https://geoinroad.dimetior.com`, mai su siti esterni aperti da un link. | ✅ corretto in questa revisione |
| M9 Archiviazione dei dati | Al logout si cancellano credenziali, storico, cifre della stima e segnalazioni salvate. | ✅ corretto in questa revisione |
| M10 Crittografia | Cifratura AES-GCM del sistema Android (Keystore), tramite una libreria diffusa; nessuna crittografia "fatta in casa". | ✅ |

### Problemi trovati e corretti in questa revisione

1. **Credenziali su siti esterni.** Lo script di accesso automatico veniva
   inserito in qualsiasi pagina aperta nel diario. Se un link portava fuori
   dal portale, su una pagina con un campo password, le credenziali potevano
   finirci dentro. Ora lo script gira solo sul portale (doppio controllo:
   nell'app e nello script).
2. **Segnalazioni rimaste dopo il logout.** Le segnalazioni bug salvate sul
   telefono (ore e un estratto della pagina) restavano anche dopo il logout.
   Ora vengono cancellate.
3. **Codifica di utente e password.** I valori venivano inseriti nello script
   uno dopo l'altro: un testo particolare in uno poteva disturbare l'altro.
   Ora vengono inseriti in un solo passaggio.
4. **Nome e numero dipendente nella segnalazione bug.** La segnalazione
   conteneva un estratto della pagina del portale (con il nome) e il numero
   dipendente. Ora vengono tolti prima di salvarla o inviarla.

### Ricontrollo per la 1.4.1

Prima della 1.4.1 i controlli sono stati rifatti, con attenzione alle parti
nuove (domande alla pagina del portale, risposte via console, tempi
massimi). Bandit: nessun problema; pip-audit: 0 vulnerabilità note.

5. **Messaggio di errore troppo dettagliato.** Se l'inserimento dello script
   di accesso falliva, il testo dell'errore finiva nella riga di stato (e
   quindi nella segnalazione bug); in alcuni casi quel testo può ripetere lo
   script, con utente e password. Ora si scrive solo il tipo di errore.

### Limiti noti, accettati

- Lo storico delle ore è salvato sul telefono in un database **non cifrato**,
  nella cartella privata dell'app. Non contiene password, ma ore e tipi di
  giornata. La cifratura è prevista per la versione 1.5.
- Alcune cose si possono verificare solo su un telefono vero (impronta,
  aggiornamento, rete assente): si fanno a mano prima di ogni release, con la
  lista qui sotto.

### Test

- **202 test automatici**, che girano a ogni modifica e prima di ogni build.
  Coprono credenziali e migrazione, sigle e ore di ogni tipo di giornata,
  storico, stima, tasto back e controlli di sicurezza. I 3 test "saltati"
  richiedono la build dell'APK e girano solo lì.
- **Prove manuali sul telefono** prima della release: aggiornamento senza
  reinserire la password, impronta all'apertura e annullata, storico completo
  confrontato col portale, app senza rete (lo storico si ferma e poi
  riprende senza perdere mesi), stima, tasto back, segnalazione bug, logout.

Per ripetere i controlli automatici:

```bash
python -m unittest discover -s tests
```

```bash
bandit -r main.py app_config.py app_state.py services views
```

```bash
pip-audit -r requirements.txt
```

## Idee per la 1.5

Rimaste fuori dalla 1.4 di proposito. Nessuna è ancora decisa.

- **Cifratura dello storico delle ore** (da valutare): database cifrato
  (per esempio SQLCipher) con la chiave nel vault di Android, come le
  credenziali. Va gestito il passaggio per chi ha già lo storico.
- **Stima del netto**, come i calcolatori dal RAL: contributi, IRPEF,
  detrazioni, addizionali.
- **Malattia al 70%** nella stima, invece che contata piena.
- **Calendario del portale aperto alla data giusta**, invece di andare
  indietro una settimana alla volta (per il tasto aggiorna sui periodi vecchi).
- **Apertura senza rete, da riprovare**: nella 1.4.1 lo storico riprova da
  solo quando la rete va e viene (provato). Il caso dell'app aperta senza
  rete fin dall'inizio dovrebbe ripartire da solo grazie al controllo di
  ogni minuto, ora corretto; se non riparte, la segnalazione bug mostra cosa
  vede il controllo ("watchdog").
- **Sblocco con impronta facoltativo**: un interruttore per disattivarlo.
  Serve un secondo vault senza impronta; va provato bene sul telefono.
- **Avviso nei report** quando la pagina del portale e i suoi dati non sono
  d'accordo su un giorno recente (per accorgersi se il portale cambia).
- **Controllo nel workflow** che il tag della release coincida con la
  versione dell'app, e che inizi con la `v` minuscola.

## Note

Questo progetto **non è un prodotto ufficiale Geoin ROAD**. È un caso studio pratico su come migliorare l'esperienza mobile di un portale già esistente senza modificarne il backend.

## Licenza

GEOinROAD - PRO è di **parifede** ed è distribuita con la licenza
**[PolyForm Noncommercial 1.0.0](LICENSE.md)**: il codice è pubblico da
leggere, ma non è "open source" e non si può usare per fini commerciali.

In parole semplici:

- ✅ **Puoi** scaricare l'app e il codice, usarli per te, studiarli.
- ✅ **Puoi** fare un fork, migliorarlo e condividere le modifiche, sempre con
  questa stessa licenza e lasciando la riga `Required Notice` del file
  [LICENSE.md](LICENSE.md).
- ❌ **Un'azienda non può** usare l'app o il codice per i propri fini, né
  metterli in un suo prodotto o servizio, né venderli.

**Permesso in più dell'autore.** Chi lavora può usare l'app per controllare le
**proprie** ore, anche durante il lavoro: è un uso personale. Il permesso vale
per la persona, non per l'azienda per cui lavora.

Le librerie usate dall'app (per esempio Flet) restano sotto le loro licenze.
Per usi diversi da questi, chiedi all'autore tramite GitHub.
