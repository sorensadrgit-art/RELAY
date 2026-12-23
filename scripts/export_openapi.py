"""Write the FastAPI OpenAPI document to packages/contracts/openapi.json (checked in).
A unit test fails when the checked-in file drifts from the app."""

import json
from pathlib import Path

from relay_api.main import create_app

OUT = Path(__file__).resolve().parents[1] / "packages" / "contracts" / "openapi.json"


def main() -> None:
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(
        json.dumps(create_app().openapi(), indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    print(f"wrote {OUT}")


if __name__ == "__main__":
    main()
