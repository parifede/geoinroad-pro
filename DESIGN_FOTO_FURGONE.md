# Design: "Foto furgone"

Stato: **proposta**, aggiornata con le tue risposte del 14/12 (vedi F).
Nessun codice dell'app è stato scritto o modificato.
Versione di partenza: GEOinROAD - PRO 1.4.1 (Flet 0.84.0, Python 3.12).
Data: 14/12/2026.

**In breve**

- Si può fare quasi tutto.
- La parte più solida: fotocamera, sagoma, archivio privato, impostazioni e
  condivisione delle 8 foto.
- Due parti vanno provate prima sul telefono:
  - l'invio diretto alla chat dell'ufficio (il trucco "jid" di WhatsApp);
  - la lettura della targa con OpenCV, che funziona ma fa crescere l'APK e
    sbaglia con foto storte, sporche o al buio.
- Proposta: prima una versione senza targa automatica e con la condivisione
  normale, poi le parti "difficili", una alla volta e solo dopo una prova.

Come ho verificato: i pacchetti esatti che usa l'app li ho scaricati e letti
(`flet` 0.84.0, `flet-camera` 0.84.0, `flet-permission-handler` 0.84.0, il
modello di build Android di Flet 0.84.0, `serious_python` 0.9.11, le ruote
Android di OpenCV e numpy). Ho anche misurato l'APK 1.4.1 pubblicato. Le
fonti web sono citate punto per punto. Dove una cosa non è verificata, lo
scrivo.

---

## A. Fattibilità punto per punto

| # | Punto | Esito |
|---|---|---|
| 1 | Swipe a sinistra → fotocamera | 🟡 fattibile con limiti |
| 1b | Fotocamera dentro l'app + tasto archivio | 🟢 fattibile |
| 2 | 8 foto con sagoma del furgone | 🟢 fattibile |
| 3 | Foto solo nella cartella privata, archivio, cancellazione dopo X giorni | 🟢 fattibile |
| 4 | Targa letta con OpenCV, senza IA | 🟡 fattibile con limiti |
| 5 | Elenco targhe costruito dall'app | 🟢 fattibile |
| 6 | ✅ → WhatsApp sulla chat dell'ufficio con le 8 foto | 🟡 fattibile con limiti (con ripiego sicuro) |
| 7 | Sezione Impostazioni | 🟢 fattibile |

### 1. Swipe verso sinistra → fotocamera — 🟡 con limiti

- **Cosa c'è in Flet 0.84 (verificato nel pacchetto):** `ft.GestureDetector`
  ha `on_horizontal_drag_end` (con la velocità del gesto) e c'è anche
  `ft.PageView` (pagine che si scorrono di lato).
- **Il limite:** la schermata principale è il **diario**, cioè il portale
  dentro una WebView. La WebView è una "vista nativa" di Android. I gesti che
  partono sopra la pagina li riceve la pagina del portale, non Flutter, e il
  portale ha già lo scorrimento suo.
  - Un rilevatore di gesti messo "sopra" tutta la WebView o non riceve lo
    swipe o ruba lo scorrimento al portale.
- **Soluzione proposta:**
  - **striscia sul bordo destro**: una fascia trasparente di circa 20 px, in
    un `Stack` sopra la WebView. Lo swipe che parte dal bordo apre la
    fotocamera, come il "torna indietro" di Android ma al contrario;
  - **più un tasto** nel menu rapido (quello in basso che c'è già) e nella
    dashboard, per chi non trova il gesto.
  - Sulla dashboard (che è tutta Flutter) lo swipe funziona ovunque.
- **Da verificare sul telefono (prova 1):** che la striscia non interferisca
  con il gesto "indietro" di Android quando è attiva la navigazione a gesti,
  che usa proprio i bordi dello schermo. Se interferisce, si tiene solo il
  tasto.

### 1b / 2. Fotocamera e sagoma — 🟢 fattibile

- **Pacchetto:** `flet-camera` 0.84.0 esiste, con la stessa versione di Flet
  che usiamo (letto il codice):
  - controllo `Camera` per Android, iOS e web;
  - `initialize(...)`, `take_picture()` che **restituisce i byte del JPEG**,
    flash, zoom e messa a fuoco;
  - si basa sul plugin ufficiale Flutter `camera` ^0.11.3.
  - Fonti: https://pypi.org/project/flet-camera/0.84.0/ ,
    https://raw.githubusercontent.com/flet-dev/flet/v0.84.0/sdk/python/packages/flet-camera/src/flet_camera/camera.py
- **Sagoma sopra l'anteprima:** `Camera.content` è "un controllo da
  sovrapporre all'anteprima" (dalla documentazione del pacchetto). Ci va la
  sagoma del furgone con gli 8 punti, il tasto di scatto e il tasto archivio.
- **Permessi:**
  - in `pyproject.toml` basta `[tool.flet] permissions = ["camera"]`: la build
    di Flet 0.84 aggiunge `android.permission.CAMERA` (letto nel codice di
    `flet build`);
  - **attenzione:** `initialize()` ha `enable_audio=True` di default, che
    chiederebbe anche il microfono. Va passato `enable_audio=False`.
- **Risoluzione:** consiglio `VERY_HIGH` (1080p), che basta e avanza per
  WhatsApp e per leggere la targa. `MAX` darebbe foto da 3-5 MB l'una, che
  pesano su memoria, disco e tempi di lettura.
- **Problemi noti:** nessun bug di `flet-camera` su Android trovato nelle
  issue.

### 3. Cartella privata, archivio, cancellazione — 🟢 fattibile

- **Dove salvare:** `StoragePaths.get_application_support_directory()`, che
  su Android è la cartella privata `files/` dell'app.
  - Non va usata `get_application_documents_directory()`, che finisce in
    `app_flutter/`.
  - La cartella `files/` è proprio quella che il modello di build di Flet 0.84
    rende condivisibile (vedi punto 6).
- **Mai in galleria:** non si scrive mai nella galleria (MediaStore) e non
  serve nessun permesso "foto/archivio".
  - **Un dettaglio:** il plugin `camera` scrive prima una copia temporanea
    nella cache dell'app (`getCacheDir()`, privata anche lei). Dopo aver
    salvato i byte, l'app cancella quella copia.
- **Backup:** il backup di Android è già disattivato (sicurezza 1.4), quindi
  le foto non finiscono nel cloud di Google.
- **Cancellazione dopo X giorni:** si controlla all'apertura dell'app e dopo
  ogni nuovo giro di foto. Si cancellano cartella e righe del database più
  vecchie di X giorni. È semplice Python, nessun rischio.
  - **Deciso:** X = **365 giorni** di partenza, modificabile.
- **Foto vecchie rimpicciolite (deciso):**
  - un anno di foto a qualità piena sarebbe ~2-3 GB;
  - dopo 30 giorni ogni foto viene ricompressa più piccola (~1280 px, qualità
    JPEG ~75), e così l'anno intero sta in ~0,5-1 GB;
  - la foto rimpicciolita **resta nell'archivio**: si vede, si rimanda su
    WhatsApp e si può salvare altrove (Drive, email…) con la condivisione
    normale;
  - si fa in sottofondo, poche foto alla volta.

### 4. Targa con OpenCV, senza IA — 🟡 con limiti

- **OpenCV sul telefono:** esiste. pypi.flet.dev (l'indice dei pacchetti
  mobili di Flet) ha le ruote Android per Python 3.12, cioè quello di Flet
  0.84:
  - `opencv-python-headless` 5.0.0.93: **14,4 MB** compressa, 35,5 MB
    scompattata;
  - `numpy` 2.5.4: **7,1 MB** compressa (ci sono anche 1.26.4, 2.2.2, 2.4.6).
  - Ho scaricato e misurato le ruote arm64.
  - Fonti: https://pypi.flet.dev/opencv-python-headless/ ,
    https://pypi.flet.dev/numpy/
- **Problemi noti di OpenCV con Flet:**
  - flet-dev/flet#4850 ("missing configuration file config.py"), risolto con
    `[tool.flet.compile] packages = false`;
  - flet-dev/flet#5117: un maintainer dice che "dovrebbe funzionare bene nelle
    ultime versioni".
  - Da verificare con la prova 3.
- **Metodo (classico, senza modelli addestrati):**
  1. Foto ridotta a ~1000 px di larghezza, in grigio, filtro che conserva i
     bordi.
  2. **Trova i rettangoli** con le proporzioni della targa italiana:
     - **posteriore 520×110 mm** (rapporto ~4,7);
     - **anteriore 360×110 mm** (rapporto ~3,3);
     - posteriore su due righe 297×214 mm: **non serve**, i vostri furgoni
       hanno tutti la targa su una riga.
     - Fonte: DPR 495/1992 art. 258,
       https://wiki.dirittopratico.it/Art._258_DPR_495-1992
  3. Raddrizza la targa (prospettiva), toglie le bande blu ai lati e separa i
     7 caratteri.
  4. **Template matching** (`cv2.matchTemplate`) di ogni carattere contro un
     modello di lettere e numeri.
  5. **Controllo del formato** AA123AA. Le lettere I, O, Q e U nelle targhe
     italiane non si usano, quindi un "O" letto al posto di "0" si corregge
     da solo a seconda della posizione.
  6. **Voto tra le 8 foto:** vale la lettura che esce uguale in almeno 2 foto
     (in pratica davanti e dietro, più eventuali angoli). Se non c'è accordo,
     il campo resta vuoto e si scrive a mano.
- **Progetti esistenti con lo stesso metodo** (da cui prendere idee, non
  codice da copiare senza guardare la licenza):
  - **ikajdan/license-plate-recognition** (MIT): contorni con filtro sulle
    proporzioni, raddrizzamento, template matching su caratteri generati da un
    font. https://github.com/ikajdan/license-plate-recognition
  - **AliHanBtmz/lisance_plate_recognition** (senza licenza, quindi solo da
    leggere): Canny, filtro sulle proporzioni, `matchTemplate`, "senza machine
    learning". https://github.com/AliHanBtmz/lisance_plate_recognition
  - **GatePlateReader** (MIT): modelli dei caratteri fatti come "media" di
    esempi veri, utile per costruire i nostri.
    https://github.com/Jonathan-Balulu-Christiansen/GatePlateReader
  - **Scartati perché usano IA:**
    - OpenALPR (Tesseract, AGPL);
    - il progetto "OpenCV_3_License_Plate_Recognition" (kNN);
    - wzh191920 (SVM).
- **Il limite vero sono i modelli dei caratteri.** Il nome ufficiale del font
  delle targhe italiane **non l'ho trovato** (il regolamento lo definisce con
  figure che non sono riuscito a consultare).
- **Senza mandarmi foto dei furgoni (deciso).** Le foto vere restano sul tuo
  telefono. I modelli si costruiscono così:
  1. una prima serie da **immagini di targhe italiane generate al computer**
     (per esempio con foolmarks/license_plate_generator, che disegna targhe in
     stile italiano) e da foto di targhe di pubblico dominio;
  2. sul telefono l'app **migliora i modelli da sola** con le targhe che
     confermi: ogni carattere di una targa confermata diventa un esempio in
     più. È solo una media di immagini, non intelligenza artificiale, e resta
     tutto sul telefono.
  - La prova sulle foto vere la fai tu, con l'APK di prova (prova 3): lo
    schermo mostra solo cosa ha letto, e niente esce dal telefono.
- **Quanto ci si può aspettare, onestamente:**
  - con targa dritta, pulita e alla luce del giorno: buono;
  - di sera, con fango, riflessi o foto d'angolo: spesso nessuna lettura.
  - Per questo il campo a mano c'è sempre, e la regola "2 foto uguali" evita
    letture sbagliate date per buone.
- **Velocità:** stima da verificare con la prova 3. Con le foto ridotte a
  ~1000 px direi frazioni di secondo per foto su un telefono economico, quindi
  pochi secondi per 8 foto. Si fa in sottofondo, mentre lo schermo mostra
  "Leggo la targa…", senza bloccare l'app.

### 5. Elenco targhe — 🟢 fattibile

È una tabella nel database che c'è già, per account (vedi D).

- **Targa nuova:** se la lettura (o il campo a mano) dà una targa che non è
  nell'elenco, l'app chiede "Targa nuova: XX000XX, confermi?".
- **Targa già nota:** viene proposta subito.
- **Cancellazione:** dalle Impostazioni si cancella una targa con uno swipe o
  il cestino.
- **Ordine:** le targhe usate per ultime stanno in cima.

### 6. ✅ → WhatsApp sulla chat dell'ufficio — 🟡 con limiti, ripiego sicuro

Ci sono tre livelli, dal più comodo al più sicuro.

**Livello A — diretto alla chat, metodo "jid" (non ufficiale)**

- **Come si raggiunge Android da Python:**
  - con **pyjnius**, che esiste su pypi.flet.dev per Python 3.12 (versioni
    1.6.1, 1.7.0, 1.9.0);
  - un contributore di Flet consiglia **1.7.0**, perché la 1.9.0 dava
    `ClassNotFoundException` (flet-dev/flet#6336);
  - guida ufficiale:
    https://flet.dev/blog/tap-into-native-android-and-ios-apis-with-Pyjnius-and-pyobjus
- **L'Activity di Android:** l'ho verificata nel codice di `serious_python`
  0.9.11, la versione che usa Flet 0.84. Il plugin mette l'Activity in
  `com.flet.serious_python_android.PythonActivity.mActivity` e ne scrive il
  nome nella variabile `MAIN_ACTIVITY_HOST_CLASS_NAME`.
  - Fonte:
    https://raw.githubusercontent.com/flet-dev/serious-python/v0.9.11/src/serious_python_android/android/src/main/java/com/flet/serious_python_android/AndroidPlugin.java
- **Il permesso di passare i file a WhatsApp:** il modello di build di Flet
  0.84 dichiara **già** un `FileProvider` con autorità
  `${applicationId}.provider`, cioè `com.geoinroad.geoinroad_pro.provider`.
  Copre anche `files/`, quindi non serve toccare il manifest (verificato nel
  modello scaricato).
- **Il comando:**
  - `ACTION_SEND_MULTIPLE` con le 8 foto (`EXTRA_STREAM`), tipo `image/jpeg`;
  - `setPackage("com.whatsapp")`;
  - `putExtra("jid", "39XXXXXXXXXX@s.whatsapp.net")`;
  - permesso di lettura dei file concesso a WhatsApp.
- **Cosa non è garantito:**
  - il "jid" **non è documentato da WhatsApp**. L'unica fonte trovata (un
    flusso Automate del 2023) dice che funziona anche con più file, ma che
    testo e file insieme non partivano. Quindi **la didascalia potrebbe non
    comparire**. https://llamalab.com/automate/community/flows/42825
  - Nessuna notizia, né di rottura né di conferma, per il 2024-2026.
  - Le build "release" di Flutter rinominano le classi Java non di sistema
    (R8). Il `FileProvider` è di androidx e potrebbe non essere raggiungibile
    per nome da pyjnius. Le classi di Android (`Intent`, `Uri`) invece sono
    sicure.
  - Tutto questo **va provato su un APK release** (prova 2).

**Livello B — condivisione normale (ripiego, sicuro)**

- Flet 0.84 ha già `ft.Share().share_files([...], text=...)` (verificato nel
  pacchetto, è basato su `share_plus`). Si apre il pannello di condivisione
  di Android con le 8 foto.
- Tocchi WhatsApp, poi la chat dell'ufficio (di solito è in cima, tra le
  recenti), poi invia. Sono **due tocchi in più** del livello A, ma funziona
  sempre.
- Non può scegliere da solo la chat: `share_plus` non permette "jid" né il
  pacchetto di destinazione.

**Livello C — "Collega chat ufficio"**

- Il link `https://wa.me/<numero>?text=...` è **ufficiale**, ma apre la chat
  **solo con il testo, senza foto**. Fonte:
  https://faq.whatsapp.com/en/general/26000030
- Serve per il tasto "Collega chat ufficio" delle Impostazioni: apre la chat
  una volta, così esiste ed è in cima. L'app lo usa già per la segnalazione
  bug.

**Funzionamento proposto:** si prova A; se WhatsApp non c'è o il comando
fallisce, si passa da solo a B, con un avviso breve. Un'impostazione
"Invio diretto alla chat (sperimentale)" permette di spegnere A se un
aggiornamento di WhatsApp lo rompe.

### 7. Impostazioni — 🟢 fattibile

- **Numero WhatsApp dell'ufficio, testo della didascalia, giorni di
  conservazione:** nelle preferenze del telefono per account, come le cifre
  della stima. Si cancellano al logout.
- **Elenco targhe:** dal database.
- **"Collega chat ufficio":** il link wa.me, vedi sopra.
- **Credenziali:** il vault (Keystore) e le funzioni di salvataggio e
  cancellazione ci sono già (`services/credential_store.py`).
  - "Cambia credenziali" chiede utente e password nuovi e li salva al posto
    dei vecchi; Android chiede impronta o PIN.
  - "Cancella credenziali" fa quello che fa già il logout.
  - **Mai mostrate:** nel campo password non si precompila niente; dell'utente
    si mostrano solo le prime lettere (es. "mar•••").

---

## B. Rischi e limiti

| Rischio | Quanto pesa | Cosa si fa |
|---|---|---|
| **Peso dell'APK con OpenCV** | Alto | Vedi sotto. |
| **WhatsApp cambia e il "jid" smette di funzionare** | Medio | Ripiego automatico sulla condivisione normale; interruttore per spegnerlo. |
| **Didascalia che non compare con il "jid"** | Medio | La didascalia diventa facoltativa (già nella richiesta); in alternativa la si copia negli appunti per incollarla. |
| **R8 nelle build release** (classi Java rinominate) | Medio | Si scopre solo con la prova 2 su APK release. Se succede: solo livello B. |
| **Swipe sopra il portale** | Medio | Striscia sul bordo + tasto nel menu. |
| **Telefoni economici** (memoria, velocità) | Medio-basso | Foto a 1080p, lettura targa su foto ridotte e in sottofondo, un'immagine alla volta in memoria. |
| **Permessi Android** | Basso | Solo `CAMERA`. Niente microfono (`enable_audio=False`), niente galleria, niente posizione. Se il permesso viene negato: messaggio e tasto "Apri impostazioni". |
| **Privacy delle foto** | Basso | Vedi sotto. |
| **Lettura targa sbagliata** | Basso | Regola "2 foto uguali" + conferma per le targhe nuove + campo a mano. |

**Peso dell'APK con OpenCV (misurato)**

- L'APK 1.4.1 pesa ~76 MB e contiene le librerie per **3 tipi di
  processore** (arm64-v8a, armeabi-v7a, x86_64), ~22 MB ciascuno.
- OpenCV + numpy aggiungono ~21,5 MB **per ogni tipo**, quindi l'APK
  passerebbe a **~140 MB**.
- Due soluzioni, già previste da `flet build` 0.84 (verificato nel codice):
  - `--arch arm64-v8a`: un solo APK, solo per i telefoni a 64 bit (quasi
    tutti quelli usati oggi), di **~55 MB**, più piccolo di adesso;
  - `--split-per-abi`: un APK per tipo, ognuno ~55 MB. Però i colleghi
    dovrebbero scegliere quello giusto, quindi lo sconsiglio.
- **Deciso:** APK solo arm64 quando arriva la targa automatica (fase 3): i
  telefoni dei colleghi sono tutti recenti.

**Privacy delle foto**

- Le foto restano nella cartella privata e non vanno in galleria né nei
  backup.
- Escono dal telefono solo quando premi invia su WhatsApp.
- Si cancellano da sole dopo X giorni.
- **Al logout restano, legate all'account (deciso).** Le foto restano sul
  telefono fino alla scadenza, ma l'app le mostra solo a chi rientra con lo
  **stesso account**. Le cartelle sono già divise per account e le tabelle
  delle foto si escludono dalla pulizia del logout.
  - Limite onesto: il file sul telefono non è cifrato, come oggi lo storico.
    Un altro account nell'app non lo vede, ma non è una cassaforte.
  - La cifratura è già nella lista per la 1.5.
- Le foto possono riprendere persone o altre targhe: è una cosa che riguarda
  le regole aziendali sulle foto del furgone, non l'app.

---

## C. Schermate

Stile come oggi: fondo scuro `#1A1A1A`, testi bianchi, accento viola
`#8E24AA`, tasti grandi e arrotondati.

**Fotocamera** (si apre con lo swipe dal bordo destro o con il tasto 📷 del
menu):

```
┌──────────────────────────────────┐
│ ←                    ⚡ flash    │
│                                  │
│        [ anteprima camera ]      │
│                                  │
│   ┌──────── sagoma ────────┐     │
│   │  ●2      ●1 FRONTE  ●8 │     │
│   │ ●3 LATO DX   LATO SX ●7│     │
│   │  ●4      ●5 RETRO   ●6 │     │
│   └────────────────────────┘     │
│   Prossima: 3 · LATO DESTRO      │
│                                  │
│  [🗂]         ( ◉ )        [✅]  │
│ archivio      scatta     (5/8)   │
└──────────────────────────────────┘
```

- Il furgone è visto dall'alto. I punti fatti diventano verdi con ✓, quello
  da fare lampeggia viola.
- **Nessun ordine obbligatorio (deciso).** La sagoma propone come
  "prossima" il punto libero successivo nel verso che usi di solito: per te
  **antiorario**, impostabile. Puoi però toccare qualsiasi punto e scattare
  quello. Ogni foto si salva con il nome del punto, quindi l'ordine di scatto
  non conta.
- Toccando un punto della sagoma si rifà quella foto. Dopo ogni scatto
  compare per un attimo una miniatura con "Rifai".
- ✅ si attiva quando le foto sono 8. Tenendolo premuto si manda comunque
  con meno foto, dopo una conferma.

**Conferma targa** (dopo ✅, dura pochi secondi):

```
┌──────────────────────────────────┐
│  Leggo la targa…   (rotellina)   │
├──────────────────────────────────┤
│  Targa:  [ GE 123 XY ]  ✏️       │
│  Letta in 3 foto su 8 ✓          │
│                                  │
│  Didascalia (facoltativa):       │
│  [Foto furgone targa GE123XY ]   │
│                                  │
│  [ Annulla ]   [ Invia su WA ]   │
└──────────────────────────────────┘
```

- Se la targa è nuova compare un riquadro: "Targa nuova: GE123XY, confermi?"
  con i tasti Sì e Correggi.
- Se la lettura non c'è: campo vuoto, con l'elenco delle targhe recenti da
  toccare.

**Archivio** (dal tasto 🗂):

```
┌──────────────────────────────────┐
│ ←  Archivio foto    (30 giorni)  │
├──────────────────────────────────┤
│ OGGI                             │
│  14:02  GE123XY  ▢▢▢▢▢▢▢▢  ✓WA   │
│  07:41  GE123XY  ▢▢▢▢▢▢▢▢  ✓WA   │
│ IERI                             │
│  13:55  MI456ZZ  ▢▢▢▢▢▢▢▢        │
│  …                               │
└──────────────────────────────────┘
```

- Ogni giro di foto mostra ora, targa, miniature e un ✓ se è già stato
  mandato.
- Toccando un giro si vedono le 8 foto, con i tasti **Rimanda su WhatsApp**
  e **Cancella**.
- Filtro per targa in alto.

**Impostazioni** (nuova voce ⚙️ nel menu):

```
┌──────────────────────────────────┐
│ ←  Impostazioni                  │
├─ Foto furgone ───────────────────┤
│ Numero WhatsApp ufficio  +39 …   │
│ [ Collega chat ufficio ]         │
│ Didascalia  "Foto furgone targa…"│
│ Tieni le foto per    [30] giorni │
│ Invio diretto (sperimentale) [x] │
├─ Targhe ─────────────────────────┤
│ GE123XY   usata oggi       🗑    │
│ MI456ZZ   usata 3 gg fa    🗑    │
│ [ + Aggiungi targa ]             │
├─ Accesso ────────────────────────┤
│ Utente: mar•••                   │
│ [ Cambia credenziali ]           │
│ [ Cancella credenziali ]         │
└──────────────────────────────────┘
```

---

## D. Dati

**Cartelle** (dentro `files/` privata dell'app, una per account):

```
files/foto_furgone/<account_id>/2026-12-14/0741_GE123XY/
    1_fronte.jpg
    2_angolo_ant_dx.jpg
    3_lato_dx.jpg
    4_angolo_post_dx.jpg
    5_retro.jpg
    6_angolo_post_sx.jpg
    7_lato_sx.jpg
    8_angolo_ant_sx.jpg
```

- Quando la targa non è ancora nota, la cartella si chiama `0741_SENZATARGA`
  e si rinomina alla conferma.
- `<account_id>` è l'identificativo cifrato (hash) che l'app usa già, non il
  nome utente.

**Tabelle SQLite** (nel database che c'è già, con `account_id` come le
altre):

```sql
-- Elenco targhe costruito dall'app
CREATE TABLE van_plates (
  account_id   TEXT NOT NULL,
  plate        TEXT NOT NULL,          -- "GE123XY", senza spazi
  source       TEXT NOT NULL,          -- 'letta' | 'manuale'
  added_at     TEXT NOT NULL,          -- ISO 8601
  last_used_at TEXT,
  PRIMARY KEY (account_id, plate)
);

-- Un giro di 8 foto
CREATE TABLE photo_sets (
  id           INTEGER PRIMARY KEY AUTOINCREMENT,
  account_id   TEXT NOT NULL,
  taken_at     TEXT NOT NULL,          -- inizio del giro
  plate        TEXT,                   -- confermata (NULL se mancante)
  plate_read   TEXT,                   -- lettura automatica, anche se scartata
  plate_votes  INTEGER DEFAULT 0,      -- in quante foto è uscita uguale
  folder       TEXT NOT NULL,          -- percorso relativo
  sent_at      TEXT,                   -- quando è stato premuto "Invia"
  sent_via     TEXT,                   -- 'diretto' | 'condivisione'
  shrunk_at    TEXT                    -- quando le foto sono state rimpicciolite
);

-- Le singole foto
CREATE TABLE photos (
  set_id       INTEGER NOT NULL REFERENCES photo_sets(id) ON DELETE CASCADE,
  slot         INTEGER NOT NULL,       -- 1..8
  file_name    TEXT NOT NULL,
  taken_at     TEXT NOT NULL,
  plate_read   TEXT,                   -- lettura su questa foto
  PRIMARY KEY (set_id, slot)
);
```

**Preferenze** (per account, come le cifre della stima):
`office_whatsapp`, `caption_template` (es. `Foto furgone targa {targa}`),
`photo_retention_days` (365), `photo_shrink_after_days` (30),
`shoot_direction` (`antiorario`), `direct_share_enabled`.

Nota: `sent_at` vuol dire "aperto WhatsApp", non "messaggio consegnato".
L'app non può sapere se hai premuto invia dentro WhatsApp.

---

## E. Piano a fasi

**Fase 0 — prove (solo con il tuo ok, in `/spike`, fuori dall'app)**

- **Prova 1:** mini-app Flet con fotocamera, sagoma, striscia di swipe sul
  bordo e salvataggio nella cartella privata. Verifica permessi, memoria e
  gesto "indietro".
- **Prova 2:** stessa mini-app in **build release**, con il tasto "manda 8
  foto alla chat X" via pyjnius e "jid", più il ripiego `ft.Share`. Verifica
  che arrivi alla chat giusta, con 8 foto, e se la didascalia passa.
- **Prova 3:** OpenCV + numpy nell'APK: verifica che si carichi (#4850), il
  peso reale e i tempi su 8 foto. Lo script della targa si prepara sul
  computer con targhe generate e foto di pubblico dominio; la prova sulle
  foto vere la fai tu con l'APK di prova, e niente esce dal telefono.
- La build delle prove 1-3 si fa con un workflow GitHub separato (o un branch
  di prova) che non tocca le release. Gli APK di prova li installi tu.

**Fase 1 — "Foto furgone" base (senza OpenCV, APK di peso uguale)**

- Fotocamera, sagoma, 8 foto, archivio, cancellazione dopo X giorni,
  foto vecchie rimpicciolite, foto legate all'account.
- Targa **scelta dall'elenco o scritta a mano**, elenco targhe, Impostazioni
  (numero, didascalia, giorni, collega chat, credenziali).
- Invio con la **condivisione normale** (livello B).
- Si può usare subito tutti i giorni.

**Fase 2 — invio diretto alla chat** (se la prova 2 va bene)

- Livello A con ripiego automatico e interruttore "sperimentale".

**Fase 3 — targa automatica** (se la prova 3 va bene)

- Script OpenCV, voto "2 foto su 8", conferma delle targhe nuove.
- APK solo arm64 (~55 MB invece di ~140).

**Fase 4 — rifiniture**

- Statistiche "foto mandate questo mese", se utili.

Ogni fase segue le regole solite: spec breve, il tuo ok, codice e test, rc
provata sul telefono, poi release.

---

## F. Decisioni prese (14/12/2026)

| Domanda | Decisione |
|---|---|
| Giorni di conservazione | **365**, modificabile; dopo **30 giorni** le foto si rimpiccioliscono ma restano visibili e rimandabili |
| Logout | Le foto **restano, legate all'account**: si vedono solo rientrando con lo stesso account |
| WhatsApp | **Normale**, chat **singola** (pacchetto `com.whatsapp`) |
| Ordine delle foto | **Libero**; la "prossima" segue il tuo verso abituale (**antiorario**) |
| Data e ora stampate | **No** |
| Più furgoni al giorno | **Mai**: un furgone al giorno |
| Targhe | **Tutte su una riga**: niente targa quadrata |
| Swipe | **Diario** (striscia sul bordo destro) **+ tasto** 📷 nel menu |
| Foto per la prova targa | **Nessuna foto a me**: modelli da targhe generate e di pubblico dominio; prova sulle foto vere solo sul tuo telefono |
| Telefoni dei colleghi | **Tutti recenti**: APK solo arm64 dalla fase 3 |

**Ancora da decidere:** se fare prima le prove 1-3 in `/spike` (fase 0)
oppure partire direttamente con la fase 1, che non ha parti rischiose.
