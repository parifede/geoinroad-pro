"""Prova 3: cerca il rettangolo della targa con OpenCV, senza intelligenza
artificiale.

Solo ricerca del rettangolo (contorni + proporzioni della targa europea),
nessuna lettura dei caratteri: quella arriva nella fase 3 vera.

Targhe italiane su una riga:
- posteriore 520x110 mm -> rapporto ~4,7
- anteriore 360x110 mm -> rapporto ~3,3
Accettiamo un rapporto tra 2,8 e 6 per la prospettiva delle foto d'angolo.
"""

from __future__ import annotations

import time

MIN_RATIO = 2.8
MAX_RATIO = 6.0
WORK_WIDTH = 1280


def find_plate_boxes(jpeg_bytes: bytes, max_boxes: int = 3):
    """Restituisce (riquadri, larghezza, altezza, millisecondi).

    Ogni riquadro e' (x, y, w, h) nelle coordinate dell'immagine ridotta a
    WORK_WIDTH pixel di larghezza.
    """
    import cv2
    import numpy as np

    started = time.perf_counter()
    image = cv2.imdecode(np.frombuffer(jpeg_bytes, np.uint8), cv2.IMREAD_COLOR)
    if image is None:
        raise ValueError("immagine non leggibile")
    height, width = image.shape[:2]
    if width > WORK_WIDTH:
        scale = WORK_WIDTH / width
        image = cv2.resize(image, (WORK_WIDTH, int(height * scale)))
        height, width = image.shape[:2]

    gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
    gray = cv2.bilateralFilter(gray, 9, 75, 75)
    edges = cv2.Canny(gray, 50, 180)
    edges = cv2.dilate(edges, np.ones((3, 3), np.uint8), iterations=1)
    contours, _ = cv2.findContours(edges, cv2.RETR_LIST, cv2.CHAIN_APPROX_SIMPLE)

    image_area = width * height
    candidates = []
    for contour in contours:
        x, y, w, h = cv2.boundingRect(contour)
        if h == 0:
            continue
        ratio = w / h
        area = w * h
        # La targa occupa almeno ~0,2% e al massimo ~15% della foto.
        if not (MIN_RATIO <= ratio <= MAX_RATIO):
            continue
        if not (image_area * 0.002 <= area <= image_area * 0.15):
            continue
        approx = cv2.approxPolyDP(contour, 0.03 * cv2.arcLength(contour, True), True)
        if not (4 <= len(approx) <= 8):
            continue
        # Una targa e' chiara: il riquadro deve essere piu' chiaro della media.
        patch = gray[y:y + h, x:x + w]
        brightness = float(patch.mean())
        if brightness < float(gray.mean()):
            continue
        candidates.append((brightness * area, (x, y, w, h)))

    candidates.sort(reverse=True)
    boxes = []
    for _, box in candidates:
        if all(_overlap(box, other) < 0.5 for other in boxes):
            boxes.append(box)
        if len(boxes) >= max_boxes:
            break
    elapsed_ms = (time.perf_counter() - started) * 1000
    return boxes, width, height, elapsed_ms


def draw_boxes(jpeg_bytes: bytes, boxes) -> bytes:
    """Restituisce un JPEG ridotto con i riquadri disegnati."""
    import cv2
    import numpy as np

    image = cv2.imdecode(np.frombuffer(jpeg_bytes, np.uint8), cv2.IMREAD_COLOR)
    height, width = image.shape[:2]
    if width > WORK_WIDTH:
        image = cv2.resize(image, (WORK_WIDTH, int(height * WORK_WIDTH / width)))
    for index, (x, y, w, h) in enumerate(boxes):
        color = (0, 220, 0) if index == 0 else (0, 200, 255)
        cv2.rectangle(image, (x, y), (x + w, y + h), color, 4)
    small = cv2.resize(image, (640, int(image.shape[0] * 640 / image.shape[1])))
    ok, encoded = cv2.imencode(".jpg", small, [cv2.IMWRITE_JPEG_QUALITY, 80])
    if not ok:
        raise ValueError("codifica JPEG non riuscita")
    return encoded.tobytes()


def _overlap(a, b) -> float:
    ax, ay, aw, ah = a
    bx, by, bw, bh = b
    ix = max(0, min(ax + aw, bx + bw) - max(ax, bx))
    iy = max(0, min(ay + ah, by + bh) - max(ay, by))
    inter = ix * iy
    smaller = min(aw * ah, bw * bh) or 1
    return inter / smaller
