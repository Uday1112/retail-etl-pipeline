"""
QA / data-validation layer, run after transform and before load.

Each check returns a CheckResult (pass/fail + details). A run produces a
timestamped Markdown report under reports/, and the pipeline treats any
CRITICAL failure as a reason to abort the load rather than publish bad data
downstream — the same "catch it before it reaches the report" principle
described on the resume.
"""

from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

import pandas as pd

from logger import get_logger

log = get_logger("validate")

BASE_DIR = Path(__file__).resolve().parent.parent
REPORTS_DIR = BASE_DIR / "reports"
REPORTS_DIR.mkdir(exist_ok=True)

SEVERITY_CRITICAL = "CRITICAL"
SEVERITY_WARNING = "WARNING"


@dataclass
class CheckResult:
    name: str
    severity: str
    passed: bool
    detail: str
    defect_count: int = 0


@dataclass
class ValidationReport:
    checks: list = field(default_factory=list)

    def add(self, result: CheckResult):
        self.checks.append(result)

    @property
    def critical_failures(self):
        return [c for c in self.checks if c.severity == SEVERITY_CRITICAL and not c.passed]

    @property
    def total_defects(self):
        return sum(c.defect_count for c in self.checks)

    @property
    def passed(self):
        return len(self.critical_failures) == 0


def check_referential_integrity(fact: pd.DataFrame, dims: dict) -> list[CheckResult]:
    results = []
    fk_map = {
        "product_id": ("dim_product", "product_id"),
        "store_id": ("dim_store", "store_id"),
        "date_id": ("dim_date", "date_id"),
    }
    for fk_col, (dim_name, dim_key) in fk_map.items():
        valid_keys = set(dims[dim_name][dim_key])
        orphans = fact[~fact[fk_col].isin(valid_keys)]
        results.append(
            CheckResult(
                name=f"referential_integrity[{fk_col} -> {dim_name}]",
                severity=SEVERITY_CRITICAL,
                passed=len(orphans) == 0,
                detail=f"{len(orphans)} fact_sales rows reference a {fk_col} missing from {dim_name}",
                defect_count=len(orphans),
            )
        )

    # customer_id is a nullable FK (walk-in sales) — only non-null values must resolve
    valid_customers = set(dims["dim_customer"]["customer_id"])
    linked = fact[fact["customer_id"].notna()]
    orphans = linked[~linked["customer_id"].isin(valid_customers)]
    results.append(
        CheckResult(
            name="referential_integrity[customer_id -> dim_customer]",
            severity=SEVERITY_CRITICAL,
            passed=len(orphans) == 0,
            detail=f"{len(orphans)} non-null customer_id values missing from dim_customer",
            defect_count=len(orphans),
        )
    )
    return results


def check_primary_key_uniqueness(df: pd.DataFrame, key: str, table_name: str) -> CheckResult:
    dupes = df[df.duplicated(subset=key, keep=False)]
    return CheckResult(
        name=f"primary_key_uniqueness[{table_name}.{key}]",
        severity=SEVERITY_CRITICAL,
        passed=len(dupes) == 0,
        detail=f"{dupes[key].nunique()} duplicate {key} values in {table_name} ({len(dupes)} rows)",
        defect_count=len(dupes),
    )


def check_required_not_null(df: pd.DataFrame, columns: list[str], table_name: str) -> list[CheckResult]:
    results = []
    for col in columns:
        n_null = int(df[col].isna().sum())
        results.append(
            CheckResult(
                name=f"not_null[{table_name}.{col}]",
                severity=SEVERITY_CRITICAL,
                passed=n_null == 0,
                detail=f"{n_null} null values in {table_name}.{col}",
                defect_count=n_null,
            )
        )
    return results


def check_business_rules(fact: pd.DataFrame) -> list[CheckResult]:
    results = []

    bad_qty = fact[fact["quantity"] <= 0]
    results.append(
        CheckResult(
            name="business_rule[quantity > 0]",
            severity=SEVERITY_CRITICAL,
            passed=len(bad_qty) == 0,
            detail=f"{len(bad_qty)} fact_sales rows with quantity <= 0",
            defect_count=len(bad_qty),
        )
    )

    bad_price = fact[fact["unit_price"] < 0]
    results.append(
        CheckResult(
            name="business_rule[unit_price >= 0]",
            severity=SEVERITY_CRITICAL,
            passed=len(bad_price) == 0,
            detail=f"{len(bad_price)} fact_sales rows with negative unit_price",
            defect_count=len(bad_price),
        )
    )

    bad_discount = fact[(fact["discount_pct"] < 0) | (fact["discount_pct"] > 1)]
    results.append(
        CheckResult(
            name="business_rule[0 <= discount_pct <= 1]",
            severity=SEVERITY_CRITICAL,
            passed=len(bad_discount) == 0,
            detail=f"{len(bad_discount)} fact_sales rows with discount_pct outside [0, 1]",
            defect_count=len(bad_discount),
        )
    )

    bad_revenue = fact[fact["revenue"] < 0]
    results.append(
        CheckResult(
            name="business_rule[revenue >= 0]",
            severity=SEVERITY_CRITICAL,
            passed=len(bad_revenue) == 0,
            detail=f"{len(bad_revenue)} fact_sales rows with negative revenue",
            defect_count=len(bad_revenue),
        )
    )
    return results


def check_row_count_reconciliation(raw_count: int, clean_count: int, rejected_count: int) -> CheckResult:
    accounted_for = clean_count + rejected_count
    return CheckResult(
        name="row_count_reconciliation[fact_sales]",
        severity=SEVERITY_CRITICAL,
        passed=accounted_for == raw_count,
        detail=(
            f"raw={raw_count}, clean={clean_count}, rejected={rejected_count}, "
            f"accounted_for={accounted_for} (every raw row must land in exactly one bucket)"
        ),
        defect_count=abs(raw_count - accounted_for),
    )


def check_rejected_row_rate(raw_count: int, rejected_count: int, threshold: float = 0.05) -> CheckResult:
    rate = rejected_count / raw_count if raw_count else 0
    return CheckResult(
        name="rejected_row_rate[fact_sales]",
        severity=SEVERITY_WARNING,
        passed=rate <= threshold,
        detail=f"{rejected_count}/{raw_count} rows rejected ({rate:.1%}), threshold {threshold:.0%}",
        defect_count=rejected_count if rate > threshold else 0,
    )


def run_validation(transformed: dict) -> ValidationReport:
    report = ValidationReport()

    dims = {
        "dim_product": transformed["dim_product"],
        "dim_store": transformed["dim_store"],
        "dim_customer": transformed["dim_customer"],
        "dim_date": transformed["dim_date"],
    }
    fact = transformed["fact_sales"]

    for r in check_referential_integrity(fact, dims):
        report.add(r)

    report.add(check_primary_key_uniqueness(fact, "sale_id", "fact_sales"))
    report.add(check_primary_key_uniqueness(dims["dim_product"], "product_id", "dim_product"))
    report.add(check_primary_key_uniqueness(dims["dim_customer"], "customer_id", "dim_customer"))
    report.add(check_primary_key_uniqueness(dims["dim_store"], "store_id", "dim_store"))

    for r in check_required_not_null(fact, ["date_id", "product_id", "store_id", "quantity", "unit_price"], "fact_sales"):
        report.add(r)

    for r in check_business_rules(fact):
        report.add(r)

    stats = transformed["stats"]
    report.add(
        check_row_count_reconciliation(stats["raw_rows"], stats["clean_rows"], stats["rejected_rows"])
    )
    report.add(check_rejected_row_rate(stats["raw_rows"], stats["rejected_rows"]))

    for c in report.checks:
        level = "PASS" if c.passed else ("FAIL" if c.severity == SEVERITY_CRITICAL else "WARN")
        log.info(f"[{level}] {c.name}: {c.detail}")

    return report


def write_report(report: ValidationReport, transformed: dict) -> Path:
    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    path = REPORTS_DIR / f"validation_report_{ts}.md"

    stats = transformed["stats"]
    lines = [
        f"# Pipeline Validation Report — {datetime.now():%Y-%m-%d %H:%M:%S}",
        "",
        f"**Overall result: {'PASS' if report.passed else 'FAIL'}**",
        f"**Total defects found: {report.total_defects}**",
        "",
        "## Load summary",
        f"- Raw sales rows: {stats['raw_rows']}",
        f"- Loaded to fact_sales: {stats['clean_rows']}",
        f"- Rejected (excluded from load): {stats['rejected_rows']}",
        f"- Discount values auto-corrected (whole % -> fraction): {stats['discount_pct_fixed']}",
        f"- Orphan customer links nulled (treated as walk-in): {stats['orphan_customer_fixed']}",
        f"- Duplicate product_id rows dropped: {stats['product_duplicates_dropped']}",
        f"- Customer segment casing values normalized: {stats['customer_segment_values_normalized']}",
        "",
        "## Checks",
        "| Check | Severity | Result | Detail |",
        "|---|---|---|---|",
    ]
    for c in report.checks:
        result = "PASS" if c.passed else "FAIL"
        lines.append(f"| {c.name} | {c.severity} | {result} | {c.detail} |")

    if len(transformed["rejected"]):
        lines += ["", "## Rejected row reasons (breakdown)", ""]
        reason_counts = (
            transformed["rejected"]["reject_reasons"]
            .str.split(";")
            .explode()
            .value_counts()
        )
        lines += ["| Reason | Count |", "|---|---|"]
        for reason, count in reason_counts.items():
            lines.append(f"| {reason} | {count} |")

    path.write_text("\n".join(lines), encoding="utf-8")
    log.info(f"validation report written to {path}")
    return path
