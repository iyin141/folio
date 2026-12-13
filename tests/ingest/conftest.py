from pathlib import Path

import pytest

FIX = Path(__file__).parent / "fixtures"


def fixture_text(name: str) -> str:
    with open(FIX / f"{name}.txt", encoding="utf-8", newline="") as f:  # Path.read_text(newline=) is 3.13+
        return f.read()


@pytest.fixture
def fx():
    return fixture_text
