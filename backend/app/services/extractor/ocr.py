"""Offline local OCR extractor for scanned and garbled-font ACORD 25 PDFs."""

import shutil
import subprocess
import tempfile
from functools import lru_cache
from pathlib import Path
from typing import List, Optional, Tuple

import pymupdf

from app.schemas.acord25 import ACORD25Extraction
from app.services.extractor.base import CertificateExtractor
from app.services.extractor.regex_text import HeuristicACORD25Extractor


@lru_cache(maxsize=1)
def _get_rapid_ocr():
    from rapidocr_onnxruntime import RapidOCR

    return RapidOCR()


def _group_boxes_to_lines(boxes: List[Tuple[float, float, float, str]]) -> str:
    """Group (x0, y_mid, height, text) OCR boxes into reading-order lines."""
    if not boxes:
        return ""
    sorted_boxes = sorted(boxes, key=lambda b: (b[1], b[0]))
    lines: List[List[Tuple[float, float, float, str]]] = []

    for item in sorted_boxes:
        _, y_mid, height, _ = item
        if not lines:
            lines.append([item])
            continue
        prev_y = sum(b[1] for b in lines[-1]) / len(lines[-1])
        tol = max(height * 0.65, 8.0)
        if abs(y_mid - prev_y) <= tol:
            lines[-1].append(item)
        else:
            lines.append([item])

    rendered_lines: List[str] = []
    for line in lines:
        line.sort(key=lambda b: b[0])
        rendered_lines.append("  ".join(b[3].strip() for b in line if b[3].strip()))
    return "\n".join(rendered_lines)


def _ocr_with_rapidocr(img_bytes: bytes, page_width_px: int) -> Tuple[str, str]:
    ocr = _get_rapid_ocr()
    result, _ = ocr(img_bytes)
    if not result:
        return "", ""

    all_boxes: List[Tuple[float, float, float, str]] = []
    left_boxes: List[Tuple[float, float, float, str]] = []
    left_cutoff = page_width_px * 0.46

    for polygon, text, _score in result:
        xs = [pt[0] for pt in polygon]
        ys = [pt[1] for pt in polygon]
        x0 = min(xs)
        y_mid = (min(ys) + max(ys)) / 2.0
        height = max(ys) - min(ys)
        box = (x0, y_mid, height, text)
        all_boxes.append(box)
        if x0 < left_cutoff:
            left_boxes.append(box)

    return _group_boxes_to_lines(all_boxes), _group_boxes_to_lines(left_boxes)


def _ocr_with_tesseract(img_bytes: bytes) -> Optional[str]:
    if not shutil.which("tesseract"):
        return None
    with tempfile.NamedTemporaryFile(suffix=".png", delete=True) as tmp:
        tmp.write(img_bytes)
        tmp.flush()
        proc = subprocess.run(
            ["tesseract", tmp.name, "stdout", "--psm", "6"],
            capture_output=True,
            text=True,
            timeout=30,
        )
        return proc.stdout if proc.returncode == 0 else None


class LocalOCRExtractor(CertificateExtractor):
    """Renders PDF pages to images and extracts ACORD 25 fields completely offline."""

    name = "ocr"

    def extract(self, pdf_path: Path) -> ACORD25Extraction:
        full_pages: List[str] = []
        left_col_page0: Optional[str] = None

        with pymupdf.open(pdf_path) as doc:
            for idx, page in enumerate(doc[:2]):
                pix = page.get_pixmap(dpi=180)
                img_bytes = pix.tobytes("png")
                try:
                    page_text, page_left = _ocr_with_rapidocr(img_bytes, pix.width)
                except Exception:
                    page_text = _ocr_with_tesseract(img_bytes) or ""
                    page_left = ""
                if page_text:
                    full_pages.append(page_text)
                if idx == 0 and page_left:
                    left_col_page0 = page_left

        combined = "\n".join(full_pages)
        extraction = HeuristicACORD25Extractor().extract_from_text(
            combined,
            left_column_text=left_col_page0,
        )
        if not combined.strip():
            extraction.low_confidence_fields.append("ocr_failed_or_empty")
        return extraction
