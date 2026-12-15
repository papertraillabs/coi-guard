"""Deterministic ACORD 25 compliance rules engine."""

import re
from datetime import date
from typing import Dict, List, Optional

from app.schemas.acord25 import (
    ACORD25Extraction,
    ExtractedPolicy,
    OverallStatus,
    ValidationCheck,
    ValidationResult,
)


def _normalize_text(value: Optional[str]) -> str:
    if not value:
        return ""
    return re.sub(r"[^a-z0-9]+", " ", value.lower()).strip()


def _best_policy_for_type(
    policies: List[ExtractedPolicy], policy_type: str
) -> Optional[ExtractedPolicy]:
    matching = [p for p in policies if p.policy_type == policy_type]
    if not matching:
        return None
    # Prefer the policy with the latest expiration date if multiple appear.
    return max(matching, key=lambda p: p.expiration_date or date.min)


def validate_certificate(
    extraction: ACORD25Extraction,
    *,
    required_coverages: Dict[str, Dict[str, int]],
    expected_certificate_holder: str,
    require_additional_insured: bool = True,
    require_waiver_of_subrogation: bool = False,
    require_certificate_holder_match: bool = True,
    expiring_soon_days: int = 30,
    today: Optional[date] = None,
) -> ValidationResult:
    """Validate an extracted ACORD 25 certificate against a requirement profile."""
    ref_date = today or date.today()
    checks: List[ValidationCheck] = []
    earliest_exp: Optional[date] = None

    has_fail = False
    has_expired = False
    has_expiring_soon = False

    for policy_type, min_limits in required_coverages.items():
        policy = _best_policy_for_type(extraction.policies, policy_type)
        if policy is None:
            has_fail = True
            checks.append(
                ValidationCheck(
                    code=f"missing_{policy_type.lower()}",
                    label=f"{policy_type} Coverage",
                    status="fail",
                    message=f"Required {policy_type} policy is missing from certificate.",
                )
            )
            continue

        # Expiration checks
        if policy.expiration_date is None:
            has_fail = True
            checks.append(
                ValidationCheck(
                    code=f"missing_exp_{policy_type.lower()}",
                    label=f"{policy_type} Expiration",
                    status="fail",
                    message=f"{policy_type} expiration date could not be verified.",
                )
            )
        else:
            if earliest_exp is None or policy.expiration_date < earliest_exp:
                earliest_exp = policy.expiration_date
            days_left = (policy.expiration_date - ref_date).days
            if days_left < 0:
                has_fail = True
                has_expired = True
                checks.append(
                    ValidationCheck(
                        code=f"expired_{policy_type.lower()}",
                        label=f"{policy_type} Expiration",
                        status="fail",
                        message=(
                            f"{policy_type} policy expired on {policy.expiration_date.isoformat()}."
                        ),
                    )
                )
            elif days_left <= expiring_soon_days:
                has_expiring_soon = True
                checks.append(
                    ValidationCheck(
                        code=f"expiring_soon_{policy_type.lower()}",
                        label=f"{policy_type} Expiration",
                        status="warn",
                        message=(
                            f"{policy_type} expires in {days_left} days "
                            f"({policy.expiration_date.isoformat()})."
                        ),
                    )
                )
            else:
                checks.append(
                    ValidationCheck(
                        code=f"active_{policy_type.lower()}",
                        label=f"{policy_type} Expiration",
                        status="pass",
                        message=(
                            f"{policy_type} active through {policy.expiration_date.isoformat()}."
                        ),
                    )
                )

        # Minimum limit checks
        for limit_key, required_amount in min_limits.items():
            actual = policy.limits.get(limit_key)
            if actual is None:
                has_fail = True
                checks.append(
                    ValidationCheck(
                        code=f"missing_limit_{policy_type.lower()}_{limit_key}",
                        label=f"{policy_type} {limit_key}",
                        status="fail",
                        message=(
                            f"Missing {limit_key}; requires at least ${required_amount:,}."
                        ),
                    )
                )
            elif actual < required_amount:
                has_fail = True
                checks.append(
                    ValidationCheck(
                        code=f"low_limit_{policy_type.lower()}_{limit_key}",
                        label=f"{policy_type} {limit_key}",
                        status="fail",
                        message=(
                            f"${actual:,} found; requires at least ${required_amount:,}."
                        ),
                    )
                )
            else:
                checks.append(
                    ValidationCheck(
                        code=f"ok_limit_{policy_type.lower()}_{limit_key}",
                        label=f"{policy_type} {limit_key}",
                        status="pass",
                        message=f"${actual:,} meets ${required_amount:,} minimum.",
                    )
                )

    desc_norm = _normalize_text(extraction.description_of_operations)

    if require_additional_insured:
        has_box = any(p.additional_insured_checked for p in extraction.policies)
        has_desc = "additional insured" in desc_norm or "additionally insured" in desc_norm
        if has_box or has_desc:
            checks.append(
                ValidationCheck(
                    code="additional_insured",
                    label="Additional Insured",
                    status="pass",
                    message="Additional Insured verified on policy checkbox or description.",
                )
            )
        else:
            has_fail = True
            checks.append(
                ValidationCheck(
                    code="additional_insured",
                    label="Additional Insured",
                    status="fail",
                    message="Additional Insured checkbox or endorsement wording not found.",
                )
            )

    if require_waiver_of_subrogation:
        has_box = any(p.subrogation_waived_checked for p in extraction.policies)
        has_desc = "waiver of subrogation" in desc_norm or "subrogation is waived" in desc_norm
        if has_box or has_desc:
            checks.append(
                ValidationCheck(
                    code="waiver_of_subrogation",
                    label="Waiver of Subrogation",
                    status="pass",
                    message="Waiver of Subrogation verified.",
                )
            )
        else:
            has_fail = True
            checks.append(
                ValidationCheck(
                    code="waiver_of_subrogation",
                    label="Waiver of Subrogation",
                    status="fail",
                    message="Waiver of Subrogation checkbox or wording not found.",
                )
            )

    if require_certificate_holder_match:
        expected_norm = _normalize_text(expected_certificate_holder)
        actual_norm = _normalize_text(extraction.certificate_holder)
        is_match = bool(
            expected_norm
            and actual_norm
            and (expected_norm in actual_norm or actual_norm in expected_norm)
        )
        if is_match:
            checks.append(
                ValidationCheck(
                    code="certificate_holder",
                    label="Certificate Holder",
                    status="pass",
                    message=f"Certificate Holder matches '{expected_certificate_holder}'.",
                )
            )
        else:
            has_fail = True
            checks.append(
                ValidationCheck(
                    code="certificate_holder",
                    label="Certificate Holder",
                    status="fail",
                    message=(
                        f"Expected '{expected_certificate_holder}', "
                        f"found '{extraction.certificate_holder or 'none'}'."
                    ),
                )
            )

    if has_expired:
        overall: OverallStatus = "expired"
    elif has_fail:
        overall = "non_compliant"
    elif has_expiring_soon:
        overall = "expiring_soon"
    else:
        overall = "compliant"

    return ValidationResult(
        overall_status=overall,
        checks=checks,
        earliest_expiration=earliest_exp,
    )
