import asyncio
from dataclasses import dataclass, field

import flet as ft
import flet_secure_storage as fss
import flet_webview as fwv

from app_config import (
    LOGIN_URL,
    VAULT_PREFERENCES_PREFIX,
    VAULT_SHARED_PREFERENCES_NAME,
)
from services.timelog_repository import TimelogRepository
from services.web_history import WebHistory


@dataclass
class AppState:
    # Unico SecureStorage dell'app: contiene utente e password. Sui telefoni
    # con blocco schermo la sua chiave richiede impronta o PIN, chiesti una
    # volta all'apertura; senza blocco schermo resta cifrato senza finestra
    # (enforce_biometrics=False). Un secondo SecureStorage nello stesso
    # processo aveva rotto il prompt: non aggiungerne altri.
    vault: fss.SecureStorage = field(
        default_factory=lambda: fss.SecureStorage(
            android_options=fss.AndroidOptions(
                reset_on_error=True,
                migrate_on_algorithm_change=True,
                enforce_biometrics=False,
                key_cipher_algorithm=fss.KeyCipherAlgorithm.AES_GCM_NO_PADDING,
                storage_cipher_algorithm=fss.StorageCipherAlgorithm.AES_GCM_NO_PADDING,
                shared_preferences_name=VAULT_SHARED_PREFERENCES_NAME,
                preferences_key_prefix=VAULT_PREFERENCES_PREFIX,
                biometric_prompt_title="Sblocca Geoinroad Pro",
                biometric_prompt_subtitle="Conferma la tua identita' per entrare",
            ),
            ios_options=fss.IOSOptions(
                access_control_flags=[
                    fss.AccessControlFlag.BIOMETRY_ANY,
                    fss.AccessControlFlag.OR,
                    fss.AccessControlFlag.DEVICE_PASSCODE,
                ],
                accessibility=fss.KeychainAccessibility.FIRST_UNLOCK,
            ),
            macos_options=fss.MacOsOptions(
                access_control_flags=[
                    fss.AccessControlFlag.BIOMETRY_ANY,
                    fss.AccessControlFlag.OR,
                    fss.AccessControlFlag.DEVICE_PASSCODE,
                ],
                accessibility=fss.KeychainAccessibility.FIRST_UNLOCK,
            ),
        )
    )
    webview_ref: ft.Ref[fwv.WebView] = field(
        default_factory=lambda: ft.Ref[fwv.WebView]()
    )
    username_field_ref: ft.Ref[ft.TextField] = field(
        default_factory=lambda: ft.Ref[ft.TextField]()
    )
    password_field_ref: ft.Ref[ft.TextField] = field(
        default_factory=lambda: ft.Ref[ft.TextField]()
    )
    lock_status_ref: ft.Ref[ft.Text] = field(
        default_factory=lambda: ft.Ref[ft.Text]()
    )
    web_status_ref: ft.Ref[ft.Text] = field(
        default_factory=lambda: ft.Ref[ft.Text]()
    )
    web_progress_ref: ft.Ref[ft.ProgressBar] = field(
        default_factory=lambda: ft.Ref[ft.ProgressBar]()
    )
    report_status_ref: ft.Ref[ft.Text] = field(
        default_factory=lambda: ft.Ref[ft.Text]()
    )
    storage_paths: ft.StoragePaths = field(default_factory=lambda: ft.StoragePaths())
    timelog_repository: TimelogRepository = field(default_factory=TimelogRepository)
    web_history: WebHistory = field(default_factory=WebHistory)
    session_unlocked: bool = False
    credentials_available: bool = False
    cached_username: str = ""
    cached_password: str = ""
    account_id: str = "default"
    lock_message: str = "Proteggi il diario con credenziali salvate e sblocco biometrico."
    web_status: str = "In attesa della WebView."
    web_progress: int = 0
    webview_ready: bool = False
    autologin_injected: bool = False
    login_failure_notified: bool = False
    background_stats_started: bool = False
    # Sincronizzazione del mese in corso partita e non ancora tornata.
    background_stats_pending: bool = False
    # Verifica impronta/PIN annullata o fallita: la schermata di accesso
    # offre il pulsante per riprovare.
    gate_locked: bool = False
    last_loaded_url: str = LOGIN_URL
    last_console_message: str = ""
    scraped_stats: dict = field(default_factory=dict)
    last_stats_debug: dict = field(default_factory=dict)
    last_report: dict = field(default_factory=dict)
    last_report_id: str = ""
    saved_reports: list[dict] = field(default_factory=list)
    timelog_summary: dict = field(default_factory=dict)
    timelog_period_summary: dict = field(default_factory=dict)
    timelog_recent_entries: list[dict] = field(default_factory=list)
    timelog_daily_totals: list[dict] = field(default_factory=list)
    # Le statistiche mostrano solo il mese; la scheda sceglie fra il
    # calendario ("month") e la stima ("estimate").
    dashboard_period: str = "month"
    dashboard_tab: str = "month"
    dashboard_anchor: str = ""
    dashboard_status: str = ""
    # Solo periodi in corso: i mesi passati li porta lo storico, ricordato
    # in SQLite (tabella history_months).
    synced_periods: set = field(default_factory=set)
    history_running: bool = False
    # Storico fermo perche' il portale non risponde: si riprova da solo.
    history_paused: bool = False
    # Sincronizzazione chiesta col tasto, in attesa di risposta.
    sync_in_progress: bool = False
    sync_token: int = 0
    # Avviso "senza connessione" nelle statistiche, vuoto se tutto ok.
    connection_status: str = ""
    watchdog_running: bool = False
    # EarningsSettings dell'account (paga, diaria, ore di contratto) o None.
    earnings_settings: object = None
    history_status: str = ""
    # Ultimo mese non arrivato e perche' (per la segnalazione bug).
    history_last_error: str = ""
    # mese "AAAA-MM" -> (account, future) in attesa del payload dello script.
    history_waiters: dict = field(default_factory=dict)
    # mese -> account per i mesi andati "fuori tempo": se il payload arriva
    # dopo, si salva lo stesso invece di buttarlo.
    history_late: dict = field(default_factory=dict)
    # Sveglia lo storico che aspetta la rete (la usa la rotellina).
    history_wake: asyncio.Event = field(default_factory=asyncio.Event)
    # id domanda -> future in attesa della risposta della pagina (ask_page).
    page_answers: dict = field(default_factory=dict)
    # Ultimo esito del controllo di ogni minuto (per la segnalazione bug).
    watchdog_last: str = ""
    database_path: str = ""
    javascript_mode_class = fwv.JavaScriptMode

    @staticmethod
    def supports_embedded_webview(page: ft.Page) -> bool:
        return page.web or page.platform in (
            ft.PagePlatform.ANDROID,
            ft.PagePlatform.IOS,
            ft.PagePlatform.MACOS,
        )
