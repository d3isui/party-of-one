import os
import sys
import tempfile
from pathlib import Path

# every test run gets its own empty data directory
_home = tempfile.mkdtemp(prefix="partyofone-test-")
os.environ["PARTYOFONE_HOME"] = _home
os.environ["PARTYOFONE_NO_AUTOSTART"] = "1"     # tests never launch real helper programs
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
