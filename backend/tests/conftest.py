import os
import tempfile

# Keep test runs from writing history snapshots into the user's real ~/.palscribe.
os.environ.setdefault("PALSCRIBE_DATA_DIR", tempfile.mkdtemp(prefix="palscribe-test-"))
