from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent


def pytest_addoption(parser):
    parser.addoption(
        "--store",
        default=str(REPO_ROOT / "fixtures" / "tiny.rl"),
        help="path of the .rl store the live tests open (default: fixtures/tiny.rl)",
    )


@pytest.fixture
def store_path(request) -> Path:
    return Path(request.config.getoption("--store"))
