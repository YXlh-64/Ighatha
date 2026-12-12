"""Run the assistant's synthetic provider evaluation using the local server configuration."""

import os
from pathlib import Path
import runpy
import sys

from init_local import ENV, parse

if __name__ == "__main__":
    for key, value in parse(ENV.read_text().splitlines()).items():
        if key.startswith(("OPENAI_", "LOCAL_LLM_", "LLM_")):
            os.environ.setdefault(key, value)
    os.environ["APP_MODE"] = "provider-check"
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))
    runpy.run_module("app.assistant.check_provider", run_name="__main__")
