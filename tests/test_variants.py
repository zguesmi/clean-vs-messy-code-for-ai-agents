from pathlib import Path

from harness.run import VARIANTS_DIR, VISIBLE_TESTS_DIR_NAME


def _files(directory: Path) -> dict[str, bytes]:
    return {
        str(path.relative_to(directory)): path.read_bytes()
        for path in directory.rglob("*")
        if path.is_file() and "__pycache__" not in path.parts
    }


def test_every_variant_has_the_same_visible_tests():
    suites = [_files(variant / VISIBLE_TESTS_DIR_NAME) for variant in sorted(VARIANTS_DIR.iterdir())]

    assert len(suites) >= 2
    assert all(suite == suites[0] for suite in suites)
