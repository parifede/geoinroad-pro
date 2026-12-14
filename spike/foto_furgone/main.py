"""GIR Prova: mini-app di prova per la funzione "Foto furgone" (fase 0).

NON fa parte dell'app GEOinROAD: nome di pacchetto diverso, nessun login,
nessuna credenziale. Le foto restano nella sua cartella privata e spariscono
disinstallandola.

Tre prove:
1. Fotocamera: 8 scatti salvati nella cartella privata, tempi e pesi,
   controllo che nella cache non resti niente.
2. WhatsApp: invio diretto alla chat con l'extra "jid" (via pyjnius) e
   ripiego con la condivisione normale.
3. OpenCV (solo nell'APK "completo"): carica la libreria e cerca il
   rettangolo della targa nelle foto.

In fondo c'e' il riquadro "Risultati": il tasto "Copia" copia tutto, cosi'
si puo' incollare in chat. I risultati non contengono foto.
"""

from __future__ import annotations

import inspect
import os
import platform
import time
from datetime import datetime
from pathlib import Path

import flet as ft

try:  # La fotocamera esiste solo su Android/iOS.
    import flet_camera as fc
except Exception:  # pragma: no cover - solo per provare l'interfaccia su PC
    fc = None
if os.environ.get("GIR_PROVA_NO_CAMERA"):  # prova dell'interfaccia su PC
    fc = None

from sample_images import SAMPLE_JPEGS

BG = "#1A1A1A"
CARD = "#262626"
PURPLE = "#8E24AA"
WHATSAPP_PACKAGE = "com.whatsapp"

# Ordine proposto: antiorario partendo dal fronte (come fai tu).
SLOTS = [
    ("fronte", "Fronte"),
    ("ant_sx", "Angolo anteriore sx"),
    ("lato_sx", "Lato sinistro"),
    ("post_sx", "Angolo posteriore sx"),
    ("retro", "Retro"),
    ("post_dx", "Angolo posteriore dx"),
    ("lato_dx", "Lato destro"),
    ("ant_dx", "Angolo anteriore dx"),
]

QUALITY = {
    "HIGH": "Alta (720p)",
    "VERY_HIGH": "Molto alta (1080p)",
    "MAX": "Massima del telefono",
}


def normalize_number(raw: str) -> str:
    """Numero WhatsApp solo cifre con prefisso internazionale (39 se manca)."""
    digits = "".join(ch for ch in raw if ch.isdigit())
    if digits.startswith("00"):
        digits = digits[2:]
    if len(digits) == 10 and digits.startswith("3"):
        digits = "39" + digits
    return digits


def human_size(size: int) -> str:
    if size >= 1024 * 1024:
        return f"{size / 1024 / 1024:.2f} MB"
    return f"{size / 1024:.0f} KB"


def list_jpegs(folder: Path) -> list[Path]:
    if not folder.exists():
        return []
    return sorted(
        p for p in folder.rglob("*")
        if p.is_file() and p.suffix.lower() in (".jpg", ".jpeg")
    )


def share_direct_to_whatsapp(paths: list[str], number: str, caption: str) -> str:
    """Apre WhatsApp sulla chat del numero con le foto allegate.

    Usa l'extra non ufficiale "jid". Restituisce una breve descrizione di
    cosa e' stato inviato ad Android; solleva un'eccezione se fallisce.
    """
    from jnius import autoclass  # disponibile solo nell'APK

    activity = autoclass(os.environ["MAIN_ACTIVITY_HOST_CLASS_NAME"]).mActivity
    Intent = autoclass("android.content.Intent")
    JFile = autoclass("java.io.File")
    JString = autoclass("java.lang.String")
    FileProvider = autoclass("androidx.core.content.FileProvider")
    ArrayList = autoclass("java.util.ArrayList")
    ClipData = autoclass("android.content.ClipData")
    ClipItem = autoclass("android.content.ClipData$Item")

    authority = activity.getPackageName() + ".provider"
    uris = ArrayList()
    clip = None
    for path in paths:
        uri = FileProvider.getUriForFile(activity, authority, JFile(path))
        uris.add(uri)
        if clip is None:
            clip = ClipData.newRawUri(JString("foto"), uri)
        else:
            clip.addItem(ClipItem(uri))

    intent = Intent(Intent.ACTION_SEND_MULTIPLE)
    intent.setType("image/jpeg")
    intent.setPackage(WHATSAPP_PACKAGE)
    intent.putParcelableArrayListExtra(Intent.EXTRA_STREAM, uris)
    if caption:
        intent.putExtra(Intent.EXTRA_TEXT, JString(caption))
    intent.putExtra(JString("jid"), JString(f"{number}@s.whatsapp.net"))
    if clip is not None:
        intent.setClipData(clip)
    intent.addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION)
    intent.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
    activity.startActivity(intent)
    return f"{uris.size()} foto, autorita' {authority}"


def main(page: ft.Page):
    page.title = "GIR Prova"
    page.bgcolor = BG
    page.theme_mode = ft.ThemeMode.DARK
    page.padding = 0

    storage = ft.StoragePaths()
    share = ft.Share()
    clipboard = ft.Clipboard()

    state = {
        "support": None,       # cartella privata (files/)
        "cache": None,
        "temp": None,
        "photos": {},          # slot -> Path
        "camera_ready": False,
        "next": 0,
    }

    # ------------------------------------------------------------ risultati
    results = ft.Column(spacing=2, scroll=ft.ScrollMode.AUTO, auto_scroll=True)
    log_lines: list[str] = []

    def log(text: str) -> None:
        line = f"{datetime.now():%H:%M:%S} {text}"
        log_lines.append(line)
        results.controls.append(ft.Text(line, size=12, selectable=True, color="white"))
        page.update()

    async def copy_results(e):
        header = [
            "GIR Prova - risultati",
            f"Android/Python: {platform.platform()} / {platform.python_version()}",
        ]
        outcome = clipboard.set("\n".join(header + log_lines))
        if inspect.isawaitable(outcome):
            await outcome
        page.show_dialog(ft.SnackBar(ft.Text("Risultati copiati")))

    results_box = ft.Container(
        bgcolor=CARD,
        border_radius=8,
        padding=8,
        height=170,
        content=ft.Column(
            [
                ft.Row(
                    [
                        ft.Text("Risultati", weight=ft.FontWeight.BOLD, color="white"),
                        ft.TextButton("Copia", icon=ft.Icons.COPY, on_click=copy_results),
                    ],
                    alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
                ),
                ft.Container(results, expand=True),
            ],
            spacing=0,
        ),
    )

    async def ensure_dirs() -> None:
        if state["support"] is None:
            if page.web:  # solo per provare l'interfaccia su PC
                import tempfile

                base = Path(tempfile.gettempdir()) / "gir_prova"
                state["support"], state["cache"], state["temp"] = (
                    base / "files", base / "cache", base / "tmp"
                )
            else:
                state["support"] = Path(await storage.get_application_support_directory())
                state["cache"] = Path(await storage.get_application_cache_directory())
                state["temp"] = Path(await storage.get_temporary_directory())
            log(f"Cartella privata: {state['support']}")
            log(f"Cache: {state['cache']}  Temp: {state['temp']}")

    def photos_dir() -> Path:
        folder = state["support"] / "foto_prova"
        folder.mkdir(parents=True, exist_ok=True)
        return folder

    # ------------------------------------------------------------ 1. fotocamera
    slot_label = ft.Text("", size=16, weight=ft.FontWeight.BOLD, color="white")
    quality = ft.Dropdown(
        label="Qualita'",
        value="VERY_HIGH",
        width=220,
        options=[ft.DropdownOption(key=k, text=v) for k, v in QUALITY.items()],
    )
    slot_chips = ft.Row(wrap=True, spacing=4, run_spacing=4)

    def refresh_slots() -> None:
        slot_chips.controls = []
        for index, (key, label) in enumerate(SLOTS):
            done = key in state["photos"]
            current = index == state["next"]
            slot_chips.controls.append(
                ft.Container(
                    content=ft.Text(f"{index + 1} {label}", size=11, color="white"),
                    bgcolor="#2E7D32" if done else (PURPLE if current else "#424242"),
                    border_radius=12,
                    padding=ft.Padding.symmetric(horizontal=8, vertical=4),
                    on_click=lambda e, i=index: select_slot(i),
                )
            )
        key, label = SLOTS[state["next"]]
        done = len(state["photos"])
        slot_label.value = f"Prossima: {state['next'] + 1}. {label}   ({done}/8 fatte)"

    def select_slot(index: int) -> None:
        state["next"] = index
        refresh_slots()
        page.update()

    def on_camera_state(e) -> None:
        if getattr(e, "has_error", False):
            log(f"Fotocamera: errore {e.error_description}")

    camera = (
        fc.Camera(expand=True, preview_enabled=True, on_state_change=on_camera_state)
        if fc is not None
        else ft.Text("Fotocamera non disponibile su questo sistema", color="white")
    )
    camera_box = ft.Container(content=camera, bgcolor="black", expand=True, border_radius=8)

    async def start_camera(e) -> None:
        await ensure_dirs()
        if fc is None:
            log("flet_camera non presente")
            return
        try:
            started = time.perf_counter()
            cameras = await camera.get_available_cameras()
            log(f"Fotocamere trovate: {len(cameras)}")
            if not cameras:
                return
            back = next(
                (c for c in cameras if c.lens_direction == fc.CameraLensDirection.BACK),
                cameras[0],
            )
            await camera.initialize(
                back,
                fc.ResolutionPreset[quality.value],
                enable_audio=False,
            )
            state["camera_ready"] = True
            log(
                f"Fotocamera pronta ({back.name}, {QUALITY[quality.value]}) "
                f"in {(time.perf_counter() - started) * 1000:.0f} ms"
            )
        except Exception as exc:  # noqa: BLE001 - e' una prova: mostriamo tutto
            log(f"Avvio fotocamera fallito: {type(exc).__name__}: {exc}")

    async def take_photo(e) -> None:
        if not state["camera_ready"]:
            log("Prima premi 'Avvia fotocamera'")
            return
        key, label = SLOTS[state["next"]]
        try:
            started = time.perf_counter()
            data = await camera.take_picture()
            shot_ms = (time.perf_counter() - started) * 1000
            if not data:
                log(f"{label}: nessun dato dalla fotocamera")
                return
            path = photos_dir() / f"{state['next'] + 1}_{key}.jpg"
            path.write_bytes(bytes(data))
            state["photos"][key] = path
            log(f"{label}: {human_size(len(data))} in {shot_ms:.0f} ms")
        except Exception as exc:  # noqa: BLE001
            log(f"Scatto fallito: {type(exc).__name__}: {exc}")
            return
        # Prossima libera in senso antiorario.
        for step in range(1, len(SLOTS) + 1):
            candidate = (state["next"] + step) % len(SLOTS)
            if SLOTS[candidate][0] not in state["photos"]:
                state["next"] = candidate
                break
        if len(state["photos"]) == len(SLOTS):
            total = sum(p.stat().st_size for p in state["photos"].values())
            log(f"8 foto fatte, totale {human_size(total)}")
        refresh_slots()
        page.update()

    async def check_cache(e) -> None:
        await ensure_dirs()
        for name in ("cache", "temp"):
            files = list_jpegs(state[name])
            size = sum(p.stat().st_size for p in files)
            log(f"JPEG in {name}: {len(files)} ({human_size(size)})")
            for p in files[:5]:
                log(f"  - {p.relative_to(state[name])}")
        private = list_jpegs(photos_dir())
        log(f"JPEG nella cartella privata: {len(private)}")

    async def clean_cache(e) -> None:
        await ensure_dirs()
        removed = 0
        for name in ("cache", "temp"):
            for p in list_jpegs(state[name]):
                try:
                    p.unlink()
                    removed += 1
                except OSError as exc:
                    log(f"Non riesco a cancellare {p.name}: {exc}")
        log(f"Cancellate {removed} copie temporanee dalla cache")

    async def delete_photos(e) -> None:
        await ensure_dirs()
        for p in list_jpegs(photos_dir()):
            p.unlink()
        state["photos"].clear()
        state["next"] = 0
        refresh_slots()
        log("Foto di prova cancellate")

    camera_screen = ft.Column(
        [
            ft.Row(
                [quality, ft.Button("Avvia fotocamera", on_click=start_camera)],
                wrap=True,
            ),
            camera_box,
            slot_label,
            slot_chips,
            ft.Row(
                [
                    ft.Button(
                        "Scatta",
                        icon=ft.Icons.CAMERA_ALT,
                        bgcolor=PURPLE,
                        color="white",
                        on_click=take_photo,
                    ),
                    ft.TextButton("Controlla cache", on_click=check_cache),
                    ft.TextButton("Svuota cache", on_click=clean_cache),
                    ft.TextButton("Cancella foto", on_click=delete_photos),
                ],
                wrap=True,
            ),
        ],
        expand=True,
        horizontal_alignment=ft.CrossAxisAlignment.STRETCH,
    )

    # ------------------------------------------------------------ 2. WhatsApp
    number_field = ft.TextField(
        label="Numero WhatsApp (es. 3331234567)",
        keyboard_type=ft.KeyboardType.PHONE,
        width=300,
    )
    caption_field = ft.TextField(label="Didascalia", value="Foto furgone targa PROVA", width=300)
    source = ft.RadioGroup(
        value="sample",
        content=ft.Column(
            [
                ft.Radio(value="sample", label="8 immagini di prova (generate)"),
                ft.Radio(value="photos", label="Le foto scattate nella prova 1"),
            ],
            spacing=0,
        ),
    )

    async def files_to_send() -> list[str]:
        await ensure_dirs()
        if source.value == "photos":
            paths = [str(p) for p in list_jpegs(photos_dir())]
            if not paths:
                log("Nessuna foto scattata: uso le immagini di prova")
            else:
                return paths
        folder = state["support"] / "immagini_prova"
        folder.mkdir(parents=True, exist_ok=True)
        paths = []
        for name, data in SAMPLE_JPEGS:
            path = folder / name
            path.write_bytes(data)
            paths.append(str(path))
        return paths

    def get_number() -> str | None:
        number = normalize_number(number_field.value or "")
        if len(number) < 11:
            log("Scrivi un numero valido (con o senza 39 davanti)")
            return None
        return number

    async def send_direct(with_caption: bool) -> None:
        number = get_number()
        if number is None:
            return
        paths = await files_to_send()
        caption = (caption_field.value or "") if with_caption else ""
        label = "con didascalia" if with_caption else "senza didascalia"
        try:
            info = share_direct_to_whatsapp(paths, number, caption)
            log(f"Invio diretto {label}: WhatsApp aperto ({info}). Guarda la chat!")
        except ImportError:
            log("pyjnius non presente: l'invio diretto funziona solo nell'APK")
        except Exception as exc:  # noqa: BLE001
            log(f"Invio diretto {label} fallito: {type(exc).__name__}: {exc}")

    async def send_direct_caption(e) -> None:
        await send_direct(True)

    async def send_direct_plain(e) -> None:
        await send_direct(False)

    async def send_share(e) -> None:
        paths = await files_to_send()
        try:
            result = await share.share_files(
                [ft.ShareFile.from_path(p) for p in paths],
                text=caption_field.value or None,
            )
            status = getattr(result, "status", result)
            log(f"Condivisione normale: {status} ({len(paths)} foto)")
        except Exception as exc:  # noqa: BLE001
            log(f"Condivisione normale fallita: {type(exc).__name__}: {exc}")

    def open_chat(e) -> None:
        number = get_number()
        if number is None:
            return
        page.launch_url(f"https://wa.me/{number}")
        log(f"Aperto il link wa.me/{number[:4]}…")

    whatsapp_screen = ft.Column(
        [
            ft.Text(
                "Prova prima con il TUO numero o una chat di prova. "
                "WhatsApp si apre e l'invio finale lo premi tu.",
                color="white70",
                size=13,
            ),
            number_field,
            caption_field,
            source,
            ft.Button(
                "A. Invio diretto con didascalia",
                bgcolor=PURPLE,
                color="white",
                on_click=send_direct_caption,
            ),
            ft.Button("B. Invio diretto senza didascalia", on_click=send_direct_plain),
            ft.Button("C. Condivisione normale", on_click=send_share),
            ft.TextButton("D. Apri la chat (wa.me)", on_click=open_chat),
        ],
        scroll=ft.ScrollMode.AUTO,
        expand=True,
    )

    # ------------------------------------------------------------ 3. OpenCV
    preview_row = ft.Row(wrap=True, spacing=6, run_spacing=6)

    async def load_opencv(e) -> None:
        started = time.perf_counter()
        try:
            import cv2
            import numpy
        except Exception as exc:  # noqa: BLE001
            log(f"OpenCV non disponibile in questo APK: {type(exc).__name__}: {exc}")
            return
        log(
            f"OpenCV {cv2.__version__}, numpy {numpy.__version__}: caricati in "
            f"{(time.perf_counter() - started) * 1000:.0f} ms"
        )

    async def analyze(e) -> None:
        await ensure_dirs()
        try:
            from plate_detect import draw_boxes, find_plate_boxes
            import cv2  # noqa: F401
        except Exception as exc:  # noqa: BLE001
            log(f"OpenCV non disponibile in questo APK: {type(exc).__name__}: {exc}")
            return
        paths = list_jpegs(photos_dir())
        if not paths:
            log("Prima scatta qualche foto nella prova 1")
            return
        preview_row.controls = []
        total_ms = 0.0
        found = 0
        for path in paths:
            data = path.read_bytes()
            try:
                boxes, width, height, ms = find_plate_boxes(data)
            except Exception as exc:  # noqa: BLE001
                log(f"{path.name}: errore {type(exc).__name__}: {exc}")
                continue
            total_ms += ms
            found += 1 if boxes else 0
            log(f"{path.name}: {len(boxes)} riquadri in {ms:.0f} ms ({width}x{height})")
            preview_row.controls.append(
                ft.Image(src=draw_boxes(data, boxes), width=160, border_radius=6)
            )
        log(
            f"Analisi finita: riquadro trovato in {found}/{len(paths)} foto, "
            f"tempo totale {total_ms:.0f} ms"
        )
        page.update()

    opencv_screen = ft.Column(
        [
            ft.Text(
                "Cerca solo il rettangolo della targa (verde = il piu' probabile). "
                "Non legge ancora i caratteri.",
                color="white70",
                size=13,
            ),
            ft.Row(
                [
                    ft.Button("Carica OpenCV", on_click=load_opencv),
                    ft.Button(
                        "Analizza le foto",
                        bgcolor=PURPLE,
                        color="white",
                        on_click=analyze,
                    ),
                ],
                wrap=True,
            ),
            preview_row,
        ],
        scroll=ft.ScrollMode.AUTO,
        expand=True,
    )

    # ------------------------------------------------------------ navigazione
    screens = {
        "Fotocamera": camera_screen,
        "WhatsApp": whatsapp_screen,
        "OpenCV": opencv_screen,
    }
    body = ft.Container(content=camera_screen, expand=True, padding=10)
    tab_buttons: dict[str, ft.Control] = {}

    def show(name: str) -> None:
        body.content = screens[name]
        for key, button in tab_buttons.items():
            button.bgcolor = PURPLE if key == name else "#424242"
        page.update()

    for name in screens:
        tab_buttons[name] = ft.Button(
            name,
            bgcolor=PURPLE if name == "Fotocamera" else "#424242",
            color="white",
            on_click=lambda e, n=name: show(n),
        )

    refresh_slots()
    page.add(
        ft.SafeArea(
            expand=True,
            content=ft.Column(
                [
                    ft.Container(
                        padding=ft.Padding.only(left=10, right=10, top=6),
                        content=ft.Row(list(tab_buttons.values()), wrap=True),
                    ),
                    body,
                    ft.Container(results_box, padding=ft.Padding.only(left=10, right=10, bottom=8)),
                ],
                expand=True,
                spacing=4,
            ),
        )
    )
    log("GIR Prova avviata. Le foto non escono dal telefono.")


ft.run(main)
