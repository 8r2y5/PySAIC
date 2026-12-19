"""
Pre-commit check: the text files in src/pysaic/crc_strings must match their
copies in res/. The build ships res/, and the app reads res/ while the game
is running, so res/ is the one to edit; copy it over crc_strings afterwards.
"""

import sys
from pathlib import Path

ROOT_PATH = Path(__file__).resolve().parent.parent
RES_PATH = ROOT_PATH / "res"
CRC_STRINGS_PATH = ROOT_PATH / "src" / "pysaic" / "crc_strings"


def find_problems() -> list[str]:
    problems = []
    for strings_file in sorted(CRC_STRINGS_PATH.glob("*.xml")):
        res_file = RES_PATH / strings_file.name
        if not res_file.exists():
            problems.append(f"{strings_file.name}: missing in res/")
        elif res_file.read_bytes() != strings_file.read_bytes():
            problems.append(f"{strings_file.name}: differs from res/")
    return problems


def main() -> int:
    problems = find_problems()
    for problem in problems:
        print(problem)
    if problems:
        print(
            "res/ and src/pysaic/crc_strings/ are out of sync. "
            "Edit res/, then copy the file to src/pysaic/crc_strings/."
        )
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
