import json
import re
from pathlib import Path
from urllib.parse import urlparse

from app_config import LOGIN_URL

# Unico sito su cui lo script con le credenziali puo' girare.
PORTAL_HOST = urlparse(LOGIN_URL).hostname or ""


def is_portal_url(url: str) -> bool:
    """True solo per pagine https del portale Geoin ROAD (nessun sosia)."""
    try:
        parsed = urlparse(str(url or ""))
    except ValueError:
        return False
    return parsed.scheme == "https" and parsed.hostname == PORTAL_HOST


def load_script_asset(filename: str) -> str:
    path = Path(__file__).resolve().parent.parent / "assets" / filename
    return path.read_text(encoding="utf-8")


_PLACEHOLDERS = re.compile(r"__(PORTAL_HOST|USERNAME|PASSWORD)__")


def build_auto_login_script(*, username: str, password: str) -> str:
    """Inserisce host, utente e password come stringhe JSON, in un solo
    passaggio: il testo di un valore non viene mai riletto come segnaposto,
    e virgolette, barre o a capo non possono uscire dalla stringa."""
    values = {
        "PORTAL_HOST": json.dumps(PORTAL_HOST),
        "USERNAME": json.dumps(username),
        "PASSWORD": json.dumps(password),
    }
    template = load_script_asset("auto_login.js")
    return _PLACEHOLDERS.sub(lambda match: values[match.group(1)], template)
