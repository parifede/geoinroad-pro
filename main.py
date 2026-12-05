import asyncio
import json
import secrets
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import flet as ft

from app_config import (
    ACTION_PREFIX,
    APP_TITLE,
    APP_VERSION,
    BRAND_DARK,
    BUG_REPORT_WHATSAPP_NUMBER,
    ERROR_PREFIX,
    RELOAD_PREFIX,
    ROUTE_DASHBOARD,
    ROUTE_LOCK,
    ROUTE_REPORT,
    ROUTE_SPLASH,
    ROUTE_WEBVIEW,
    STATS_PREFIX,
    STATUS_PREFIX,
)
from app_state import AppState
from services.credential_store import CredentialStore, VaultLockedError
from services.earnings import (
    build_settings,
    settings_from_json,
    settings_key,
    settings_to_json,
)
from services.history_sync import (
    HISTORY_PAUSED,
    HISTORY_RULES_VERSION,
    MONTH_DONE,
    MONTH_EMPTY,
    month_bounds,
    payload_is_complete,
    payload_is_empty,
    run_history,
    summarize_history,
    wakeable_sleep,
)
from services.bug_report import (
    build_report_id,
    build_report_text,
    build_whatsapp_report_url,
    clear_saved_reports,
    list_saved_reports,
    redact_personal_data,
    save_report,
)
from services.js_bridge import (
    build_auto_login_script,
    build_page_question,
    is_portal_url,
    parse_page_answer,
)
from views.dashboard import build_dashboard_view, build_earnings_dialog
from views.lock_screen import build_lock_screen
from views.report_screen import build_report_view
from views.splash_screen import build_splash_view
from views.web_view import build_web_view


# Storico: pausa tra un mese e l'altro e attesa massima di un mese.
_HISTORY_PAUSE_SECONDS = 2.0
_HISTORY_MONTH_TIMEOUT_SECONDS = 180.0
# Controllo della connessione mentre l'app e' aperta, e tempo massimo per
# una sincronizzazione chiesta col tasto.
_WATCHDOG_SECONDS = 60.0
# Nessuna domanda alla pagina del portale puo' restare appesa: su una
# pagina non caricata la risposta potrebbe non arrivare mai.
_JS_CALL_TIMEOUT_SECONDS = 15.0
# Storico: ogni quanto richiedere se lo script ha finito il mese precedente.
_HISTORY_BUSY_POLL_SECONDS = 5.0
_SYNC_TIMEOUT_SECONDS = 120.0

OFFLINE_MESSAGE = (
    "Senza connessione: vedi i dati salvati sul telefono. Quando torna la "
    "rete, se non si aggiorna, riapri l'app."
)
SYNC_FAILED_MESSAGE = "Aggiornamento non riuscito: controlla la connessione e riprova."

# Statistiche aperte quando il portale nel diario non e' ancora pronto.
SYNC_NOT_READY_MESSAGE = (
    "Sincronizzazione non ancora completata: torna al diario e riapri le "
    "statistiche tra poco."
)


def main(page: ft.Page):
    state = AppState()
    credential_store = CredentialStore()
    preferences = ft.SharedPreferences()
    url_launcher = ft.UrlLauncher()
    timelog_init_task = None

    page.title = APP_TITLE
    page.theme_mode = ft.ThemeMode.SYSTEM
    page.window.width = 430
    page.window.height = 880
    page.padding = 0
    page.spacing = 0
    page.bgcolor = "#1A1A1A"
    page.theme = ft.Theme(
        color_scheme_seed=ft.Colors.PINK,
        scaffold_bgcolor="#1A1A1A",
    )

    def set_lock_status(message: str, color: str = ft.Colors.BLUE_GREY_700) -> None:
        state.lock_message = message
        if state.lock_status_ref.current is not None:
            state.lock_status_ref.current.value = message
            state.lock_status_ref.current.color = color
            page.update()

    def set_web_status(message: str) -> None:
        state.web_status = message
        if state.web_status_ref.current is not None:
            state.web_status_ref.current.value = message
            page.update()

    def set_web_progress(progress: int) -> None:
        state.web_progress = progress
        if state.web_progress_ref.current is not None:
            state.web_progress_ref.current.value = progress / 100 if progress else None
            page.update()

    async def go_to(route: str) -> None:
        page.route = route
        build_views()

    async def ensure_timelog_repository() -> None:
        nonlocal timelog_init_task
        if state.database_path:
            return
        if timelog_init_task is None:
            timelog_init_task = asyncio.create_task(
                state.timelog_repository.initialize(
                    page=page,
                    storage_paths=state.storage_paths,
                )
            )
        try:
            state.database_path = str(await timelog_init_task)
        except Exception:
            timelog_init_task = None
            raise

    async def initialize_app() -> None:
        await asyncio.sleep(0.4)
        state.credentials_available = await credential_store.has_saved_credentials(
            preferences
        )
        if state.credentials_available:
            try:
                # Unica finestra impronta/PIN dell'avvio: apre il vault e
                # legge subito utente e password.
                username, password = await credential_store.load_credentials(
                    page=page,
                    vault=state.vault,
                    preferences=preferences,
                )
                state.session_unlocked = True
                state.cached_username = username
                state.cached_password = password
                state.account_id = state.timelog_repository.account_id_for_username(
                    username
                )
                await go_to(ROUTE_WEBVIEW)
                page.run_task(ensure_timelog_repository)
                page.run_task(refresh_timelog_data)
                return
            except VaultLockedError:
                state.gate_locked = True
                set_lock_status(
                    "Verifica annullata. Premi 'Sblocca' per riprovare, "
                    "oppure reinserisci la password.",
                    ft.Colors.RED_700,
                )
                build_views()
                page.run_task(ensure_timelog_repository)
                return
            except Exception as exc:
                set_lock_status(
                    f"Accesso automatico non riuscito: {exc}",
                    ft.Colors.RED_700,
                )
        else:
            set_lock_status(
                "Inserisci le credenziali Dimetior e salvale nel vault protetto.",
                ft.Colors.BLUE_GREY_700,
            )
        build_views()
        page.run_task(ensure_timelog_repository)

    async def configure_webview() -> None:
        if not state.supports_embedded_webview(page):
            return
        if state.webview_ref.current is None:
            return
        if not page.web:
            await state.webview_ref.current.set_javascript_mode(
                state.javascript_mode_class.UNRESTRICTED
            )
        state.webview_ready = True
        set_web_status("WebView pronta. In attesa delle fasi di auto-login e scraping.")
        if state.session_unlocked:
            page.run_task(connection_watchdog)

    async def ask_page(body: str) -> str:
        """Esegue `body` (corpo di una funzione JS) nella pagina e ne
        restituisce la risposta, o "" se non arriva entro 15 secondi.

        run_javascript della WebView non restituisce mai il risultato (in
        1.4.0-1.4.1 rc1 l'app lo leggeva: era sempre vuoto). La risposta
        torna come messaggio di console, vedi on_console_message.
        """
        webview = state.webview_ref.current
        if webview is None:
            return ""
        ask_id = secrets.token_hex(4)
        future = asyncio.get_running_loop().create_future()
        state.page_answers[ask_id] = future

        async def ask() -> str:
            await webview.run_javascript(build_page_question(ask_id, body))
            return await future

        try:
            return str(await asyncio.wait_for(ask(), timeout=_JS_CALL_TIMEOUT_SECONDS))
        except Exception:
            return ""
        finally:
            state.page_answers.pop(ask_id, None)

    async def portal_bridge_ready() -> bool:
        answer = await ask_page(
            "return window.GeoinroadApp&&window.GeoinroadApp.collectStats?'ok':'missing';"
        )
        ready = answer == "ok"
        if not answer:
            state.watchdog_last = f"{datetime.now():%H:%M} pagina senza risposta"
        else:
            state.watchdog_last = f"{datetime.now():%H:%M} portale {'pronto' if ready else 'assente'}"
        return ready

    def set_connection_status(message: str) -> None:
        if state.connection_status == message:
            return
        state.connection_status = message
        if page.route == ROUTE_DASHBOARD:
            show_dashboard_over_live_webview()

    async def connection_watchdog() -> None:
        """Mentre l'app e' aperta, ogni minuto: se il portale non c'e' (rete
        assente all'apertura) lo ricarica; se lo storico era in pausa, lo fa
        ripartire. Cosi' quando torna la rete riparte tutto da solo."""
        if state.watchdog_running:
            return
        state.watchdog_running = True
        missing_checks = 0
        try:
            while state.session_unlocked:
                await asyncio.sleep(_WATCHDOG_SECONDS)
                if not state.session_unlocked:
                    break
                if not webview_is_live():
                    continue
                if not is_portal_url(state.last_loaded_url):
                    # Pagina esterna (link): non e' assenza di rete.
                    continue
                if not await portal_bridge_ready():
                    missing_checks += 1
                    set_connection_status(OFFLINE_MESSAGE)
                    if missing_checks >= 2:
                        missing_checks = 0
                        try:
                            await asyncio.wait_for(
                                refresh_webview(), timeout=_JS_CALL_TIMEOUT_SECONDS
                            )
                            state.watchdog_last += ", pagina ricaricata"
                        except Exception as exc:
                            set_web_status(f"Ricarica non riuscita: {exc}")
                    continue
                missing_checks = 0
                set_connection_status("")
                if not state.background_stats_started:
                    page.run_task(start_background_stats_sync)
                elif not state.history_running and not state.background_stats_pending:
                    # Storico fermo (es. pagina ricaricata a meta'): riparte.
                    # Se e' gia' completo finisce subito. Non mentre si
                    # aggiorna il mese in corso: lo fa partire quella.
                    page.run_task(run_history_sync)
        finally:
            state.watchdog_running = False

    async def refresh_timelog_data() -> None:
        await ensure_timelog_repository()
        if not state.database_path:
            return
        anchor = state.dashboard_anchor or date.today().isoformat()
        # Solo la vista mese (giorno e settimana li mostra il portale).
        state.dashboard_period = "month"
        state.timelog_summary = await state.timelog_repository.fetch_summary(
            account_id=state.account_id,
        )
        state.timelog_period_summary = await state.timelog_repository.fetch_period_summary(
            account_id=state.account_id,
            period=state.dashboard_period,
            anchor_date=anchor,
        )
        state.timelog_recent_entries = await state.timelog_repository.fetch_recent_entries(
            limit=10,
            account_id=state.account_id,
        )
        state.timelog_daily_totals = await state.timelog_repository.fetch_period_daily_totals(
            account_id=state.account_id,
            period=state.dashboard_period,
            anchor_date=anchor,
        )
        state.earnings_settings = settings_from_json(
            await preferences.get(settings_key(state.account_id))
        )

    async def open_earnings_dialog() -> None:
        page.show_dialog(
            build_earnings_dialog(page=page, state=state, on_save=save_earnings)
        )

    async def save_earnings(values: dict) -> None:
        # Paga, diaria e ore di contratto: solo nelle preferences del
        # telefono, per account, cancellate al logout.
        settings, error = build_settings(
            hourly_rate=values.get("hourly_rate", ""),
            weekly_hours=values.get("weekly_hours", ""),
            overtime_rate=values.get("overtime_rate", ""),
            daily_allowance=values.get("daily_allowance", ""),
        )
        if settings is None:
            values["show_error"](error)
            return
        await preferences.set(settings_key(state.account_id), settings_to_json(settings))
        state.earnings_settings = settings
        page.pop_dialog()
        await refresh_visible_dashboard()

    async def start_background_stats_sync() -> None:
        if state.background_stats_started:
            return
        if page.web or not state.supports_embedded_webview(page):
            return
        if state.webview_ref.current is None:
            return
        if "/login" in (state.last_loaded_url or ""):
            return
        state.background_stats_started = True
        set_web_status("Aggiornamento statistiche in background avviato.")
        await asyncio.sleep(1.0)
        answer = await ask_page(
            "if(!window.GeoinroadApp||!window.GeoinroadApp.collectStats){return 'missing';}"
            "window.GeoinroadApp.collectStats({background:true});"
            "return 'started';"
        )
        if answer != "started":
            # Portale non pronto (o pagina muta): il controllo di ogni
            # minuto la rifa' partire quando il portale c'e'.
            state.background_stats_started = False
            set_web_status("Aggiornamento statistiche rimandato: portale non pronto.")
            return
        state.background_stats_pending = True

    async def inject_automation() -> None:
        if page.web:
            set_web_status(
                "Iniezione JS disponibile solo su target nativi supportati dalla WebView."
            )
            return
        if not state.supports_embedded_webview(page):
            return
        if state.webview_ref.current is None:
            return
        if not state.cached_username or not state.cached_password:
            set_web_status("Sblocco riuscito, ma le credenziali non sono disponibili in memoria.")
            return
        # Le credenziali vanno solo nelle pagine del portale, mai in un
        # sito esterno aperto da un link o da un reindirizzamento.
        if not is_portal_url(state.last_loaded_url):
            set_web_status("Pagina esterna al portale: auto-login non iniettato.")
            return

        script = build_auto_login_script(
            username=state.cached_username,
            password=state.cached_password,
        )
        try:
            await asyncio.wait_for(
                state.webview_ref.current.run_javascript(script),
                timeout=_JS_CALL_TIMEOUT_SECONDS,
            )
        except Exception as exc:
            # Pagina che non risponde: il controllo di ogni minuto la ricarica.
            # Solo il tipo di errore: il testo potrebbe contenere lo script,
            # cioe' utente e password, e la riga di stato va nei report bug.
            set_web_status(f"Iniezione script non riuscita ({type(exc).__name__}).")
            return
        state.autologin_injected = True
        set_web_status("Script JS iniettato: auto-login e menu rapido pronti.")
        page.run_task(start_background_stats_sync)

    overlay_routes = (ROUTE_DASHBOARD, ROUTE_REPORT)

    def show_overlay_over_live_webview(route: str, build_overlay) -> bool:
        if state.session_unlocked and any(
            view.route == ROUTE_WEBVIEW for view in page.views
        ):
            page.route = route
            page.drawer = None
            page.views = [
                view for view in page.views if view.route not in overlay_routes
            ]
            page.views.append(build_overlay())
            page.update()
            return True
        return False

    def show_dashboard_over_live_webview() -> bool:
        return show_overlay_over_live_webview(
            ROUTE_DASHBOARD,
            lambda: build_dashboard_view(
                page=page,
                state=state,
                on_back_to_diary=back_to_diary,
                on_period_change=set_dashboard_period,
                on_shift_period=shift_dashboard_period,
                on_reset_period=reset_dashboard_period,
                on_refresh_stats=sync_dashboard_period,
                on_edit_earnings=open_earnings_dialog,
            ),
        )

    def show_report_over_live_webview() -> bool:
        return show_overlay_over_live_webview(ROUTE_REPORT, _build_report_view)

    def reveal_live_webview() -> bool:
        if any(view.route == ROUTE_WEBVIEW for view in page.views):
            page.route = ROUTE_WEBVIEW
            page.views = [
                view for view in page.views if view.route not in overlay_routes
            ]
            page.update()
            return True
        return False

    async def open_dashboard() -> None:
        await refresh_timelog_data()
        if show_dashboard_over_live_webview():
            return
        await go_to(ROUTE_DASHBOARD)

    async def refresh_visible_dashboard() -> None:
        await refresh_timelog_data()
        if page.route == ROUTE_DASHBOARD:
            if show_dashboard_over_live_webview():
                return
            build_views()

    async def open_dashboard_fast() -> None:
        if show_dashboard_over_live_webview():
            page.run_task(refresh_visible_dashboard)
            return
        await open_dashboard()

    async def set_dashboard_period(tab: str) -> None:
        # Schede "Mese" e "Stima": stesso mese, cambia cosa si vede.
        state.dashboard_tab = "estimate" if tab == "estimate" else "month"
        state.dashboard_period = "month"
        await refresh_timelog_data()
        maybe_sync_empty_period()
        if page.route == ROUTE_DASHBOARD and show_dashboard_over_live_webview():
            return
        build_views()

    async def shift_dashboard_period(delta: int) -> None:
        anchor = (
            state.timelog_repository._parse_date(state.dashboard_anchor)
            or date.today()
        )
        period = state.dashboard_period
        if period == "day":
            anchor += timedelta(days=delta)
        elif period == "week":
            anchor += timedelta(days=7 * delta)
        else:
            month_index = anchor.month - 1 + delta
            year = anchor.year + month_index // 12
            month = month_index % 12 + 1
            first_of_next = (
                date(year + 1, 1, 1) if month == 12 else date(year, month + 1, 1)
            )
            last_day = (first_of_next - timedelta(days=1)).day
            anchor = date(year, month, min(anchor.day, last_day))
        state.dashboard_anchor = (
            "" if anchor == date.today() else anchor.isoformat()
        )
        await refresh_timelog_data()
        maybe_sync_empty_period()
        if page.route == ROUTE_DASHBOARD and show_dashboard_over_live_webview():
            return
        build_views()

    async def reset_dashboard_period() -> None:
        if not state.dashboard_anchor:
            return
        state.dashboard_anchor = ""
        await refresh_timelog_data()
        if page.route == ROUTE_DASHBOARD and show_dashboard_over_live_webview():
            return
        build_views()

    async def back_to_diary() -> None:
        if reveal_live_webview():
            return
        await go_to(ROUTE_WEBVIEW)

    def resume_history_after_button(payload: dict) -> None:
        # Il portale ha risposto alla rotellina: la rete c'e'. Lo storico
        # parte se mancano mesi (se e' completo finisce subito), oppure, se
        # sta gia' aspettando la rete, riprova adesso invece di aspettare.
        if not payload_is_complete(payload):
            return
        set_connection_status("")
        if state.history_running:
            state.history_wake.set()
        else:
            page.run_task(run_history_sync)

    async def persist_scraped_stats(payload: dict) -> None:
        history_month = str(((payload or {}).get("debug") or {}).get("history_month") or "")
        if history_month:
            await persist_history_month(history_month, payload)
            return
        state.last_stats_debug = payload.get("debug", {}) if payload else {}
        is_background = bool((payload.get("debug") or {}).get("background_sync")) if payload else False
        is_quick_response = bool((payload.get("debug") or {}).get("quick_response")) if payload else False
        if is_background and not is_quick_response:
            state.background_stats_pending = False
        if is_quick_response and not is_background:
            set_web_status("Statistiche rapide ricevute, attendo il report completo.")
            state.scraped_stats = payload or {}
            await open_dashboard_fast()
            return
        # Risposta arrivata: la sincronizzazione chiesta col tasto e' finita.
        state.sync_in_progress = False
        state.dashboard_status = ""
        if not payload or not payload.get("rows"):
            set_web_status("Nessun dato lavoro rilevato nella pagina corrente.")
            state.scraped_stats = payload or {}
            await refresh_timelog_data()
            if is_background:
                page.run_task(run_history_sync)
            else:
                resume_history_after_button(payload)
                if show_dashboard_over_live_webview():
                    return
                await go_to(ROUTE_DASHBOARD)
            return
        payload = dict(payload)
        payload.setdefault("captured_at", datetime.now(timezone.utc).isoformat())
        try:
            await ensure_timelog_repository()
            await state.timelog_repository.save_snapshot(
                payload,
                account_id=state.account_id,
            )
            state.scraped_stats = payload
        except Exception as exc:
            state.scraped_stats = payload
            set_web_status(f"Statistiche lette, salvataggio locale non riuscito: {exc}")
        await refresh_timelog_data()
        if is_background:
            # Il mese in corso e' aggiornato: si prosegue con lo storico
            # (non sulla risposta rapida, quando la raccolta e' ancora a meta').
            if not is_quick_response:
                page.run_task(run_history_sync)
            if page.route == ROUTE_DASHBOARD:
                if show_dashboard_over_live_webview():
                    return
                build_views()
        else:
            resume_history_after_button(payload)
            if show_dashboard_over_live_webview():
                return
            await go_to(ROUTE_DASHBOARD)

    def set_history_status(message: str) -> None:
        state.history_status = message
        if page.route == ROUTE_DASHBOARD:
            show_dashboard_over_live_webview()

    async def persist_history_month(month: str, payload: dict) -> None:
        waiter = state.history_waiters.get(month)
        if waiter is None:
            # Arrivato dopo il tempo massimo: si salva lo stesso (prima andava
            # perso e lo storico si piantava). Dopo un logout invece no.
            late_account = state.history_late.pop(month, None)
            if (
                late_account
                and late_account == state.account_id
                and state.session_unlocked
                and payload_is_complete(payload)
            ):
                try:
                    await ensure_timelog_repository()
                    if payload.get("rows"):
                        payload = dict(payload)
                        payload.setdefault("captured_at", datetime.now(timezone.utc).isoformat())
                        await state.timelog_repository.save_snapshot(payload, account_id=late_account)
                    await state.timelog_repository.mark_history_month(
                        account_id=late_account,
                        month=month,
                        status=MONTH_EMPTY if payload_is_empty(payload) else MONTH_DONE,
                    )
                except Exception as exc:
                    set_web_status(f"Storico {month}: salvataggio non riuscito: {exc}")
                await refresh_visible_dashboard()
            return
        state.history_late.pop(month, None)
        account, future = waiter
        if account == state.account_id and state.session_unlocked and payload_is_complete(payload):
            if payload.get("rows"):
                payload = dict(payload)
                payload.setdefault("captured_at", datetime.now(timezone.utc).isoformat())
                try:
                    await ensure_timelog_repository()
                    await state.timelog_repository.save_snapshot(payload, account_id=account)
                except Exception as exc:
                    set_web_status(f"Storico {month}: salvataggio non riuscito: {exc}")
                    payload = {}
        else:
            payload = {}
        if not future.done():
            future.set_result(payload)
        await refresh_visible_dashboard()

    async def collect_history_month(account: str, month: str) -> dict:
        start, end = month_bounds(month)
        future = asyncio.get_running_loop().create_future()
        state.history_waiters[month] = (account, future)
        options = json.dumps(
            {
                "background": True,
                "history": True,
                "from": start.isoformat(),
                "to": end.isoformat(),
                "month": month,
            }
        )
        loop = asyncio.get_running_loop()
        busy_until = loop.time() + _HISTORY_MONTH_TIMEOUT_SECONDS

        def still_ours() -> bool:
            return state.session_unlocked and state.account_id == account
        try:
            while True:
                answer = await ask_page(
                    "if(!window.GeoinroadApp||!window.GeoinroadApp.collectStats){return 'missing';}"
                    "if(window.GeoinroadApp.historyBusy&&window.GeoinroadApp.historyBusy()){return 'busy';}"
                    f"window.GeoinroadApp.collectStats({options});"
                    "return 'started';"
                )
                if answer == "started":
                    break
                if answer == "busy" and loop.time() < busy_until and still_ours():
                    # Lo script sta ancora scaricando un mese (arrivato
                    # "fuori tempo"): non ne parte un altro, si aspetta quello.
                    await asyncio.sleep(_HISTORY_BUSY_POLL_SECONDS)
                    continue
                if not answer:
                    # Pagina muta: se il mese partiva lo stesso, arrivera'
                    # dopo e si salva comunque.
                    state.history_late[month] = account
                # Portale non caricato: inutile aspettare 3 minuti.
                return {}
            return await asyncio.wait_for(future, timeout=_HISTORY_MONTH_TIMEOUT_SECONDS)
        except asyncio.TimeoutError:
            state.history_late[month] = account
            return {}
        except Exception:
            return {}
        finally:
            state.history_waiters.pop(month, None)

    def stop_history_sync() -> None:
        # Lo storico che aspetta (rete, pausa) si sveglia e vede lo stop.
        state.history_wake.set()
        for _, future in list(state.history_waiters.values()):
            if not future.done():
                future.set_result({})
        state.history_waiters.clear()
        state.history_late.clear()
        state.history_status = ""

    async def run_history_sync() -> None:
        """Scarica i mesi passati dal piu' recente, uno alla volta.

        Ogni mese finito viene salvato e segnato in SQLite: compare subito
        nelle statistiche, non si riscarica piu' da solo e, se l'app si
        chiude a meta', alla prossima apertura si riparte da li'.
        """
        if state.history_running or not state.session_unlocked or not webview_is_live():
            return
        state.history_running = True
        state.history_wake.clear()
        account = state.account_id
        repository = state.timelog_repository

        async def fetch_months() -> dict:
            return await repository.fetch_history_months(account_id=account)

        async def mark_month(month: str, status: str) -> None:
            await repository.mark_history_month(
                account_id=account, month=month, status=status
            )

        def is_active() -> bool:
            return (
                state.session_unlocked
                and state.account_id == account
                and webview_is_live()
            )

        def report_failure(month: str, reason: str) -> None:
            state.history_last_error = f"{month}: {reason}"

        try:
            await ensure_timelog_repository()
            # Regole delle sigle o delle ore cambiate da un aggiornamento:
            # lo storico si riscarica una volta da capo.
            await repository.reset_history_if_outdated(
                account_id=account, version=HISTORY_RULES_VERSION
            )
            result = await run_history(
                today=date.today,
                fetch_months=fetch_months,
                collect_month=lambda month: collect_history_month(account, month),
                mark_month=mark_month,
                is_active=is_active,
                set_status=set_history_status,
                sleep=lambda seconds: wakeable_sleep(state.history_wake, seconds),
                pause_seconds=_HISTORY_PAUSE_SECONDS,
                report_failure=report_failure,
            )
            # In pausa: il controllo di ogni minuto lo fa ripartire.
            state.history_paused = result == HISTORY_PAUSED
        except Exception as exc:
            state.history_paused = True
            set_history_status(f"Storico in pausa: {exc}")
        finally:
            state.history_running = False
            if state.history_status.startswith("Storico: scarico"):
                set_history_status("")

    def webview_is_live() -> bool:
        # La WebView resta viva anche sotto la dashboard in overlay:
        # la raccolta funziona da entrambe le schermate.
        return (
            not page.web
            and state.supports_embedded_webview(page)
            and state.webview_ref.current is not None
            and any(view.route == ROUTE_WEBVIEW for view in page.views)
        )

    async def request_work_stats(from_date: str = "", to_date: str = "") -> None:
        if webview_is_live():
            try:
                options = {"background": False}
                if from_date and to_date:
                    options["from"] = from_date
                    options["to"] = to_date
                options_json = json.dumps(options)
                set_web_status("Raccolta statistiche lavoro avviata dal menu.")
                answer = await ask_page(
                    "if(!window.GeoinroadApp||!window.GeoinroadApp.collectStats){return 'missing';}"
                    f"window.GeoinroadApp.collectStats({options_json});"
                    "return 'started';"
                )
                if answer != "started":
                    set_web_status("Bridge statistiche non pronto, apro i dati locali.")
                    state.sync_in_progress = False
                    state.dashboard_status = SYNC_NOT_READY_MESSAGE
            except RuntimeError as exc:
                set_web_status(f"WebView non disponibile, apro le statistiche locali: {exc}")
                state.sync_in_progress = False
                state.dashboard_status = ""
        else:
            state.sync_in_progress = False
            state.dashboard_status = SYNC_NOT_READY_MESSAGE
        await open_dashboard_fast()

    async def sync_dashboard_period() -> None:
        anchor = state.dashboard_anchor or date.today().isoformat()
        start, end = state.timelog_repository._period_bounds(
            state.dashboard_period, anchor
        )
        state.synced_periods.add(f"{state.dashboard_period}:{start.isoformat()}")
        state.dashboard_status = (
            f"Sincronizzazione {start.strftime('%d/%m')} – {end.strftime('%d/%m')} "
            "dal portale in corso..."
        )
        state.sync_in_progress = True
        state.sync_token += 1
        page.run_task(sync_timeout_guard, state.sync_token)
        if page.route == ROUTE_DASHBOARD:
            show_dashboard_over_live_webview()
        await request_work_stats(start.isoformat(), end.isoformat())

    async def sync_timeout_guard(token: int) -> None:
        # Niente attese infinite: dopo 2 minuti senza risposta ci si ferma.
        await asyncio.sleep(_SYNC_TIMEOUT_SECONDS)
        if state.sync_in_progress and state.sync_token == token:
            state.sync_in_progress = False
            state.dashboard_status = SYNC_FAILED_MESSAGE
            if page.route == ROUTE_DASHBOARD:
                show_dashboard_over_live_webview()

    def maybe_sync_empty_period() -> None:
        if any(
            item.get("entries") or item.get("status")
            for item in (state.timelog_daily_totals or [])
        ):
            return
        if not webview_is_live():
            return
        anchor = state.dashboard_anchor or date.today().isoformat()
        start, end = state.timelog_repository._period_bounds(
            state.dashboard_period, anchor
        )
        if end < date.today():
            # Periodo tutto passato: lo porta lo storico e si riaggiorna
            # solo con il tasto, mai da solo.
            return
        key = f"{state.dashboard_period}:{start.isoformat()}"
        if key in state.synced_periods:
            return
        page.run_task(sync_dashboard_period)

    async def save_credentials_in_background(username: str, password: str) -> None:
        try:
            # Al primo salvataggio compare la finestra impronta/PIN.
            await credential_store.save_credentials(
                page=page,
                vault=state.vault,
                preferences=preferences,
                username=username,
                password=password,
            )
            state.credentials_available = True
        except Exception as exc:
            state.credentials_available = await credential_store.has_saved_credentials(
                preferences
            )
            reason = (
                "verifica annullata"
                if isinstance(exc, VaultLockedError)
                else str(exc)
            )
            show_notice(
                f"Credenziali non salvate ({reason}): alla prossima apertura "
                "dovrai reinserirle."
            )

    def show_notice(message: str) -> None:
        set_web_status(message)
        page.show_dialog(ft.SnackBar(ft.Text(message), duration=4000))

    def reports_base_dir() -> Path:
        if state.database_path:
            return Path(state.database_path).parent
        return Path.cwd() / "data"

    def set_report_status(message: str) -> None:
        if state.report_status_ref.current is not None:
            state.report_status_ref.current.value = message
            page.update()

    async def report_bug() -> None:
        history: dict = {}
        try:
            await ensure_timelog_repository()
            history = summarize_history(
                await state.timelog_repository.fetch_history_months(
                    account_id=state.account_id
                )
            )
        except Exception as exc:
            history = {"error": str(exc)[:120]}
        history["last_error"] = state.history_last_error
        history["status"] = state.history_status
        history["watchdog"] = {
            "running": state.watchdog_running,
            "last_check": state.watchdog_last,
            "paused": state.history_paused,
            "late_months": sorted(state.history_late),
        }
        report = {
            "captured_at": datetime.now(timezone.utc).isoformat(),
            "app_version": APP_VERSION,
            "route": page.route,
            "last_loaded_url": state.last_loaded_url,
            "last_console_message": state.last_console_message,
            "web_status": state.web_status,
            "last_stats_debug": state.last_stats_debug,
            "account_id": state.account_id,
            "database_path": state.database_path,
            "dashboard_period": state.dashboard_period,
            "dashboard_anchor": state.dashboard_anchor,
            "period_summary": state.timelog_period_summary,
            "history": history,
            "daily_totals": [
                {
                    "day": item.get("day", ""),
                    "h": item.get("total_value", 0),
                    "s": item.get("status", ""),
                }
                for item in (state.timelog_daily_totals or [])
            ],
        }
        # Prima di salvarla o inviarla: niente nome ne' numero dipendente.
        report = redact_personal_data(report)
        report["report_id"] = build_report_id(report)
        state.last_report = report
        state.last_report_id = report["report_id"]
        try:
            save_report(reports_base_dir(), report)
        except Exception as exc:
            set_web_status(f"Report generato, salvataggio locale non riuscito: {exc}")
        state.saved_reports = list_saved_reports(reports_base_dir())
        if show_report_over_live_webview():
            return
        await go_to(ROUTE_REPORT)

    async def send_report_whatsapp() -> None:
        if not state.last_report:
            return
        text = build_report_text(state.last_report)
        try:
            await page.clipboard.set(text)
        # Copia di comodita': se fallisce, WhatsApp parte comunque.
        except Exception:  # nosec B110
            pass
        whatsapp_url = build_whatsapp_report_url(BUG_REPORT_WHATSAPP_NUMBER, text)
        if whatsapp_url:
            try:
                await url_launcher.launch_url(whatsapp_url)
                return
            except Exception:
                set_report_status(
                    "Non riesco ad aprire WhatsApp. Report copiato negli appunti."
                )
                return
        set_report_status("Numero WhatsApp non configurato. Report copiato negli appunti.")

    async def copy_report_text() -> None:
        if not state.last_report:
            return
        try:
            await page.clipboard.set(build_report_text(state.last_report))
            set_report_status("Report completo copiato negli appunti.")
        except Exception as exc:
            set_report_status(f"Copia non riuscita: {exc}")

    async def copy_report_id() -> None:
        if not state.last_report_id:
            return
        try:
            await page.clipboard.set(state.last_report_id)
            set_report_status("Codice copiato negli appunti.")
        except Exception as exc:
            set_report_status(f"Copia non riuscita: {exc}")

    async def copy_saved_report(path: str) -> None:
        try:
            text = Path(path).read_text(encoding="utf-8")
            await page.clipboard.set(text)
            set_report_status("Report salvato copiato negli appunti.")
        except Exception as exc:
            set_report_status(f"Copia non riuscita: {exc}")

    def _build_report_view() -> ft.View:
        return build_report_view(
            page=page,
            state=state,
            on_back_to_diary=back_to_diary,
            on_send_whatsapp=send_report_whatsapp,
            on_copy_report=copy_report_text,
            on_copy_report_id=copy_report_id,
            on_copy_saved_report=copy_saved_report,
        )

    async def save_credentials() -> None:
        username = (
            state.username_field_ref.current.value.strip()
            if state.username_field_ref.current is not None
            and state.username_field_ref.current.value
            else ""
        )
        password = (
            state.password_field_ref.current.value
            if state.password_field_ref.current is not None
            and state.password_field_ref.current.value
            else ""
        )

        if not username or not password:
            set_lock_status(
                "Username e password sono obbligatori prima del salvataggio.",
                ft.Colors.RED_700,
            )
            return

        state.credentials_available = True
        state.cached_username = username
        state.cached_password = password
        state.account_id = state.timelog_repository.account_id_for_username(username)
        state.session_unlocked = True
        state.gate_locked = False
        state.login_failure_notified = False
        if state.password_field_ref.current is not None:
            state.password_field_ref.current.value = ""
        set_lock_status(
            "Accesso in corso. Salvataggio protetto in background...",
            ft.Colors.GREEN_700,
        )
        page.run_task(save_credentials_in_background, username, password)
        await go_to(ROUTE_WEBVIEW)

    async def clear_credentials() -> None:
        account_to_clear = state.account_id
        try:
            await preferences.remove(settings_key(account_to_clear))
            state.earnings_settings = None
            await credential_store.clear_credentials(
                page=page,
                vault=state.vault,
                preferences=preferences,
            )
            await ensure_timelog_repository()
            await state.timelog_repository.clear_account_data(
                account_id=account_to_clear,
            )
            clear_saved_reports(reports_base_dir())
            state.saved_reports = []
            state.last_report = {}
        except RuntimeError as exc:
            set_lock_status(str(exc), ft.Colors.RED_700)
            return
        except Exception as exc:
            set_lock_status(
                f"Pulizia non riuscita: {exc}",
                ft.Colors.RED_700,
            )
            return

        state.credentials_available = False
        state.cached_username = ""
        # Svuota la password in memoria (non e' una password scritta nel codice).
        state.cached_password = ""  # nosec B105
        state.account_id = "default"
        state.session_unlocked = False
        state.background_stats_started = False
        state.background_stats_pending = False
        stop_history_sync()
        state.web_history.reset()
        if state.username_field_ref.current is not None:
            state.username_field_ref.current.value = ""
        if state.password_field_ref.current is not None:
            state.password_field_ref.current.value = ""
        set_lock_status(
            "Vault ripulito. Inserisci di nuovo le credenziali per continuare.",
            ft.Colors.BLUE_GREY_700,
        )
        build_views()

    async def unlock_app() -> None:
        if not state.credentials_available:
            set_lock_status(
                "Prima salva le credenziali nel vault protetto.",
                ft.Colors.RED_700,
            )
            return

        set_lock_status(
            "Richiesta di sblocco in corso...",
            ft.Colors.BLUE_700,
        )

        try:
            username, password = await credential_store.load_credentials(
                page=page,
                vault=state.vault,
                preferences=preferences,
            )
        except VaultLockedError:
            set_lock_status(
                "Verifica non riuscita. Riprova o inserisci la password.",
                ft.Colors.RED_700,
            )
            return
        except RuntimeError as exc:
            set_lock_status(str(exc), ft.Colors.RED_700)
            return
        except Exception as exc:
            set_lock_status(
                f"Sblocco non riuscito: {exc}",
                ft.Colors.RED_700,
            )
            return

        state.session_unlocked = True
        state.gate_locked = False
        state.cached_username = username
        state.cached_password = password
        state.account_id = state.timelog_repository.account_id_for_username(username)
        state.login_failure_notified = False
        set_lock_status(
            "App sbloccata. Accesso al diario abilitato.",
            ft.Colors.GREEN_700,
        )
        await go_to(ROUTE_WEBVIEW)

    async def logout() -> None:
        account_to_clear = state.account_id
        try:
            await preferences.remove(settings_key(account_to_clear))
            state.earnings_settings = None
            await credential_store.clear_credentials(
                page=page,
                vault=state.vault,
                preferences=preferences,
            )
            await ensure_timelog_repository()
            await state.timelog_repository.clear_account_data(
                account_id=account_to_clear,
            )
            clear_saved_reports(reports_base_dir())
            state.saved_reports = []
            state.last_report = {}
        except Exception as exc:
            set_web_status(f"Logout parziale: pulizia locale non riuscita: {exc}")
        state.credentials_available = False
        state.cached_username = ""
        # Svuota la password in memoria (non e' una password scritta nel codice).
        state.cached_password = ""  # nosec B105
        state.account_id = "default"
        state.session_unlocked = False
        state.background_stats_started = False
        state.background_stats_pending = False
        stop_history_sync()
        state.web_history.reset()
        await go_to(ROUTE_LOCK)

    async def open_vault() -> None:
        state.login_failure_notified = False
        set_lock_status(
            "Aggiorna le credenziali Dimetior e salvale di nuovo nel vault.",
            ft.Colors.BLUE_GREY_700,
        )
        await go_to(ROUTE_LOCK)

    async def show_login_failed_dialog() -> None:
        if state.login_failure_notified:
            return
        state.login_failure_notified = True

        async def fix_credentials() -> None:
            page.pop_dialog()
            await open_vault()

        page.show_dialog(
            ft.AlertDialog(
                modal=True,
                title=ft.Text("Accesso non riuscito"),
                content=ft.Text(
                    "Il portale ha rifiutato l'accesso automatico dopo 3 "
                    "tentativi. Username o password potrebbero essere "
                    "errati o scaduti: controllali e salvali di nuovo."
                ),
                actions=[
                    ft.TextButton(
                        "Correggi credenziali",
                        on_click=lambda _: page.run_task(fix_credentials),
                    ),
                    ft.TextButton("Chiudi", on_click=lambda _: page.pop_dialog()),
                ],
            )
        )

    async def open_external_login() -> None:
        await url_launcher.launch_url(credential_store.login_url)

    async def reload_login_page() -> None:
        if state.webview_ref.current is None:
            return
        if page.web:
            state.webview_ref.current.url = credential_store.login_url
            page.update()
            return
        await state.webview_ref.current.load_request(credential_store.login_url)

    async def webview_back() -> None:
        # Tasto back nel diario: pagina precedente del portale. Se non c'e'
        # niente prima (o prima c'e' il login) non succede nulla.
        webview = state.webview_ref.current
        if webview is None or not state.web_history.can_go_back():
            return
        try:
            if not await webview.can_go_back():
                return
            state.web_history.went_back()
            await webview.go_back()
        except Exception as exc:
            set_web_status(f"Indietro non riuscito: {exc}")

    async def refresh_webview() -> None:
        if state.webview_ref.current is None:
            return
        if page.web:
            page.update()
            return
        await state.webview_ref.current.reload()

    def on_page_started(e: ft.ControlEvent) -> None:
        state.last_loaded_url = e.data or credential_store.login_url
        # Pagina nuova (ricarica, reindirizzamento): lo script di prima e'
        # sparito con le sue richieste. Il mese in attesa non arrivera' piu':
        # torna subito nella borsa invece di aspettare 3 minuti; la
        # sincronizzazione del mese in corso ripartira' col nuovo script.
        for _, future in list(state.history_waiters.values()):
            if not future.done():
                future.set_result({})
        if state.background_stats_pending:
            state.background_stats_pending = False
            state.background_stats_started = False
        set_web_status(f"Caricamento in corso: {state.last_loaded_url}")
        set_web_progress(5)

    def on_page_ended(e: ft.ControlEvent) -> None:
        state.last_loaded_url = e.data or credential_store.login_url
        set_web_progress(100)
        page.run_task(configure_webview)
        if state.session_unlocked:
            page.run_task(inject_automation)

    def on_web_error(e: ft.ControlEvent) -> None:
        set_web_status(f"Errore WebView: {e.data}")
        set_web_progress(0)

    def on_progress(e: ft.ControlEvent) -> None:
        try:
            set_web_progress(int(e.data))
        except (TypeError, ValueError):
            set_web_progress(0)

    def on_url_change(e: ft.ControlEvent) -> None:
        state.last_loaded_url = e.data or credential_store.login_url
        state.web_history.visit(e.data)
        set_web_status(f"Pagina corrente: {state.last_loaded_url}")
        if state.session_unlocked and "/login" not in (state.last_loaded_url or ""):
            page.run_task(start_background_stats_sync)

    def on_console_message(e) -> None:
        answer = parse_page_answer(getattr(e, "message", ""))
        if answer is not None:
            # Risposta a ask_page: non sostituisce l'ultimo messaggio vero
            # (quello che serve nella segnalazione bug).
            ask_id, value = answer
            future = state.page_answers.get(ask_id)
            if future is not None and not future.done():
                future.set_result(value)
            return
        state.last_console_message = getattr(e, "message", "")
        if not state.last_console_message:
            return

        if state.last_console_message.startswith(STATUS_PREFIX):
            payload_raw = state.last_console_message[len(STATUS_PREFIX) :]
            try:
                payload = json.loads(payload_raw)
            except json.JSONDecodeError:
                set_web_status(f"Messaggio JS: {payload_raw}")
                return

            action = payload.get("action", "n/a")
            stage = payload.get("stage", "js")
            set_web_status(f"JS {stage}: {action}")
            if action == "autologin_max_attempts":
                page.run_task(show_login_failed_dialog)
            return

        if state.last_console_message.startswith(STATS_PREFIX):
            payload_raw = state.last_console_message[len(STATS_PREFIX) :]
            try:
                payload = json.loads(payload_raw)
            except json.JSONDecodeError:
                set_web_status("Dati statistici ricevuti ma non validi.")
                return

            row_count = len(payload.get("rows", []))
            set_web_status(f"Statistiche acquisite dalla pagina: {row_count} righe candidate.")
            page.run_task(persist_scraped_stats, payload)
            return

        if state.last_console_message.startswith(ACTION_PREFIX):
            payload_raw = state.last_console_message[len(ACTION_PREFIX) :]
            try:
                payload = json.loads(payload_raw)
            except json.JSONDecodeError:
                return
            action = payload.get("action")
            if action == "reload":
                page.run_task(refresh_webview)
            elif action == "work_stats":
                set_web_status("Raccolta statistiche lavoro richiesta dal menu.")
                page.run_task(request_work_stats)
            elif action == "bug_report":
                page.run_task(report_bug)
            elif action == "logout":
                page.run_task(logout)
            return

        if state.last_console_message.startswith(RELOAD_PREFIX):
            page.run_task(refresh_webview)
            return

        if state.last_console_message.startswith(ERROR_PREFIX):
            payload_raw = state.last_console_message[len(ERROR_PREFIX) :]
            set_web_status(f"Errore JS: {payload_raw}")
            return

        set_web_status(f"Console JS: {state.last_console_message}")

    def _build_webview() -> ft.View:
        return build_web_view(
            page=page,
            state=state,
            login_url=credential_store.login_url,
            on_open_dashboard=open_dashboard,
            on_open_external_login=open_external_login,
            on_reload_login_page=reload_login_page,
            on_refresh_webview=refresh_webview,
            on_request_work_stats=request_work_stats,
            on_report_bug=report_bug,
            on_logout=logout,
            on_open_vault=open_vault,
            on_page_started=on_page_started,
            on_page_ended=on_page_ended,
            on_progress=on_progress,
            on_url_change=on_url_change,
            on_web_resource_error=on_web_error,
            on_console_message=on_console_message,
            on_back=webview_back,
        )

    def build_views() -> None:
        if not page.route:
            page.route = ROUTE_LOCK

        requested_route = page.route
        if not state.session_unlocked and requested_route != ROUTE_LOCK:
            requested_route = ROUTE_LOCK
            page.route = ROUTE_LOCK

        page.drawer = None
        page.overlay.clear()
        page.views.clear()
        page.views.append(
            build_lock_screen(
                page=page,
                state=state,
                on_save_credentials=save_credentials,
                on_unlock=unlock_app,
                on_clear_credentials=clear_credentials,
            )
        )

        if requested_route == ROUTE_WEBVIEW:
            page.views.append(_build_webview())
            page.run_task(configure_webview)
        elif requested_route == ROUTE_DASHBOARD:
            page.views.append(
                build_dashboard_view(
                    page=page,
                    state=state,
                    on_back_to_diary=back_to_diary,
                    on_period_change=set_dashboard_period,
                    on_shift_period=shift_dashboard_period,
                    on_reset_period=reset_dashboard_period,
                    on_refresh_stats=sync_dashboard_period,
                    on_edit_earnings=open_earnings_dialog,
                )
            )
            page.drawer = None
        elif requested_route == ROUTE_REPORT:
            page.views.append(_build_report_view())
            page.drawer = None

        page.update()

    def show_splash() -> None:
        page.route = ROUTE_SPLASH
        page.drawer = None
        page.overlay.clear()
        page.views.clear()
        page.views.append(build_splash_view(page))
        page.update()

    def route_change(_: ft.RouteChangeEvent) -> None:
        build_views()

    def platform_brightness_change(_: ft.ControlEvent) -> None:
        build_views()

    async def view_pop(e: ft.ViewPopEvent) -> None:
        popped_route = e.view.route if e.view is not None else ""
        if state.session_unlocked and popped_route == ROUTE_DASHBOARD:
            if reveal_live_webview():
                return
            await go_to(ROUTE_WEBVIEW)
            return
        if state.session_unlocked and popped_route == ROUTE_REPORT:
            if reveal_live_webview():
                return
            await go_to(ROUTE_WEBVIEW)
            return
        if state.session_unlocked and popped_route == ROUTE_WEBVIEW:
            await go_to(ROUTE_WEBVIEW)
            return
        if e.view is not None and e.view in page.views:
            page.views.remove(e.view)
        top_view = page.views[-1] if page.views else None
        await go_to(top_view.route if top_view is not None else ROUTE_LOCK)

    page.on_route_change = route_change
    page.on_view_pop = view_pop
    page.on_platform_brightness_change = platform_brightness_change

    show_splash()
    page.run_task(initialize_app)


ft.run(main)
