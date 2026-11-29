"""Phase 8F fixed validation, offline models and gated synthetic PostgreSQL only."""
import os, re, sys, uuid
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"backend")); os.chdir(ROOT/"backend")
for line in (ROOT/"scripts/start-viewsense-postgres.cmd").read_text().splitlines():
    match=re.fullmatch(r'set "([^=]+)=(.*)"',line)
    if match: os.environ[match[1]]=match[2]
from dotenv import dotenv_values
from tests.integration.postgresql.pg_safety import compute_fingerprint,assert_pg_integration_allowed
os.environ.update({k:v for k,v in dotenv_values(ROOT/".env.phase7b-test").items() if v is not None})
os.environ.update(VIEWSENSE_PG_INTEGRATION="1",VIEWSENSE_PHASE8F="1",HF_HUB_OFFLINE="1",
    TRANSFORMERS_OFFLINE="1",HF_HUB_DISABLE_TELEMETRY="1",PYTHONDONTWRITEBYTECODE="1")
os.environ["VIEWSENSE_TEST_DB_FINGERPRINT"]=compute_fingerprint(os.environ["TEST_DATABASE_URL"])
assert_pg_integration_allowed(os.environ["TEST_DATABASE_URL"])
import pytest
raise SystemExit(pytest.main(["-q","-s","--import-mode=importlib","-p","no:cacheprovider",
    "--basetemp="+str(ROOT/"tmp"/("phase8f-"+uuid.uuid4().hex)),
    "tests/integration/postgresql/test_phase8f_validation.py"]))
