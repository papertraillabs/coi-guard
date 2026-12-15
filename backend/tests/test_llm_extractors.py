"""Mocked unit tests for OpenAI/Ollama vision extractors and hybrid fallback."""

import json
from pathlib import Path

import httpx
import pymupdf
import pytest

from app.core.config import settings
from app.services.extractor import get_extractor
from app.services.extractor.llm import OllamaExtractor, OpenAIExtractor


def _make_blank_image_pdf(path: Path) -> Path:
    src = pymupdf.open()
    src.new_page().insert_text((40, 48), "ACORD 25 SCANNED TEST", fontsize=12)
    pix = src[0].get_pixmap(dpi=100)
    src.close()

    doc = pymupdf.open()
    page = doc.new_page()
    page.insert_image(page.rect, pixmap=pix)
    doc.save(path)
    doc.close()
    return path


class _DummyResponse:
    def __init__(self, payload: dict):
        self._payload = payload

    def raise_for_status(self) -> None:
        return None

    def json(self) -> dict:
        return self._payload


_SAMPLE_EXTRACTION_JSON = {
    "insured_name": "Vision Roofers LLC",
    "producer_name": "Summit Brokerage",
    "certificate_holder": "Apex General Contractors Inc",
    "certificate_date": "2026-12-01",
    "description_of_operations": "Additional Insured per contract.",
    "low_confidence_fields": [],
    "policies": [
        {
            "policy_type": "GL",
            "policy_number": "GL-555",
            "effective_date": "2026-01-01",
            "expiration_date": "2027-06-01",
            "additional_insured_checked": True,
            "subrogation_waived_checked": False,
            "limits": {"each_occurrence": 1000000, "general_aggregate": 2000000},
        }
    ],
}


def test_openai_extractor_requires_api_key(tmp_path: Path, monkeypatch):
    monkeypatch.setattr(settings, "openai_api_key", None)
    pdf_path = _make_blank_image_pdf(tmp_path / "scan.pdf")
    with pytest.raises(RuntimeError, match="OPENAI_API_KEY"):
        OpenAIExtractor().extract(pdf_path)


def test_openai_extractor_parses_mocked_response(tmp_path: Path, monkeypatch):
    monkeypatch.setattr(settings, "openai_api_key", "sk-test-key")
    pdf_path = _make_blank_image_pdf(tmp_path / "scan.pdf")
    captured = {}

    def _fake_post(url, *, headers=None, json=None, timeout=None):
        captured["url"] = url
        captured["headers"] = headers
        captured["json"] = json
        return _DummyResponse(
            {"choices": [{"message": {"content": _dump_json(_SAMPLE_EXTRACTION_JSON)}}]}
        )

    monkeypatch.setattr(httpx, "post", _fake_post)
    result = OpenAIExtractor().extract(pdf_path)
    assert captured["url"] == "https://api.openai.com/v1/chat/completions"
    assert captured["headers"]["Authorization"] == "Bearer sk-test-key"
    assert result.insured_name == "Vision Roofers LLC"
    assert result.policies[0].limits["each_occurrence"] == 1_000_000


def test_ollama_extractor_parses_mocked_response(tmp_path: Path, monkeypatch):
    monkeypatch.setattr(settings, "ollama_base_url", "http://localhost:11434")
    pdf_path = _make_blank_image_pdf(tmp_path / "scan.pdf")
    captured = {}

    def _fake_post(url, *, json=None, timeout=None):
        captured["url"] = url
        captured["json"] = json
        return _DummyResponse({"message": {"content": _dump_json(_SAMPLE_EXTRACTION_JSON)}})

    monkeypatch.setattr(httpx, "post", _fake_post)
    result = OllamaExtractor().extract(pdf_path)
    assert captured["url"] == "http://localhost:11434/api/chat"
    assert len(captured["json"]["messages"][0]["images"]) == 1
    assert result.certificate_holder == "Apex General Contractors Inc"


def test_auto_extractor_falls_back_to_ocr_if_openai_errors(tmp_path: Path, monkeypatch):
    monkeypatch.setattr(settings, "openai_api_key", "sk-test-key")
    pdf_path = _make_blank_image_pdf(tmp_path / "scan.pdf")

    def _boom(*_args, **_kwargs):
        raise httpx.ConnectError("simulated outage")

    monkeypatch.setattr(httpx, "post", _boom)
    monkeypatch.setattr(httpx, "get", _boom)

    ext = get_extractor("auto")
    res = ext.extract(pdf_path)
    assert ext.name == "auto:ocr"
    assert isinstance(res.low_confidence_fields, list)


def _dump_json(obj: dict) -> str:
    return json.dumps(obj)
