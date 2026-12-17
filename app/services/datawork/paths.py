"""Shared paths for the standalone FDA label datawork scripts."""

from pathlib import Path


DATAWORK_DIR = Path(__file__).resolve().parent
PROJECT_ROOT = DATAWORK_DIR.parents[2]


def find_openfda_files() -> list[Path]:
    """Find FDA label exports in the supported project locations."""
    search_dirs = (
        DATAWORK_DIR,
        PROJECT_ROOT / "data" / "raw" / "openfda",
        PROJECT_ROOT,
    )
    files = {
        path.resolve()
        for directory in search_dirs
        if directory.exists()
        for path in directory.glob("drug-label-*.json")
    }

    if not files:
        expected = ", ".join(str(path) for path in search_dirs)
        raise FileNotFoundError(
            "No drug-label-*.json exports found. Searched: " + expected
        )

    return sorted(files)
