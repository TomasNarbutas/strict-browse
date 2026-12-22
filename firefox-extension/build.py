from pathlib import Path
import sys
from typing import Final
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

RUNTIME_FILES: Final = (
    "manifest.json",
    "background.js",
    "content.js",
    "content.css",
    "youtube.js",
    "playback.js",
    "youtube-content.js",
)

if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit("Usage: python3 firefox-extension/build.py OUTPUT.xpi (unsigned)")
    source = Path(__file__).resolve().parent
    with ZipFile(sys.argv[1], "w") as archive:
        for name in RUNTIME_FILES:
            entry = ZipInfo(name, date_time=(1980, 1, 1, 0, 0, 0))
            entry.create_system = 3
            entry.external_attr = 0o100644 << 16
            archive.writestr(
                entry, (source / name).read_bytes(),
                compress_type=ZIP_DEFLATED, compresslevel=9,
            )
