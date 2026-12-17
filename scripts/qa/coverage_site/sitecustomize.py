"""Enable coverage.py only when the QA runner starts a measured process."""
import os

if os.environ.get("COVERAGE_PROCESS_START"):
    import coverage

    coverage.process_startup()
