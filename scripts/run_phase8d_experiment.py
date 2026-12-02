"""Run one isolated, offline acceptance experiment; never launch/modify a server."""
import os
import re
import sys
import uuid
import argparse
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("--checks", action="store_true", help="Run preservation/privacy checks without real generation")
args = parser.parse_args()
sys.path.insert(0, str(ROOT / "backend"))
os.chdir(ROOT / "backend")
# Match existing stable model/thread settings before importing native runtimes.
for line in (ROOT / "scripts/start-viewsense-postgres.cmd").read_text().splitlines():
    match = re.fullmatch(r'set "([^=]+)=(.*)"', line)
    if match:
        os.environ[match[1]] = match[2]
from dotenv import dotenv_values
from tests.integration.postgresql.pg_safety import compute_fingerprint, assert_pg_integration_allowed
os.environ.update({k: v for k, v in dotenv_values(ROOT / ".env.phase7b-test").items() if v is not None})
os.environ.update(VIEWSENSE_PG_INTEGRATION="1", VIEWSENSE_PHASE8D="1", HF_HUB_OFFLINE="1",
    TRANSFORMERS_OFFLINE="1", HF_HUB_DISABLE_TELEMETRY="1", PYTHONDONTWRITEBYTECODE="1")
os.environ["VIEWSENSE_TEST_DB_FINGERPRINT"] = compute_fingerprint(os.environ["TEST_DATABASE_URL"])
assert_pg_integration_allowed(os.environ["TEST_DATABASE_URL"])
import pytest
targets = (["tests/test_historical_smolvlm.py", "tests/integration/postgresql/test_historical_smolvlm.py",
            "-k", "not offline_real_model"] if args.checks else
           ["tests/integration/postgresql/test_phase8d_experiment.py"])
raise SystemExit(pytest.main(["-q", "-s", "--import-mode=importlib", "-p", "no:cacheprovider",
    "--basetemp=" + str(ROOT / "tmp" / ("phase8d-" + uuid.uuid4().hex)),
    *targets]))
