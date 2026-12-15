"""Generate synthetic ACORD 25 PDFs in ./examples for local testing."""

from pathlib import Path

import pymupdf

COMPLIANT_TEXT = """ACORD CERTIFICATE OF LIABILITY INSURANCE
DATE (MM/DD/YYYY): 12/01/2026
PRODUCER: Apex Risk Advisors
producer@apexrisk.example.com

INSURED: Blue Ridge Electrical LLC

COVERAGES
COMMERCIAL GENERAL LIABILITY
INSURER A: Travelers Indemnity Co
POLICY NUMBER: CGL-9948210
01/01/2026 01/01/2028
ADDL INSD: Y
SUBR WVD: Y
EACH OCCURRENCE $1,000,000
GENERAL AGGREGATE $2,000,000

AUTOMOBILE LIABILITY
INSURER B: Progressive Commercial
POLICY NUMBER: AUT-551203
01/01/2026 01/01/2028
COMBINED SINGLE LIMIT $1,000,000

WORKERS COMPENSATION AND EMPLOYERS' LIABILITY
INSURER C: Hartford Casualty
POLICY NUMBER: WC-774120
01/01/2026 01/01/2028
E.L. EACH ACCIDENT $1,000,000

DESCRIPTION OF OPERATIONS / LOCATIONS / VEHICLES
Apex General Contractors Inc is included as Additional Insured with Waiver of Subrogation per written contract.

CERTIFICATE HOLDER: Apex General Contractors Inc
"""

NONCOMPLIANT_TEXT = """ACORD CERTIFICATE OF LIABILITY INSURANCE
DATE (MM/DD/YYYY): 12/01/2026
PRODUCER: QuickBind Insurance
agent@quickbind.example.com

INSURED: Budget Drywall Services

COVERAGES
COMMERCIAL GENERAL LIABILITY
INSURER A: Regional Mutual
POLICY NUMBER: CGL-10293
01/01/2026 01/01/2028
ADDL INSD: N
SUBR WVD: N
EACH OCCURRENCE $500,000
GENERAL AGGREGATE $1,000,000

AUTOMOBILE LIABILITY
INSURER B: Regional Mutual
POLICY NUMBER: AUT-44102
01/01/2024 01/01/2025
COMBINED SINGLE LIMIT $500,000

DESCRIPTION OF OPERATIONS / LOCATIONS / VEHICLES
Standard drywall work.

CERTIFICATE HOLDER: Wrong Builder Corp
"""


def write_pdf(dest: Path, text: str) -> None:
    doc = pymupdf.open()
    page = doc.new_page()
    page.insert_text((40, 48), text, fontsize=10)
    doc.save(dest)
    doc.close()


def main() -> None:
    out_dir = Path(__file__).resolve().parent
    write_pdf(out_dir / "sample_compliant_coi.pdf", COMPLIANT_TEXT)
    write_pdf(out_dir / "sample_noncompliant_coi.pdf", NONCOMPLIANT_TEXT)
    print(f"Generated sample PDFs in {out_dir}")


if __name__ == "__main__":
    main()
