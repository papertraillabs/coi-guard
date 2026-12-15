"""Offline PyMuPDF + regex heuristic extractor for digital and OCR'd ACORD 25 PDFs."""

import re
from datetime import date, datetime
from pathlib import Path
from typing import Dict, List, Optional, Tuple

import pymupdf

from app.schemas.acord25 import ACORD25Extraction, ExtractedPolicy, PolicyType
from app.services.extractor.base import CertificateExtractor

_DATE_FORMATS = ("%m/%d/%Y", "%m/%d/%y", "%Y-%m-%d")

_POLICY_SECTION_PATTERNS: Tuple[Tuple[PolicyType, re.Pattern[str]], ...] = (
    (
        "GL",
        re.compile(r"COMMER(?:CI|IC)AL\s*GENERAL\s*LIABILITY|GENERAL\s*LIABILITY", re.IGNORECASE),
    ),
    ("AUTO", re.compile(r"AUTOMOBILE\s*LIABILITY|AUTO\s*LIABILITY", re.IGNORECASE)),
    ("UMBRELLA", re.compile(r"UMBRELLA\s*LIAB|EXCESS\s*LIAB", re.IGNORECASE)),
    (
        "WORKERS_COMP",
        re.compile(r"WORKERS['\u2019]?\s*COMPENSATION|WORKERS['\u2019]?\s*COMP", re.IGNORECASE),
    ),
    ("CARGO", re.compile(r"MOTOR\s*TRUCK\s*CARGO|CARGO\s*LIABILITY", re.IGNORECASE)),
)

_BOILERPLATE_LINE_RE = re.compile(
    r"^(?:CANCELLATION|AUTHORIZED\s+REPRESENTATIVE|ACORD\s+25|©|Page\s+\d+|"
    r"THIS\s+CERTIFICATE\s+IS\s+ISSUED|CONFERS\s+NO\s+RIGHTS|"
    r"SHOULD\s+ANY\s+OF\s+THE|BEFORE\s+THE\s+EXPIRATION|IN\s+ACCORDANCE\s+WITH|"
    r"INSURER\(S\)|INSURER\s+[A-F]\s*:|CONTACT|NAME\s*:|PHONE|FAX|E-?MAIL|"
    r"\(A/C|ADDITIONAL\s+INSURED\s*;)",
    re.IGNORECASE,
)

_SECTION_BOUNDARY_RE = re.compile(
    r"^(?:PRODUCER|INSUR(?:ED|FN)|COVERAGES|CERTIFICATE\s+HOLDER|DESCRIPTION\s+OF\s+OPERATIONS|"
    r"CANCELLATION|ACORD\s+25|©|AUTHORIZED\s+REPRESENTATIVE|THIS\s+CERTIFICATE\s+IS\s+ISSUED|"
    r"INSURER\s+[A-F]\s*:)",
    re.IGNORECASE,
)

_OVERLAP_PROSE_RE = re.compile(
    r"\b(?:shall\s+be|excess\s+and\s+noncontributory|endorsement|written\s+contract|"
    r"policies\s+described|insurer\s+letter|provide\s+brief\s+description|policies\.)",
    re.IGNORECASE,
)


def _parse_date(raw: Optional[str]) -> Optional[date]:
    if not raw:
        return None
    cleaned = raw.strip()
    for fmt in _DATE_FORMATS:
        try:
            return datetime.strptime(cleaned, fmt).date()
        except ValueError:
            continue
    return None


def _parse_money(raw: str) -> Optional[int]:
    digits = re.sub(r"[^\d]", "", raw)
    if not digits or len(digits) < 3:
        return None
    return int(digits)


def _looks_garbled_ascii(value: Optional[str]) -> bool:
    if not value:
        return False
    # Detect Caesar-shifted / broken font encodings like "%URNHU 1DPH" or "3URIHVVLRQDO".
    if re.search(r"(?:^|\s)[%\\][^0-9\s]", value):
        return True
    tokens = value.split()
    weird = sum(1 for t in tokens if re.search(r"\d[A-Z]{2,}|[A-Z]{2,}\d[A-Z]{2,}", t))
    return bool(tokens) and (weird / len(tokens) >= 0.4)


def _extract_labeled_block(
    text: str, label_regex: str, *, pick_last: bool = False
) -> Optional[str]:
    """Extract the value line immediately following a section heading."""
    pattern = re.compile(
        rf"^[ \t]*{label_regex}[ \t]*(?:[:\-][ \t]*([^\n]+)|[ \t]*([^\n]*))(?=\n|$)",
        re.IGNORECASE | re.MULTILINE,
    )
    matches = list(pattern.finditer(text))
    if not matches:
        return None

    chosen = matches[-1] if pick_last else matches[0]
    inline_val = chosen.group(1) or chosen.group(2)
    if inline_val:
        candidate = inline_val.strip()
        if (
            candidate
            and not _BOILERPLATE_LINE_RE.match(candidate)
            and not _OVERLAP_PROSE_RE.search(candidate)
        ):
            return candidate

    tail = text[chosen.start() :].splitlines()[1:8]
    for line in tail:
        stripped = line.strip()
        if not stripped:
            continue
        if _SECTION_BOUNDARY_RE.match(stripped):
            return None
        if _BOILERPLATE_LINE_RE.match(stripped) or _OVERLAP_PROSE_RE.search(stripped):
            continue
        return stripped
    return None


def _extract_certificate_date(text: str) -> Optional[date]:
    header = "\n".join(text.splitlines()[:15])
    direct = re.search(
        r"DATE\s*(?:\(MM/DD/[YI]YYY\))?\s*[:\-]?\s*(\d{1,2}/\d{1,2}/\d{2,4}|\d{4}-\d{2}-\d{2})",
        header,
        re.IGNORECASE,
    )
    if direct:
        return _parse_date(direct.group(1))

    lines = header.splitlines()
    for idx, line in enumerate(lines):
        if "DATE" in line.upper():
            window = " ".join(lines[idx : idx + 3])
            m = re.search(r"(\d{1,2}/\d{1,2}/\d{2,4}|\d{4}-\d{2}-\d{2})", window)
            if m:
                return _parse_date(m.group(1))
    return None


def _extract_limits_for_section(policy_type: PolicyType, section: str) -> Dict[str, int]:
    limits: Dict[str, int] = {}
    if policy_type == "GL":
        patterns = {
            "each_occurrence": r"EACH\s*OCCURR?ENCE[^\d\n]{0,25}\$?\s*([\d,]{3,})",
            "damage_to_rented_premises": (
                r"DAMAGE\s*TO\s*RENTED(?:\s*PREMISES)?[^\d\n]*\$\s*([\d,]{3,})"
            ),
            "med_exp": r"MED\s*EXP[^\d\n]*\$?\s*([\d,]{3,})",
            "personal_adv_injury": r"PERSONAL\s*&\s*ADV\s*INJURY[^\d\n]*\$?\s*([\d,]{3,})",
            "general_aggregate": r"GENERAL\s*AGGREGATE[^\d\n]{0,25}\$?\s*([\d,]{3,})",
            "products_comp_op_agg": r"PRODUCTS\s*-\s*COMP/OP\s*AGG[^\d\n]*\$?\s*([\d,]{3,})",
        }
    elif policy_type == "AUTO":
        patterns = {
            "combined_single_limit": r"COMBINED\s*SINGLE\s*LIMIT[^\d\n]*\$?\s*([\d,]{3,})",
            "bodily_injury_per_person": (
                r"BODILY\s*INJURY\s*\(Per\s*person\)[^\d\n]*\$?\s*([\d,]{3,})"
            ),
            "property_damage": r"PROPERTY\s*DAMAGE[^\d\n]*\$?\s*([\d,]{3,})",
        }
    elif policy_type == "UMBRELLA":
        patterns = {
            "each_occurrence": r"EACH\s*OCCURR?ENCE[^\d\n]{0,25}\$?\s*([\d,]{3,})",
            "aggregate": r"AGGREGATE[^\d\n]{0,25}\$?\s*([\d,]{3,})",
        }
    elif policy_type == "WORKERS_COMP":
        patterns = {
            "el_each_accident": r"E\.?L\.?\s*EACH\s*ACCIDENT[^\d\n]*\$?\s*([\d,]{3,})",
            "el_disease_ea_employee": (
                r"E\.?L\.?\s*DISEASE\s*-\s*EA\s*EMPLOYEE[^\d\n]*\$?\s*([\d,]{3,})"
            ),
            "el_disease_policy_limit": (
                r"E\.?L\.?\s*DISEASE\s*-\s*POLICY\s*LIMIT[^\d\n]*\$?\s*([\d,]{3,})"
            ),
        }
    else:
        patterns = {
            "limit": r"LIMIT\s*[:\-]?\s*\$?\s*([\d,]{3,})",
        }

    for key, regex in patterns.items():
        match = re.search(regex, section, re.IGNORECASE)
        if match:
            value = _parse_money(match.group(1))
            if value is not None:
                limits[key] = value
    return limits


def _coverages_slice(text: str) -> str:
    start_match = re.search(
        r"^[ \t]*(?:COVERAGES|TYPE\s+OF\s+INSURANCE)\b",
        text,
        re.IGNORECASE | re.MULTILINE,
    )
    start_idx = start_match.start() if start_match else 0

    end_match = re.search(
        r"^[ \t]*(?:DESCRIPTION\s+OF\s+OPERATIONS|CERTIFICATE\s+HOLDER\b|CANCELLATION\b)",
        text[start_idx:],
        re.IGNORECASE | re.MULTILINE,
    )
    end_idx = start_idx + end_match.start() if end_match else len(text)
    return text[start_idx:end_idx]


def _extract_cargo_from_description(description: Optional[str]) -> Optional[ExtractedPolicy]:
    """Capture Motor Truck Cargo remarks often placed in Description of Operations."""
    if not description or not re.search(r"CARGO", description, re.IGNORECASE):
        return None
    limit_match = re.search(r"CARGO[^\n]{0,120}\$\s*([\d,]{3,})", description, re.IGNORECASE)
    if not limit_match:
        return None
    limit_val = _parse_money(limit_match.group(1))
    if limit_val is None:
        return None

    date_pair = re.search(
        r"(\d{1,2}/\d{1,2}/\d{2,4}|\d{4}-\d{2}-\d{2})\s*(?:-|to|\s)\s*"
        r"(\d{1,2}/\d{1,2}/\d{2,4}|\d{4}-\d{2}-\d{2})",
        description,
    )
    exp_only = re.search(
        r"(?:EXP|EXPIRES|EXPIRATION)\s*[:\-]?\s*(\d{1,2}/\d{1,2}/\d{2,4}|\d{4}-\d{2}-\d{2})",
        description,
        re.IGNORECASE,
    )
    eff_date = _parse_date(date_pair.group(1)) if date_pair else None
    exp_date = (
        _parse_date(date_pair.group(2))
        if date_pair
        else (_parse_date(exp_only.group(1)) if exp_only else None)
    )
    return ExtractedPolicy(
        policy_type="CARGO",
        effective_date=eff_date,
        expiration_date=exp_date,
        limits={"limit": limit_val},
    )


class HeuristicACORD25Extractor(CertificateExtractor):
    """Extracts structured fields from digital ACORD 25 PDFs without external API calls."""

    name = "heuristic"

    def extract_from_text(
        self, text: str, *, left_column_text: Optional[str] = None
    ) -> ACORD25Extraction:
        """Parse extracted PDF text directly (useful for testing without a PDF)."""
        low_confidence: List[str] = []

        label_source = left_column_text if left_column_text is not None else text
        insured_name = _extract_labeled_block(label_source, r"INSUR(?:ED|FN)")
        producer_name = _extract_labeled_block(label_source, r"PRODUCER")
        holder = _extract_labeled_block(label_source, r"CERTIFICATE\s+HOLDER", pick_last=True)

        email_match = re.search(r"[\w.+-]+@[\w-]+\.[\w.-]+", text)
        producer_email = email_match.group(0) if email_match else None
        certificate_date = _extract_certificate_date(text)

        desc_match = re.search(
            r"DESCRIPTION\s+OF\s+OPERATIONS[^\n]*\n(.*?)"
            r"(?:^[ \t]*CERTIFICATE\s+HOLDER\s*(?:[:\-]|$)|^[ \t]*CANCELLATION\b|\Z)",
            text,
            re.IGNORECASE | re.DOTALL | re.MULTILINE,
        )
        description = desc_match.group(1).strip() if desc_match else None

        if not insured_name:
            low_confidence.append("insured_name")
        if not holder:
            low_confidence.append("certificate_holder")
        if _looks_garbled_ascii(producer_name) or _looks_garbled_ascii(insured_name):
            low_confidence.append("garbled_font_encoding_use_vision")

        cov_text = _coverages_slice(text)

        # Locate policy blocks in COVERAGES and collapse duplicate same-type sub-headings.
        raw_matches: List[Tuple[int, PolicyType]] = []
        for policy_type, pattern in _POLICY_SECTION_PATTERNS:
            for found in pattern.finditer(cov_text):
                raw_matches.append((found.start(), policy_type))
        raw_matches.sort(key=lambda item: item[0])

        matches: List[Tuple[int, PolicyType]] = []
        for pos, policy_type in raw_matches:
            if matches and matches[-1][1] == policy_type:
                continue
            matches.append((pos, policy_type))

        policies: List[ExtractedPolicy] = []
        for idx, (start_pos, policy_type) in enumerate(matches):
            end_pos = matches[idx + 1][0] if idx + 1 < len(matches) else len(cov_text)
            section = cov_text[start_pos:end_pos]

            date_pair = re.search(
                r"(\d{1,2}/\d{1,2}/\d{2,4}|\d{4}-\d{2}-\d{2})\s+"
                r"(\d{1,2}/\d{1,2}/\d{2,4}|\d{4}-\d{2}-\d{2})",
                section,
            )
            eff_date = _parse_date(date_pair.group(1)) if date_pair else None
            exp_date = _parse_date(date_pair.group(2)) if date_pair else None

            pol_num_match = re.search(
                r"(?:POLICY\s*(?:NUMBER|NO\.?|#)\s*[:\-]?\s*)([A-Z0-9\-]{4,})",
                section,
                re.IGNORECASE,
            )
            policy_number = pol_num_match.group(1) if pol_num_match else None

            insurer_match = re.search(
                r"(?:INSURER\s*[A-F]?\s*[:\-]\s*)([^\n]+)",
                section,
                re.IGNORECASE,
            )
            insurer_name = insurer_match.group(1).strip() if insurer_match else None

            addl_checked = bool(
                re.search(r"ADDL\s*INSD\s*[:\-]?\s*(?:Y|YES|X|TRUE|\[X\])", section, re.IGNORECASE)
            )
            subr_checked = bool(
                re.search(r"SUBR\s*WVD\s*[:\-]?\s*(?:Y|YES|X|TRUE|\[X\])", section, re.IGNORECASE)
            )

            limits = _extract_limits_for_section(policy_type, section)
            has_content = any([eff_date, exp_date, policy_number, limits])
            if not has_content:
                continue

            policies.append(
                ExtractedPolicy(
                    policy_type=policy_type,
                    insurer_name=insurer_name,
                    policy_number=policy_number,
                    effective_date=eff_date,
                    expiration_date=exp_date,
                    additional_insured_checked=addl_checked,
                    subrogation_waived_checked=subr_checked,
                    limits=limits,
                )
            )

        if not any(p.policy_type == "CARGO" for p in policies):
            cargo_from_desc = _extract_cargo_from_description(description)
            if cargo_from_desc is not None:
                policies.append(cargo_from_desc)

        if not policies:
            low_confidence.append("policies")

        return ACORD25Extraction(
            insured_name=insured_name,
            producer_name=producer_name,
            producer_email=producer_email,
            certificate_holder=holder,
            certificate_date=certificate_date,
            description_of_operations=description,
            policies=policies,
            low_confidence_fields=low_confidence,
        )

    def extract(self, pdf_path: Path) -> ACORD25Extraction:
        """Read spatially sorted text from PDF pages with PyMuPDF and parse ACORD 25 fields."""
        with pymupdf.open(pdf_path) as doc:
            full_text = "\n".join(page.get_text("text", sort=True) for page in doc)
            left_col_text: Optional[str] = None
            if len(doc) > 0:
                first_page = doc[0]
                left_rect = pymupdf.Rect(0, 0, first_page.rect.width * 0.45, first_page.rect.height)
                left_col_text = first_page.get_text("text", clip=left_rect, sort=True)

        extraction = self.extract_from_text(full_text, left_column_text=left_col_text)
        compact = re.sub(r"\s+", "", full_text)
        if len(compact) < 20:
            extraction.low_confidence_fields.append("scanned_pdf_no_text_layer")
        else:
            non_ascii = sum(1 for ch in compact if ord(ch) > 127)
            if non_ascii / len(compact) > 0.15:
                extraction.low_confidence_fields.append("garbled_font_encoding_use_vision")
        return extraction
