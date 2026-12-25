"""Download the lightweight offline Vosk English speech model (~40 MB).

Run:
    python scripts/download_vosk.py
"""

from __future__ import annotations

import shutil
import urllib.request
import zipfile
from pathlib import Path

MODEL_NAME = "vosk-model-small-en-us-0.15"
MODEL_URL = f"https://alphacephei.com/vosk/models/{MODEL_NAME}.zip"

ROOT_DIR = Path(__file__).resolve().parent.parent
MODELS_DIR = ROOT_DIR / "models"
TARGET_DIR = MODELS_DIR / MODEL_NAME
ZIP_PATH = MODELS_DIR / f"{MODEL_NAME}.zip"


def main() -> None:
    MODELS_DIR.mkdir(parents=True, exist_ok=True)
    if TARGET_DIR.exists():
        print(f"Vosk offline model already exists at: {TARGET_DIR}")
        return

    print(f"Downloading {MODEL_NAME} (~40 MB) from {MODEL_URL} ...")
    urllib.request.urlretrieve(MODEL_URL, ZIP_PATH)

    print("Extracting model...")
    with zipfile.ZipFile(ZIP_PATH, "r") as zf:
        zf.extractall(MODELS_DIR)

    if ZIP_PATH.exists():
        ZIP_PATH.unlink()

    if TARGET_DIR.exists():
        print(f"Done! Offline voice model ready at: {TARGET_DIR}")
    else:
        print("Warning: extracted folder name differed. Check contents of:", MODELS_DIR)
        print(list(MODELS_DIR.iterdir()))
        shutil.rmtree(ZIP_PATH, ignore_errors=True)


if __name__ == "__main__":
    main()
