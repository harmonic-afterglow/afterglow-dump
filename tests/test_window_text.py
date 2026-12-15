"""What the window says is plain ASCII: the same on every system's font, and in a
report someone copies out of it."""
import re
from pathlib import Path

SOURCE = Path(__file__).parent.parent / "src" / "afterglow_dump"


def test_no_source_file_holds_a_character_outside_ascii():
    found = [f"{path.name}:{number}: {line.strip()}"
             for path in sorted(SOURCE.rglob("*.py"))
             for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1)
             if re.search(r"[^\x00-\x7f]", line)]
    assert found == []
