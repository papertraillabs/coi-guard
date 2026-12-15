"""Base interface for ACORD 25 certificate extractors."""

from abc import ABC, abstractmethod
from pathlib import Path

from app.schemas.acord25 import ACORD25Extraction


class CertificateExtractor(ABC):
    """Abstract adapter turning a COI PDF into structured ACORD 25 JSON."""

    name: str = "base"

    @abstractmethod
    def extract(self, pdf_path: Path) -> ACORD25Extraction:
        """Parse an ACORD 25 PDF file and return structured policy details."""
