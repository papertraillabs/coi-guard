"""LLM-backed ACORD 25 extractors (OpenAI Vision / local Ollama)."""

import base64
import json
from pathlib import Path
from typing import List

import httpx
import pymupdf

from app.core.config import settings
from app.schemas.acord25 import ACORD25Extraction
from app.services.extractor.base import CertificateExtractor

_EXTRACTION_PROMPT = (
    "Extract all ACORD 25 Certificate of Liability Insurance fields into valid JSON matching "
    "this schema keys: insured_name, producer_name, producer_email, certificate_holder, "
    "certificate_date (YYYY-MM-DD), description_of_operations, low_confidence_fields (list), "
    "and policies (list of objects with policy_type in "
    "[GL, AUTO, UMBRELLA, WORKERS_COMP, CARGO, OTHER], insurer_name, policy_number, "
    "effective_date (YYYY-MM-DD), expiration_date (YYYY-MM-DD), additional_insured_checked (bool), "
    "subrogation_waived_checked (bool), limits (dict of snake_case limit names to integer USD)). "
    "Return JSON only."
)


def _render_pdf_pages_base64(pdf_path: Path, max_pages: int = 2) -> List[str]:
    images: List[str] = []
    with pymupdf.open(pdf_path) as doc:
        for page in doc[:max_pages]:
            pix = page.get_pixmap(dpi=150)
            images.append(base64.b64encode(pix.tobytes("png")).decode("ascii"))
    return images


class OpenAIExtractor(CertificateExtractor):
    """Extracts ACORD 25 fields via OpenAI chat completions with page images."""

    name = "openai"

    def extract(self, pdf_path: Path) -> ACORD25Extraction:
        if not settings.openai_api_key:
            raise RuntimeError("OPENAI_API_KEY is required when EXTRACTOR_PROVIDER=openai")

        content: List[dict] = [{"type": "text", "text": _EXTRACTION_PROMPT}]
        for b64_img in _render_pdf_pages_base64(pdf_path):
            content.append(
                {
                    "type": "image_url",
                    "image_url": {"url": f"data:image/png;base64,{b64_img}"},
                }
            )

        resp = httpx.post(
            "https://api.openai.com/v1/chat/completions",
            headers={"Authorization": f"Bearer {settings.openai_api_key}"},
            json={
                "model": settings.openai_model,
                "response_format": {"type": "json_object"},
                "messages": [{"role": "user", "content": content}],
                "temperature": 0,
            },
            timeout=60.0,
        )
        resp.raise_for_status()
        payload = json.loads(resp.json()["choices"][0]["message"]["content"])
        return ACORD25Extraction.model_validate(payload)


class OllamaExtractor(CertificateExtractor):
    """Local-only vision extraction via Ollama (no data leaves the host)."""

    name = "ollama"

    def extract(self, pdf_path: Path) -> ACORD25Extraction:
        images = _render_pdf_pages_base64(pdf_path)
        resp = httpx.post(
            f"{settings.ollama_base_url.rstrip('/')}/api/chat",
            json={
                "model": settings.ollama_model,
                "format": "json",
                "stream": False,
                "messages": [
                    {
                        "role": "user",
                        "content": _EXTRACTION_PROMPT,
                        "images": images,
                    }
                ],
            },
            timeout=120.0,
        )
        resp.raise_for_status()
        payload = json.loads(resp.json()["message"]["content"])
        return ACORD25Extraction.model_validate(payload)
