"""Offline Tesseract OCR for image frames and rendered PDF pages."""

from pathlib import Path
from statistics import mean

import tessdata
import tesserocr
from PIL import Image, ImageFilter, ImageOps, ImageSequence

from .types import Line, ParsedPage


def recognize(image: Image.Image, page: ParsedPage, dpi: int = 144) -> None:
    """Recognize text lines and undo preprocessing scale for each bounding box."""
    gray = ImageOps.grayscale(image)
    scale = 2 if max(gray.size) <= 1800 else 1
    if scale > 1:
        gray = gray.resize((gray.width * scale, gray.height * scale), Image.Resampling.LANCZOS)
    gray = ImageOps.autocontrast(gray).filter(ImageFilter.UnsharpMask(1.5 * scale, 180, 3))
    factor = (72 / dpi if page.bbox_unit == "pt" else 1) / scale
    level = tesserocr.RIL.TEXTLINE
    with tesserocr.PyTessBaseAPI(
        path=tessdata.data_path(), lang="eng", oem=tesserocr.OEM.LSTM_ONLY,
        psm=tesserocr.PSM.SINGLE_COLUMN,
    ) as api:
        api.SetImage(gray)
        api.SetSourceResolution(dpi * scale)
        if not api.Recognize():
            raise RuntimeError("Tesseract could not process this page")
        iterator = api.GetIterator()
        if iterator and not iterator.Empty(level):
            for line in tesserocr.iterate_level(iterator, level):
                text = line.GetUTF8Text(level).strip()
                if text:
                    page.lines.append(Line(
                        text=text, bbox=tuple(v * factor for v in line.BoundingBox(level)),
                        ocr_confidence=line.Confidence(level) / 100,
                    ))
    page.source = "ocr"
    page.text = "\n".join(line.text for line in page.lines)
    page.ocr_confidence = mean(line.ocr_confidence for line in page.lines) if page.lines else 0.0


def parse_image(path: Path, output: Path) -> list[ParsedPage]:
    """Create one PNG and OCR page per source image or TIFF frame."""
    pages = []
    with Image.open(path, formats=["PNG", "JPEG", "TIFF"]) as image:
        for number, frame in enumerate(ImageSequence.Iterator(image), 1):
            if frame.width * frame.height > Image.MAX_IMAGE_PIXELS:
                raise ValueError("Image frame too large")
            page = ParsedPage(page_number=number, source="ocr", bbox_unit="px",
                              image_path=f"page-{number}.png")
            oriented = ImageOps.exif_transpose(frame)
            if "A" in oriented.getbands() or "transparency" in oriented.info:
                rgba = oriented.convert("RGBA")
                rgb = Image.new("RGB", rgba.size, "white")
                rgb.paste(rgba, mask=rgba.getchannel("A"))
            else:
                rgb = oriented.convert("RGB")
            rgb.save(output / page.image_path)
            recognize(rgb, page)
            pages.append(page)
    return pages
