"""Private evidence storage, content checks, and JPEG EXIF metadata stripping."""

import os
import re
from pathlib import Path

MAX_BYTES = 10 * 1024 * 1024
PDF_ACTIVE_CONTENT = re.compile(
    rb"/\s*(?:JavaScript|JS|OpenAction|AA|Launch|RichMedia|EmbeddedFile)\b",
    re.IGNORECASE,
)


def detect_content_type(data: bytes) -> str | None:
    if (
        data.startswith(b"%PDF-")
        and data.rstrip().endswith(b"%%EOF")
        and PDF_ACTIVE_CONTENT.search(data) is None
    ):
        return "application/pdf"
    if data.startswith(b"\x89PNG\r\n\x1a\n") and b"IEND" in data[-64:]:
        return "image/png"
    # Accept standard JPEGs including smartphone photos that carry trailing bytes after EOI.
    if data.startswith(b"\xff\xd8\xff") and b"\xff\xd9" in data[2:]:
        return "image/jpeg"
    if len(data) >= 12 and data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp"
    return None


def strip_jpeg_metadata(data: bytes) -> bytes:
    """Remove EXIF/XMP/IPTC/GPS (APP1-APP15) and COM segments from JPEG bytes.

    Preserves SOI, APP0 (JFIF), quantization/Huffman tables, SOF, SOS scan data,
    and EOI. If the stream is malformed, falls back to the original validated bytes.
    """
    if not data.startswith(b"\xff\xd8"):
        return data
    out = bytearray(b"\xff\xd8")
    i = 2
    n = len(data)
    while i < n:
        if data[i] != 0xFF:
            return data
        while i < n and data[i] == 0xFF:
            i += 1
        if i >= n:
            return data
        marker = data[i]
        i += 1
        # Standalone markers (TEM, RST0-RST7, SOI)
        if marker == 0x01 or 0xD0 <= marker <= 0xD8:
            out.extend((0xFF, marker))
            continue
        if marker == 0xD9:  # EOI
            out.extend((0xFF, marker))
            return bytes(out)
        if marker == 0xDA:  # Start of Scan: copy compressed entropy stream through EOI
            out.extend((0xFF, marker))
            if i + 2 > n:
                return data
            eoi = data.rfind(b"\xff\xd9")
            if eoi == -1 or eoi < i:
                return data
            out.extend(data[i : eoi + 2])
            return bytes(out)
        if i + 2 > n:
            return data
        seg_len = int.from_bytes(data[i : i + 2], "big")
        if seg_len < 2 or i + seg_len > n:
            return data
        # Strip APP1..APP15 (0xE1..0xEF, includes EXIF/GPS/XMP/ICC) and COM (0xFE)
        if (0xE1 <= marker <= 0xEF) or marker == 0xFE:
            i += seg_len
            continue
        out.extend((0xFF, marker))
        out.extend(data[i : i + seg_len])
        i += seg_len
    return bytes(out)


def sanitize_evidence_bytes(content_type: str, data: bytes) -> bytes:
    if content_type == "image/jpeg":
        return strip_jpeg_metadata(data)
    return data


def safe_filename(value: str) -> str:
    name = value.replace("\\", "/").rsplit("/", 1)[-1]
    name = re.sub(r"[\x00-\x1f\x7f]", "", name).strip(" .")
    return name[:255] or "attachment"


def stored_path(directory: Path, key: str) -> Path:
    if not re.fullmatch(r"[0-9a-f]{32}", key):
        raise ValueError("Invalid storage key")
    return directory / key


def write_private_file(directory: Path, key: str, data: bytes) -> Path:
    directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    path = stored_path(directory, key)
    descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    try:
        with os.fdopen(descriptor, "wb") as file:
            file.write(data)
            file.flush()
            os.fsync(file.fileno())
    except Exception:
        path.unlink(missing_ok=True)
        raise
    return path
