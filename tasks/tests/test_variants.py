from pathlib import Path

import pytest

from runner.run import VARIANTS_DIR, VISIBLE_TESTS_DIR_NAME


def _files(directory: Path) -> dict[str, bytes]:
    return {
        str(path.relative_to(directory)): path.read_bytes()
        for path in directory.rglob("*")
        if path.is_file() and "__pycache__" not in path.parts
    }


@pytest.mark.parametrize("prefix", ["small-", "large-"])
def test_both_variants_of_an_app_have_the_same_visible_tests(prefix):
    suites = [
        _files(variant / VISIBLE_TESTS_DIR_NAME)
        for variant in sorted(VARIANTS_DIR.iterdir()) if variant.name.startswith(prefix)
    ]

    assert len(suites) == 2
    assert suites[0] == suites[1]
