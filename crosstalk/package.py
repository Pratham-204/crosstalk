"""Ship a checked store: copy it over the shipped store by an atomic replace.

The shipped store, data/crosstalk.rl, is the file a clone explores without building anything. It changes only when
the check ran every group and every line passed. The copy is written beside it as <name>.new and renamed over it,
so a reader finds the old store or the new one and never part of either. On Windows a store that crosstalk serve
holds cannot be replaced. The shipped store then stays as it was, and the error says what to stop.
"""
import os
import shutil
from pathlib import Path

from crosstalk.check import GROUPS, CheckResult
from crosstalk.fetch import sha256_of
from crosstalk.log import log_event

HELD_MESSAGE = "is in use by another process. If crosstalk serve is running on it, stop crosstalk serve first."


class PackageError(RuntimeError):
    """The shipped store could not be replaced. It is unchanged."""


def package(built: Path, shipped: Path, results: list[CheckResult], run_id: str) -> bool:
    """Replace `shipped` with a copy of `built` when the check ran every group and no line failed.

    Returns whether it replaced. Raises PackageError when another process holds `shipped`.
    """
    failed = sum(1 for result in results if not result.ok)
    missing = sorted(set(GROUPS) - {result.group for result in results})
    if failed or missing:
        log_event(run_id, "package", "kept", shipped=str(shipped), failed=failed, missing=missing)
        return False
    staged = shipped.with_name(shipped.name + ".new")
    shipped.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(built, staged)
    old_sha256 = sha256_of(shipped) if shipped.exists() else None
    new_sha256 = sha256_of(staged)
    try:
        os.replace(staged, shipped)
    except PermissionError as error:
        staged.unlink()
        log_event(run_id, "package", "held", shipped=str(shipped))
        raise PackageError(f"{shipped} {HELD_MESSAGE}") from error
    log_event(run_id, "package", "replaced", shipped=str(shipped), built=str(built), old_sha256=old_sha256,
              new_sha256=new_sha256, bytes=shipped.stat().st_size)
    return True
