from pathlib import Path

import pytest

FIX = Path(__file__).parent / "fixtures"


def fixture_text(name: str) -> str:
    return (FIX / f"{name}.txt").read_text(encoding="utf-8", newline="")


@pytest.fixture
def fx():
    return fixture_text
