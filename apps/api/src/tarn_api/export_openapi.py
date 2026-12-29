"""Write the OpenAPI document: ``python -m tarn_api.export_openapi <path>``."""

import json
import sys
from pathlib import Path

from tarn_api.main import app

if __name__ == "__main__":
    text = json.dumps(app.openapi(), indent=2) + "\n"
    Path(sys.argv[1]).write_text(text, encoding="utf-8", newline="\n")
