"""Pluggable ACORD 25 certificate extractors."""

from app.core.config import settings
from app.services.extractor.base import CertificateExtractor
from app.services.extractor.hybrid import HybridACORD25Extractor
from app.services.extractor.llm import OllamaExtractor, OpenAIExtractor
from app.services.extractor.ocr import LocalOCRExtractor
from app.services.extractor.regex_text import HeuristicACORD25Extractor


def get_extractor(provider: str = "") -> CertificateExtractor:
    """Instantiate the configured ACORD 25 extractor adapter."""
    selected = (provider or settings.extractor_provider).lower()
    if selected == "openai":
        return OpenAIExtractor()
    if selected == "ollama":
        return OllamaExtractor()
    if selected == "heuristic":
        return HeuristicACORD25Extractor()
    if selected == "ocr":
        return LocalOCRExtractor()
    return HybridACORD25Extractor()


__all__ = [
    "CertificateExtractor",
    "HeuristicACORD25Extractor",
    "HybridACORD25Extractor",
    "LocalOCRExtractor",
    "OllamaExtractor",
    "OpenAIExtractor",
    "get_extractor",
]
