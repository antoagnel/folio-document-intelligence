"""Bound multipart uploads and inspect format markers without executing content."""

from io import BytesIO
from pathlib import Path
from typing import BinaryIO
from zipfile import ZipFile

from defusedxml import ElementTree
from fastapi import HTTPException, UploadFile
from PIL import Image
from pypdf import PdfReader
from starlette.types import ASGIApp, Message, Receive, Scope, Send

_OFFICE = {
    "docx": ("word/document.xml", "wordprocessingml.document"),
    "xlsx": ("xl/workbook.xml", "spreadsheetml.sheet"),
}
_MIME = {
    "pdf": "application/pdf",
    **{ext: f"application/vnd.openxmlformats-officedocument.{kind}" for ext, (_, kind) in _OFFICE.items()},
    "png": "image/png", "jpg": "image/jpeg", "jpeg": "image/jpeg",
    "tif": "image/tiff", "tiff": "image/tiff",
}


class UploadLimit:
    """Cap the request stream before multipart spooling, including chunked bodies."""

    def __init__(self, app: ASGIApp, limit: int) -> None:
        self.app = app
        self.limit = limit

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http" or scope["method"] != "POST":
            await self.app(scope, receive, send)
            return
        remaining = self.limit + 64 * 1024  # multipart headers and form fields

        async def bounded_receive() -> Message:
            nonlocal remaining
            message = await receive()
            remaining -= len(message.get("body", b""))
            if remaining < 0:
                raise HTTPException(413, "Upload exceeds the configured size limit.")
            return message

        await self.app(scope, bounded_receive, send)


def _office_matches(stream: BinaryIO, ext: str) -> bool:
    part, _ = _OFFICE[ext]
    if stream.read(4) != b"PK\x03\x04":
        return False
    with ZipFile(stream) as archive:
        names = archive.namelist()
        if len(names) > 10000 or sum(i.file_size for i in archive.infolist()) > 128 * 1024**2:
            return False
        if len({n.casefold() for n in names}) != len(names) or any(
            n.startswith("/") or "\\" in n or ":" in n or ".." in n.split("/")
            or n.lower().endswith("vbaproject.bin") for n in names
        ):
            return False
        if archive.getinfo("[Content_Types].xml").file_size > 1024**2:
            return False
        types = ElementTree.fromstring(archive.read("[Content_Types].xml"), forbid_dtd=True)
        if any("vba" in node.get("ContentType", "").lower()
               or "macroenabled" in node.get("ContentType", "").lower() for node in types):
            return False
        if not any(
            node.get("PartName") == "/" + part
            and node.get("ContentType") == _MIME[ext] + ".main+xml"
            for node in types
        ):
            return False
        # Read only enough of the main XML part to identify its root element.
        with archive.open(part) as source:
            prefix = source.read(64 * 1024)
        _, root = next(ElementTree.iterparse(BytesIO(prefix), events=("start",), forbid_dtd=True))
        return root.tag.split("}")[-1] == Path(part).stem


def _matches(stream: BinaryIO, ext: str) -> bool:
    if ext == "pdf":
        if stream.read(5) != b"%PDF-":
            return False
        stream.seek(0)
        reader = PdfReader(stream, strict=True)
        return reader.is_encrypted or "/Pages" in reader.root_object
    if ext in _OFFICE:
        return _office_matches(stream, ext)
    fmt = _MIME[ext].split("/")[1].upper()
    with Image.open(stream, formats=[fmt]) as image:
        if image.width * image.height > Image.MAX_IMAGE_PIXELS:
            return False
        image.verify()
    if fmt == "JPEG":
        stream.seek(-2, 2)
        return stream.read() == b"\xff\xd9"
    return True


def validate_upload(file: UploadFile, limit: int) -> str:
    """Check actual bytes, filename, MIME and format, leaving the stream rewound."""
    size = file.file.seek(0, 2)
    file.file.seek(0)
    if not size:
        raise HTTPException(400, "Empty file.")
    if size > limit:
        raise HTTPException(413, "Upload exceeds the configured size limit.")
    name = file.filename or ""
    if len(name) > 255 or any(ch in "/\\:" or ord(ch) < 32 for ch in name):
        raise HTTPException(400, "Invalid filename.")
    ext = Path(name).suffix.lower().lstrip(".")
    mime = (file.content_type or "").partition(";")[0].strip().lower()
    if ext not in _MIME or mime not in ("", "application/octet-stream", _MIME[ext]):
        raise HTTPException(415, "Unsupported extension or mismatched media type.")
    try:
        valid = _matches(file.file, ext)
    except Exception as exc:
        # File readers raise different errors on malformed input. Don't expose internals.
        raise HTTPException(415, "Invalid file content.") from exc
    finally:
        file.file.seek(0)
    if not valid:
        raise HTTPException(415, "File content does not match the extension.")
    return ext
