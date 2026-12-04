"""Scaricamento dello storico, un mese alla volta dal piu' recente.

Funzioni pure: decidono quale mese scaricare e quando fermarsi. Lo stato
(mesi gia' fatti) vive in SQLite, cosi' dopo un riavvio si riparte da
dove ci si era fermati e i mesi passati non si riscaricano piu'.
"""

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


def next_history_month(today: date, months: dict[str, str]) -> str | None:
    """Il prossimo mese passato da scaricare, o None se lo storico e' completo.

    Si parte dal mese precedente a quello corrente (il mese in corso lo
    aggiorna gia' la sincronizzazione normale) e si va indietro. I mesi gia'
    scaricati si saltano; dopo EMPTY_MONTHS_TO_STOP mesi vuoti di fila ci si
    ferma.
    """
    key = previous_month(month_key(today))
    empty_run = 0
    for _ in range(MAX_YEARS_BACK * 12):
        status = months.get(key)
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
    "Storico in pausa: il portale non risponde. Riprende quando torna la "
    "rete; se non riparte, riapri l'app."
)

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
    retry_seconds: float = 10.0,
    max_failures: int = 2,
    report_failure=None,
) -> str:
    """Scarica i mesi mancanti uno alla volta, dal piu' recente.

    Le dipendenze arrivano dall'app (WebView, SQLite, UI) cosi' il ciclo si
    prova senza telefono. Un mese si segna solo se il portale ha restituito
    il calendario completo; dopo max_failures errori di fila ci si ferma e
    si riprende alla prossima apertura. Restituisce il motivo dello stop.
    """
    failures = 0
    while is_active():
        months = await fetch_months()
        month = next_history_month(today(), months)
        if month is None:
            set_status("")
            return HISTORY_COMPLETE
        set_status(f"Storico: scarico {month_label(month)}...")
        payload = await collect_month(month)
        if not is_active():
            return HISTORY_STOPPED
        if not payload_is_complete(payload):
            if report_failure is not None:
                report_failure(month, failure_reason(payload))
            failures += 1
            if failures < max_failures:
                await sleep(retry_seconds)
                continue
            # Errore del portale proprio per questo mese: si tiene il conto
            # e alla terza apertura si salta. Se invece l'app non riesce a
            # parlare col portale, si aspetta senza contare nulla.
            if failure_is_month_specific(payload):
                status = failed_status(months.get(month))
                await mark_month(month, status)
                if status == MONTH_UNAVAILABLE:
                    failures = 0
                    continue
            set_status(HISTORY_PAUSED_MESSAGE)
            return HISTORY_PAUSED
        failures = 0
        await mark_month(month, MONTH_EMPTY if payload_is_empty(payload) else MONTH_DONE)
        await sleep(pause_seconds)
    return HISTORY_STOPPED
