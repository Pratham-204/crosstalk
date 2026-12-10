"""Download every pinned metadata file into data/raw/ and check its SHA-256.

`sources.json` holds one entry per downloaded file. `Source.file` is the path under the raw folder, as the Raw
files table in schema.md lists it. A zip is kept as downloaded and also unpacked into `unz/` beside it.
Downloads are data: nothing in the raw folder is ever run.
"""
import argparse
import hashlib
import json
import sys
import time
import urllib.error
import urllib.request
import zipfile
from pathlib import Path
from typing import NamedTuple

from crosstalk.log import log_event, new_run_id

USER_AGENT = "crosstalk-fetch/0.1"
TIMEOUT_S = 120
CHUNK = 1 << 20


class Source(NamedTuple):
    name: str
    dataset: str
    file: str
    url: str
    sha256: str
    size_bytes: int
    license: str
    mirror_url: str


class FetchError(RuntimeError):
    """A source could not be fetched with the right hash, or a zip tried to write outside its folder."""


def load_sources(path: Path) -> list[Source]:
    with open(path, encoding="utf-8") as handle:
        entries = json.load(handle)
    sources = []
    for index, entry in enumerate(entries, start=1):
        missing = [field for field in Source._fields if field not in entry]
        if missing:
            raise FetchError(f"{path}: entry {index} lacks {', '.join(missing)}")
        sources.append(Source(*(entry[field] for field in Source._fields)))
    return sources


def sha256_of(path: Path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        while chunk := handle.read(CHUNK):
            digest.update(chunk)
    return digest.hexdigest()


def _download(url: str, dest: Path) -> int:
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    written = 0
    with urllib.request.urlopen(request, timeout=TIMEOUT_S) as response, open(dest, "wb") as handle:
        while chunk := response.read(CHUNK):
            handle.write(chunk)
            written += len(chunk)
    return written


def _unpack(archive_path: Path, unz_dir: Path) -> int:
    """Extract `archive_path` into `unz_dir`, refusing any member that would land outside it."""
    root = unz_dir.resolve()
    with zipfile.ZipFile(archive_path) as archive:
        members = archive.namelist()
        for member in members:
            if not (root / member).resolve().is_relative_to(root):
                raise FetchError(f"{archive_path.name}: member {member!r} would unpack outside {unz_dir}")
        archive.extractall(root)
    return len(members)


def _fetch_one(source: Source, target: Path, run_id: str) -> None:
    """Leave the right bytes at `target`, or raise FetchError. Tries the URL, then the mirror."""
    target.parent.mkdir(parents=True, exist_ok=True)
    part = target.with_name(target.name + ".part")
    for origin, url in (("url", source.url), ("mirror", source.mirror_url)):
        if not url:
            continue
        try:
            size = _download(url, part)
        except (urllib.error.URLError, OSError) as error:
            part.unlink(missing_ok=True)
            log_event(run_id, "fetch", "download_failed", file=source.file, url=url, origin=origin, error=str(error))
            continue
        got = sha256_of(part)
        if got == source.sha256:
            part.replace(target)
            log_event(run_id, "fetch", "file_ok", file=source.file, url=url, origin=origin, bytes=size,
                      sha256=got, downloaded=True)
            return
        part.unlink(missing_ok=True)
        log_event(run_id, "fetch", "hash_mismatch", file=source.file, url=url, origin=origin, bytes=size,
                  expected=source.sha256, got=got)
    raise FetchError(
        f"{source.file}: no download matched sha256 {source.sha256[:12]}... "
        "The source may have changed or be unreachable. "
        "You do not need it to explore: the shipped store in data/crosstalk.rl still works."
    )


def fetch(sources: list[Source], raw_dir: Path, run_id: str) -> list[Path]:
    """Make every source present under `raw_dir` with its pinned hash. Returns the file paths, in order."""
    paths = []
    for source in sources:
        target = raw_dir / source.file
        if target.exists() and sha256_of(target) == source.sha256:
            log_event(run_id, "fetch", "file_ok", file=source.file, url=source.url, origin="disk",
                      bytes=target.stat().st_size, sha256=source.sha256, downloaded=False)
        else:
            _fetch_one(source, target, run_id)
        if target.suffix == ".zip":
            members = _unpack(target, target.parent / "unz")
            log_event(run_id, "fetch", "unpacked", file=source.file, members=members)
        paths.append(target)
    return paths


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="crosstalk.fetch", description="Download every pinned metadata file into data/raw/ and check its SHA-256.")
    parser.add_argument("--sources", type=Path, default=Path("sources.json"))
    parser.add_argument("--raw", type=Path, default=Path("data/raw"))
    args = parser.parse_args(argv)
    run_id = new_run_id()
    started = time.monotonic()
    try:
        paths = fetch(load_sources(args.sources), args.raw, run_id)
    except FetchError as error:
        log_event(run_id, "fetch", "failed", error=str(error))
        print(f"crosstalk fetch: {error}", file=sys.stderr)
        return 1
    log_event(run_id, "fetch", "done", files=len(paths), bytes=sum(path.stat().st_size for path in paths),
              seconds=round(time.monotonic() - started, 1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
