"""Export the FastAPI OpenAPI schema for TypeScript client generation."""

import json
import sys
from pathlib import Path

from app.main import app

REPO_ROOT = Path(__file__).resolve().parents[3]
OUTPUT_PATH = REPO_ROOT / "packages" / "api-client" / "openapi.json"


def main() -> None:
    schema = app.openapi()
    OUTPUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT_PATH.write_text(
        json.dumps(schema, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
        newline="\n",
    )
    sys.stdout.write(f"Wrote {OUTPUT_PATH.relative_to(REPO_ROOT)}\n")


if __name__ == "__main__":
    main()
