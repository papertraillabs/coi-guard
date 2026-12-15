"""Hybrid ACORD 25 extractor: instant heuristic text parsing with visual/OCR fallback."""

import logging
from pathlib import Path

import httpx

from app.core.config import settings
from app.schemas.acord25 import ACORD25Extraction
from app.services.extractor.base import CertificateExtractor
from app.services.extractor.llm import OllamaExtractor, OpenAIExtractor
from app.services.extractor.ocr import LocalOCRExtractor
from app.services.extractor.regex_text import HeuristicACORD25Extractor

logger = logging.getLogger(__name__)


def _needs_visual_fallback(extraction: ACORD25Extraction) -> bool:
    flags = set(extraction.low_confidence_fields)
    if flags & {"scanned_pdf_no_text_layer", "garbled_font_encoding_use_vision"}:
        return True
    if not extraction.policies:
        return True
    # If GL exists without each_occurrence, font encoding likely corrupted the primary limit cell.
    for pol in extraction.policies:
        if pol.policy_type == "GL" and "each_occurrence" not in pol.limits:
            return True
    return False


def _score_extraction(ext: ACORD25Extraction) -> int:
    score = len(ext.policies) * 10
    score += sum(len(p.limits) * 2 + (2 if p.expiration_date else 0) for p in ext.policies)
    score += 3 if ext.insured_name else 0
    score += 3 if ext.certificate_holder else 0
    score += 1 if ext.producer_name else 0
    score -= len(ext.low_confidence_fields) * 2
    return score


def _ollama_is_reachable() -> bool:
    try:
        resp = httpx.get(f"{settings.ollama_base_url.rstrip('/')}/api/tags", timeout=0.4)
        return resp.status_code == 200
    except Exception:
        return False


class HybridACORD25Extractor(CertificateExtractor):
    """Uses fast offline text parsing first, escalating to Vision LLM or local OCR as needed."""

    name = "auto"

    def extract(self, pdf_path: Path) -> ACORD25Extraction:
        heuristic = HeuristicACORD25Extractor()
        primary = heuristic.extract(pdf_path)
        if not _needs_visual_fallback(primary):
            self.name = "auto:heuristic"
            return primary

        if settings.openai_api_key:
            try:
                self.name = "auto:openai"
                return OpenAIExtractor().extract(pdf_path)
            except Exception as exc:
                logger.warning("OpenAI fallback failed (%s); falling back to local OCR", exc)

        if _ollama_is_reachable():
            try:
                self.name = "auto:ollama"
                return OllamaExtractor().extract(pdf_path)
            except Exception as exc:
                logger.warning("Ollama fallback failed (%s); falling back to local OCR", exc)

        ocr_result = LocalOCRExtractor().extract(pdf_path)
        if _score_extraction(ocr_result) >= _score_extraction(primary):
            self.name = "auto:ocr"
            return ocr_result

        self.name = "auto:heuristic"
        return primary
