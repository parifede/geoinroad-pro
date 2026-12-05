"""Scaricamento dello storico, un mese alla volta dal piu' recente.

Funzioni pure: decidono quale mese scaricare e quando fermarsi. Lo stato
(mesi gia' fatti) vive in SQLite, cosi' dopo un riavvio si riparte da
dove ci si era fermati e i mesi passati non si riscaricano piu'.
"""

import asyncio
import re
from datetime import date, timedelta

MONTH_DONE = "done"
MONTH_EMPTY = "empty"
# Mese che il portale non ha mai dato (errore) per FAILURES_TO_GIVE_UP
# aperture di fila: si salta, e conta come vuoto per decidere lo stop.
MONTH_UNAVAILABLE = "unavailable"
_FAILED_PREFIX = "failed"
FAILURES_TO_GIVE_UP = 3

# Versione delle regole con cui e' stato scaricato lo storico. Quando le
# regole cambiano (sigle, ore) lo storico si riscarica una volta da capo.
# 2: tabella fissa delle sigle, ore per sigla, festivi a 8 ore.
# 3: chiamata diretta al portale; i mesi segnati "non disponibili" quando
#    l'app non riusciva a parlare col portale vanno riscaricati.
HISTORY_RULES_VERSION = 3

# Un anno intero senza nulla: prima di li' non si lavorava ancora.
EMPTY_MONTHS_TO_STOP = 12
# Tetto di sicurezza se il portale restituisse sempre qualcosa.
MAX_YEARS_BACK = 15

# Sigle che non dicono nulla sul lavoro (riposo): un mese fatto solo di
# queste conta come vuoto.
_NEUTRAL_MARKERS = {"", "R", "RC"}


def month_key(day: date) -> str:
    return f"{day.year:04d}-{day.month:02d}"


def month_bounds(key: str) -> tuple[date, date]:
    year, month = (int(part) for part in key.split("-"))
    start = date(year, month, 1)
    next_start = date(year + 1, 1, 1) if month == 12 else date(year, month + 1, 1)
    return start, next_start - timedelta(days=1)


def previous_month(key: str) -> str:
    start, _ = month_bounds(key)
    return month_key(start - timedelta(days=1))


def next_history_month(
    today: date,
    months: dict[str, str],
    skip=frozenset(),
) -> str | None:
    """Il prossimo mese passato da scaricare, o None se lo storico e' completo.

    Si parte dal mese precedente a quello corrente (il mese in corso lo
    aggiorna gia' la sincronizzazione normale) e si va indietro. I mesi gia'
    scaricati si saltano, e anche quelli in `skip` (la "borsa" dei mesi da
    riprovare); dopo EMPTY_MONTHS_TO_STOP mesi vuoti di fila ci si ferma.
    """
    key = previous_month(month_key(today))
    empty_run = 0
    for _ in range(MAX_YEARS_BACK * 12):
        status = months.get(key)
        if key in skip:
            key = previous_month(key)
            continue
        if status is None or status.startswith(_FAILED_PREFIX):
            return key
        empty_run = empty_run + 1 if status in (MONTH_EMPTY, MONTH_UNAVAILABLE) else 0
        if empty_run >= EMPTY_MONTHS_TO_STOP:
            return None
        key = previous_month(key)
    return None


def history_is_complete(today: date, months: dict[str, str]) -> bool:
    return next_history_month(today, months) is None


def failed_status(previous: str | None) -> str:
    """Stato dopo un'altra apertura in cui il mese non e' arrivato."""
    previous = previous or ""
    count = 0
    if previous.startswith(_FAILED_PREFIX):
        try:
            count = int(previous[len(_FAILED_PREFIX):])
        except ValueError:
            count = 0
    count += 1
    if count >= FAILURES_TO_GIVE_UP:
        return MONTH_UNAVAILABLE
    return f"{_FAILED_PREFIX}{count}"


# Codice di errore HTTP scritto dallo script ("HTTP 500") o da axios
# ("status code 500").
_HTTP_CODE = re.compile(r"(?:HTTP|status code)\s+(\d{3})")
# Accesso negato: vale per tutti i mesi, non e' colpa del mese.
_SYSTEMIC_HTTP_CODES = {401, 403}


def failure_is_month_specific(payload: dict) -> bool:
    """True solo se il portale ha risposto con un codice di errore per quel mese.

    Tutto il resto vale per tutti i mesi e non deve far saltare il mese:
    nessuna risposta, portale non pronto, rete assente ("Failed to fetch",
    "NetworkError"...), accesso negato (401/403).
    """
    if not payload:
        return False
    debug = payload.get("debug") or {}
    if debug.get("api_ready") is False:
        return False
    codes = [
        int(match.group(1))
        for error in debug.get("api_errors") or []
        for match in _HTTP_CODE.finditer(str(error))
    ]
    return any(code >= 400 and code not in _SYSTEMIC_HTTP_CODES for code in codes)


def failure_reason(payload: dict) -> str:
    """Perche' un mese non e' arrivato, in parole semplici (per i report)."""
    if not payload:
        return "nessuna risposta dal portale (tempo scaduto)"
    debug = payload.get("debug") or {}
    if debug.get("api_ready") is False:
        return "portale non pronto"
    errors = [str(error) for error in debug.get("api_errors") or [] if error]
    if errors:
        return "; ".join(errors)[:200]
    return "calendario del mese non letto"


def summarize_history(months: dict[str, str]) -> dict:
    """Riassunto per la segnalazione bug: quanti mesi e quali mancano."""
    summary = {"done": 0, "empty": 0, "unavailable": [], "failed": []}
    for key in sorted(months):
        status = months[key]
        if status == MONTH_DONE:
            summary["done"] += 1
        elif status == MONTH_EMPTY:
            summary["empty"] += 1
        elif status == MONTH_UNAVAILABLE:
            summary["unavailable"].append(key)
        elif status.startswith(_FAILED_PREFIX):
            summary["failed"].append(f"{key} ({status})")
    summary["oldest"] = min(months) if months else ""
    return summary


def payload_is_complete(payload: dict) -> bool:
    """Il portale ha restituito il calendario del mese (non un errore)."""
    return bool((payload or {}).get("sync_range"))


def payload_is_empty(payload: dict) -> bool:
    """Nessuna ora pagata e nessuna giornata tipizzata oltre ai riposi."""
    for row in (payload or {}).get("rows") or []:
        try:
            value = float(str(row.get("value") or "0").replace(",", "."))
        except ValueError:
            value = 0.0
        if value > 0:
            return False
        if str(row.get("work_marker") or "").upper() not in _NEUTRAL_MARKERS:
            return False
    return True


def month_label(key: str) -> str:
    months = [
        "gennaio", "febbraio", "marzo", "aprile", "maggio", "giugno",
        "luglio", "agosto", "settembre", "ottobre", "novembre", "dicembre",
    ]
    year, month = (int(part) for part in key.split("-"))
    return f"{months[month - 1]} {year}"


HISTORY_PAUSED_MESSAGE = (
    "Storico in pausa: il portale ha dato un errore su un mese. Riprovo "
    "alla prossima apertura."
)
# Rete assente o lenta: si riprova da soli, con attese crescenti, finche'
# l'app e' aperta. Mai pausa per la rete: sul telefono la connessione va e
# viene di continuo.
NETWORK_RETRY_DELAYS = (10.0, 30.0, 60.0, 120.0)


def network_retry_message(seconds: float) -> str:
    return (
        "Storico: connessione assente o lenta, riprovo da solo tra "
        f"{int(seconds)} secondi..."
    )



async def wakeable_sleep(wake: asyncio.Event, seconds: float) -> bool:
    """Aspetta `seconds`, ma si interrompe appena qualcuno fa wake.set().

    Serve alla rotellina: se il portale le risponde la rete c'e', e lo
    storico in attesa riprova subito. True se e' stato svegliato.
    """
    try:
        await asyncio.wait_for(wake.wait(), timeout=seconds)
        return True
    except asyncio.TimeoutError:
        return False
    finally:
        wake.clear()


HISTORY_COMPLETE = "complete"
HISTORY_PAUSED = "paused"
HISTORY_STOPPED = "stopped"


async def run_history(
    *,
    today,
    fetch_months,
    collect_month,
    mark_month,
    is_active,
    set_status,
    sleep,
    pause_seconds: float = 2.0,
    report_failure=None,
    network_delays=NETWORK_RETRY_DELAYS,
) -> str:
    """Scarica i mesi mancanti uno alla volta, dal piu' recente.

    Le dipendenze arrivano dall'app (WebView, SQLite, UI) cosi' il ciclo si
    prova senza telefono. Un mese si segna solo se il portale ha restituito
    il calendario completo.

    "Borsa" dei mesi da riprovare: un mese che non arriva viene messo da
    parte e si va avanti col successivo; prima di ogni mese nuovo si
    riprovano quelli nella borsa. Nessun limite di tentativi: un mese resta
    nella borsa finche' non arriva (e se l'app si chiude, alla riapertura
    risulta ancora da scaricare).

    Se falliscono due mesi DIVERSI di fila (rete assente, portale in
    errore) non si corre a vuoto: si aspetta (10 s, 30 s, 1 min, 2 min...) e
    si prova un mese solo, prima uno nuovo e poi a turno quelli della borsa,
    cosi' un mese difettoso non blocca mai gli altri. Al primo mese che
    arriva si riparte con tutto.
    """
    bag: list[str] = []
    streak = 0  # mesi diversi falliti di fila
    last_failed = ""
    waits = 0

    def next_wait() -> float:
        nonlocal waits
        delay = network_delays[min(waits, len(network_delays) - 1)]
        waits += 1
        return delay

    def succeeded() -> None:
        nonlocal streak, last_failed, waits
        streak, last_failed, waits = 0, "", 0

    def failed(month: str) -> None:
        nonlocal streak, last_failed
        if month != last_failed:
            streak += 1
        last_failed = month

    async def attempt(month: str) -> str:
        payload = await collect_month(month)
        if not is_active():
            return "stopped"
        if payload_is_complete(payload):
            await mark_month(month, MONTH_EMPTY if payload_is_empty(payload) else MONTH_DONE)
            if month in bag:
                bag.remove(month)
            succeeded()
            return "ok"
        if report_failure is not None:
            report_failure(month, failure_reason(payload))
        if month not in bag:
            bag.append(month)
        failed(month)
        return "failed"

    async def new_month() -> str | None:
        return next_history_month(today(), await fetch_months(), skip=frozenset(bag))

    while is_active():
        # 1. Troppi errori di fila: si aspetta e si prova un mese solo.
        if streak >= 2:
            delay = next_wait()
            set_status(network_retry_message(delay))
            await sleep(delay)
            if not is_active():
                break
            probe = await new_month()
            if probe is None and bag:
                # A turno: un mese difettoso non tiene fermi gli altri.
                probe = bag.pop(0)
                bag.append(probe)
            if probe is None:
                streak = 0
                continue
            set_status(f"Storico: riprovo {month_label(probe)}...")
            if await attempt(probe) == "stopped":
                break
            continue

        # 2. Borsa: si riprovano i mesi messi da parte.
        for month in list(bag):
            set_status(f"Storico: riprovo {month_label(month)}...")
            result = await attempt(month)
            if result == "stopped":
                return HISTORY_STOPPED
            if result == "ok":
                await sleep(pause_seconds)
            elif streak >= 2:
                break
        if streak >= 2:
            continue

        # 3. Mese nuovo.
        month = await new_month()
        if month is None:
            if not bag:
                set_status("")
                return HISTORY_COMPLETE
            # Restano solo mesi nella borsa: si riprovano con calma.
            delay = next_wait()
            set_status(
                f"Storico: {len(bag)} mesi da riprovare, riprovo da solo tra "
                f"{int(delay)} secondi..."
            )
            await sleep(delay)
            continue
        set_status(f"Storico: scarico {month_label(month)}...")
        result = await attempt(month)
        if result == "stopped":
            return HISTORY_STOPPED
        if result == "ok":
            await sleep(pause_seconds)
    return HISTORY_STOPPED
