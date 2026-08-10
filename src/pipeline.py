"""
Pipeline orchestrator — the automated job a scheduler (cron / Windows Task
Scheduler / Airflow) would invoke on a recurring basis.

Run order: extract -> transform -> validate -> load. If validation surfaces
a CRITICAL failure, the load step is skipped and the process exits non-zero,
so a scheduler treats it as a failed run rather than silently publishing bad
data — same principle as the QA gate described on the resume.

Usage:
    python src/pipeline.py
"""

import sys
import time

import extract
import transform
import validate
import load
from logger import get_logger

log = get_logger("pipeline")


def run() -> int:
    start = time.time()
    log.info("=== pipeline run started ===")

    log.info("--- extract ---")
    extracted = extract.extract_all()

    log.info("--- transform ---")
    transformed = transform.run_transform(extracted)

    log.info("--- validate ---")
    report = validate.run_validation(transformed)
    report_path = validate.write_report(report, transformed)

    if not report.passed:
        log.error(
            f"validation FAILED with {len(report.critical_failures)} critical check(s) failing "
            f"({report.total_defects} total defects) — aborting load. See {report_path}"
        )
        return 1

    log.info(f"validation passed ({report.total_defects} non-blocking defects auto-corrected/logged)")

    log.info("--- load ---")
    load.load_warehouse(transformed)

    elapsed = time.time() - start
    log.info(f"=== pipeline run completed successfully in {elapsed:.1f}s ===")
    return 0


if __name__ == "__main__":
    sys.exit(run())
