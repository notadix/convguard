import os
import tempfile

# keep test runs away from the real data directory
os.environ.setdefault("CONVGUARD_DATA", tempfile.mkdtemp(prefix="convguard-test-"))
os.environ.setdefault("CONVGUARD_MODEL", "simulated")  # keep the suite fast and deterministic
os.environ.setdefault("CONVGUARD_AUTH", "off")  # single-user mode; tests/test_accounts.py switches it on
