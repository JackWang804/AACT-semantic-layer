"""Print the baseline raw schema and how many characters it contains."""

import sys
from pathlib import Path

# Let this run as `python3 -m scripts.show_schema` from the project root.
ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from aact_sl.schema import raw_schema_text


def main() -> None:
    text = raw_schema_text()
    print(text, end="")
    print(f"length: {len(text)} characters")


if __name__ == "__main__":
    main()
