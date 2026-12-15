"""Unit tests for the deterministic ACORD 25 compliance validator."""

from datetime import date

from app.schemas.acord25 import ACORD25Extraction, ExtractedPolicy
from app.services.validator import validate_certificate

STANDARD_REQUIREMENTS = {
    "GL": {"each_occurrence": 1_000_000, "general_aggregate": 2_000_000},
    "AUTO": {"combined_single_limit": 1_000_000},
    "WORKERS_COMP": {},
}


def _compliant_extraction() -> ACORD25Extraction:
    return ACORD25Extraction(
        insured_name="Blue Ridge Electrical LLC",
        certificate_holder="Apex General Contractors Inc",
        description_of_operations="Apex General Contractors Inc is Additional Insured.",
        policies=[
            ExtractedPolicy(
                policy_type="GL",
                policy_number="GL-1",
                expiration_date=date(2027, 6, 1),
                additional_insured_checked=True,
                subrogation_waived_checked=True,
                limits={"each_occurrence": 1_000_000, "general_aggregate": 2_000_000},
            ),
            ExtractedPolicy(
                policy_type="AUTO",
                policy_number="AU-1",
                expiration_date=date(2027, 6, 1),
                limits={"combined_single_limit": 1_000_000},
            ),
            ExtractedPolicy(
                policy_type="WORKERS_COMP",
                policy_number="WC-1",
                expiration_date=date(2027, 6, 1),
            ),
        ],
    )


def test_compliant_certificate_passes():
    result = validate_certificate(
        _compliant_extraction(),
        required_coverages=STANDARD_REQUIREMENTS,
        expected_certificate_holder="Apex General Contractors Inc",
        require_additional_insured=True,
        require_waiver_of_subrogation=True,
        today=date(2026, 12, 14),
    )
    assert result.overall_status == "compliant"
    assert all(c.status == "pass" for c in result.checks)


def test_low_limit_and_missing_additional_insured_fail():
    extraction = _compliant_extraction()
    extraction.policies[0].limits["each_occurrence"] = 500_000
    extraction.policies[0].additional_insured_checked = False
    extraction.description_of_operations = "General electrical work"

    result = validate_certificate(
        extraction,
        required_coverages=STANDARD_REQUIREMENTS,
        expected_certificate_holder="Apex General Contractors Inc",
        require_additional_insured=True,
        today=date(2026, 12, 14),
    )
    assert result.overall_status == "non_compliant"
    failed_codes = {c.code for c in result.checks if c.status == "fail"}
    assert "low_limit_gl_each_occurrence" in failed_codes
    assert "additional_insured" in failed_codes


def test_expired_policy_marks_certificate_expired():
    extraction = _compliant_extraction()
    extraction.policies[1].expiration_date = date(2026, 12, 1)

    result = validate_certificate(
        extraction,
        required_coverages=STANDARD_REQUIREMENTS,
        expected_certificate_holder="Apex General Contractors Inc",
        today=date(2026, 12, 14),
    )
    assert result.overall_status == "expired"
    assert any(c.code == "expired_auto" and c.status == "fail" for c in result.checks)


def test_expiring_soon_warns_without_failing():
    extraction = _compliant_extraction()
    extraction.policies[2].expiration_date = date(2027, 1, 5)

    result = validate_certificate(
        extraction,
        required_coverages=STANDARD_REQUIREMENTS,
        expected_certificate_holder="Apex General Contractors Inc",
        expiring_soon_days=30,
        today=date(2026, 12, 14),
    )
    assert result.overall_status == "expiring_soon"
    assert any(c.code == "expiring_soon_workers_comp" and c.status == "warn" for c in result.checks)


def test_certificate_holder_mismatch_fails():
    extraction = _compliant_extraction()
    extraction.certificate_holder = "Some Other Builder LLC"

    result = validate_certificate(
        extraction,
        required_coverages=STANDARD_REQUIREMENTS,
        expected_certificate_holder="Apex General Contractors Inc",
        require_certificate_holder_match=True,
        today=date(2026, 12, 14),
    )
    assert result.overall_status == "non_compliant"
    assert any(c.code == "certificate_holder" and c.status == "fail" for c in result.checks)
