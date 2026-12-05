import subprocess
import sys

def test_guest_intake_isolated():
    subprocess.run([sys.executable, "-m", "scripts.intake_acceptance"], check=True, timeout=60)
