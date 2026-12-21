import os
import tempfile

# Keep test runs from writing history snapshots into the user's real ~/.palscribe.
os.environ.setdefault("PALSCRIBE_DATA_DIR", tempfile.mkdtemp(prefix="palscribe-test-"))

# Let FastAPI's TestClient (Host: testserver) through the local-only Host check.
os.environ.setdefault("PALSCRIBE_TESTING", "1")
