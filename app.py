import sys
from pathlib import Path

SRC_PATH = Path(__file__).parent / "src"
if str(SRC_PATH) not in sys.path:
	sys.path.insert(0, str(SRC_PATH))

from travel_agent.ui.streamlit_app import run_app


if __name__ == "__main__":
	run_app()
