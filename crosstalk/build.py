"""Canonical rows to one relate store, through a single `relate import`.

    python -m crosstalk.build --raw data/raw --out build/crosstalk.rl     adapters, then the store
    python -m crosstalk.build --rows fixtures/tiny/rows --out fixtures/tiny.rl

The core rule keeps every Freesound clip, every clip in a benchmark or validation split, and a YouTube training
clip only when its video sits in two or more splits. `Split.size` counts every row before that rule.

relate import guesses an ID column's type from its first rows and cannot be told "string". So every property
column carries an explicit type, and Video and Uploader nodes use a prefixed `id` column ("v:<ytid>",
"u:<key>") as the import ID, with the plain `ytid` and `key` beside it as typed string properties.
"""
import argparse
import csv
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
from collections import Counter
from collections.abc import Iterator
from pathlib import Path
from typing import NamedTuple

from crosstalk.load_models import ModelsError, load_models
from crosstalk.log import log_event, new_run_id
from crosstalk.rows import write_list_rows, write_rows
from crosstalk.schema import LISTS, SPLITS, CanonicalRow, ListRow
from crosstalk.store import relate_bin, relate_env

DATASETS = sorted({info.dataset for info in SPLITS.values()})
DEFAULT_MODELS = Path("models/models.csv")
DEFAULT_SPLIT_MAP = Path("models/split_map.csv")
NODE_FILES = ("Split", "Clip", "Recording", "Video", "Uploader", "ExclusionList")
HELD_MESSAGE = "is in use by another process. If crosstalk serve is running on it, stop crosstalk serve first."


class BuildError(RuntimeError):
    """The store could not be built or put in place. The existing store, if any, is unchanged."""


class BuildReport(NamedTuple):
    nodes: dict[str, int]
    edges: dict[str, int]
    seconds: float
    store_bytes: int


def collect_rows(raw_dir: Path, rows_dir: Path, run_id: str, datasets: set[str] | None = None) -> None:
    """Run the adapters over `raw_dir` and write one row file per dataset. `datasets=None` means all, with lists."""
    from crosstalk.adapters import ALL_ADAPTERS, lists

    for dataset, adapter in ALL_ADAPTERS.items():
        if datasets is None or dataset in datasets:
            written = write_rows(rows_dir / f"{dataset}.csv", adapter(raw_dir, run_id))
            log_event(run_id, "build", "rows_collected", dataset=dataset, rows=written)
    if datasets is None or "lists" in datasets:
        written = write_list_rows(rows_dir / "lists.csv", lists.rows(raw_dir, run_id))
        log_event(run_id, "build", "rows_collected", dataset="lists", rows=written)


def _read_rows(rows_dir: Path) -> Iterator[CanonicalRow]:
    for dataset in DATASETS:
        path = rows_dir / f"{dataset}.csv"
        if not path.exists():
            continue
        with open(path, encoding="utf-8", newline="") as handle:
            reader = csv.DictReader(handle)
            if reader.fieldnames != list(CanonicalRow._fields):
                raise BuildError(f"{path}: header is not the canonical row's fields")
            for record in reader:
                yield CanonicalRow(
                    dataset=record["dataset"], split=record["split"], clip_id=record["clip_id"],
                    family=record["family"], source_id=record["source_id"],
                    start_s=int(record["start_s"]) if record["start_s"] else None, label=record["label"],
                    fold=int(record["fold"]) if record["fold"] else None, uploader_key=record["uploader_key"],
                )


def _read_list_rows(rows_dir: Path) -> Iterator[ListRow]:
    path = rows_dir / "lists.csv"
    if not path.exists():
        return
    with open(path, encoding="utf-8", newline="") as handle:
        for record in csv.DictReader(handle):
            yield ListRow(**record)


def _kept(row: CanonicalRow, shared_videos: set[str]) -> bool:
    """The core rule (design, section 6)."""
    if row.family == "freesound" or SPLITS[row.split].role != "training":
        return True
    return row.source_id in shared_videos


class _Writer:
    """One import CSV file. Remembers whether it holds any data row, because relate rejects a header-only file."""

    def __init__(self, folder: Path, name: str, header: list[str]):
        self.path = folder / f"{name}.csv"
        self._handle = open(self.path, "w", encoding="utf-8", newline="")
        self._csv = csv.writer(self._handle, lineterminator="\n")
        self._csv.writerow(header)
        self.rows = 0

    def write(self, *values: object) -> None:
        self._csv.writerow("" if value is None else value for value in values)
        self.rows += 1

    def close(self) -> None:
        self._handle.close()


def _write_import_files(rows_dir: Path, folder: Path, run_id: str) -> dict[str, _Writer]:
    sizes: Counter[str] = Counter()
    video_splits: dict[str, set[str]] = {}
    for row in _read_rows(rows_dir):
        sizes[row.split] += 1
        if row.family == "youtube":
            video_splits.setdefault(row.source_id, set()).add(row.split)
    shared_videos = {video for video, splits in video_splits.items() if len(splits) >= 2}
    log_event(run_id, "build", "prepass", rows=sum(sizes.values()), videos=len(video_splits),
              videos_in_two_or_more_splits=len(shared_videos))
    del video_splits

    w = {
        "Split": _Writer(folder, "split", ["name:ID(Split)", "dataset:string", "family:string", "role:string",
                                           "size:int", "matrix_row:boolean", "matrix_col:boolean"]),
        "Clip": _Writer(folder, "clip", ["uid:ID(Clip)", "dataset:string", "split:string", "clip_id:string",
                                         "label:string", "start_s:int", "fold:int"]),
        "Recording": _Writer(folder, "recording", ["fsid:ID(Recording)"]),
        "Video": _Writer(folder, "video", ["id:ID(Video)", "ytid:string"]),
        "Uploader": _Writer(folder, "uploader", ["id:ID(Uploader)", "key:string"]),
        "ExclusionList": _Writer(folder, "exclusion_list", ["name:ID(ExclusionList)", "owner:string"]),
        "IN_SPLIT": _Writer(folder, "in_split", [":START_ID(Clip)", ":END_ID(Split)"]),
        "CUT_FROM": _Writer(folder, "cut_from", [":START_ID(Clip)", ":END_ID(Recording)"]),
        "FROM_VIDEO": _Writer(folder, "from_video", [":START_ID(Clip)", ":END_ID(Video)"]),
        "UPLOADED_BY": _Writer(folder, "uploaded_by", [":START_ID(Recording)", ":END_ID(Uploader)", "source:string"]),
        "LISTS_recording": _Writer(folder, "lists_recording", [":START_ID(ExclusionList)", ":END_ID(Recording)"]),
        "LISTS_video": _Writer(folder, "lists_video", [":START_ID(ExclusionList)", ":END_ID(Video)"]),
    }
    for name, info in SPLITS.items():
        w["Split"].write(name, info.dataset, info.family, info.role, sizes[name], str(info.matrix_row).lower(),
                         str(info.matrix_col).lower())
    for name, owner in LISTS.items():
        w["ExclusionList"].write(name, owner)

    recordings: set[str] = set()
    videos: set[str] = set()
    uploaders: set[str] = set()
    uploaded: set[tuple[str, str, str]] = set()
    dropped: Counter[str] = Counter()
    for row in _read_rows(rows_dir):
        if not _kept(row, shared_videos):
            dropped[row.split] += 1
            continue
        clip = f"{row.split}:{row.clip_id}"
        w["Clip"].write(clip, row.dataset, row.split, row.clip_id, row.label, row.start_s, row.fold)
        w["IN_SPLIT"].write(clip, row.split)
        if row.family == "freesound" and row.source_id:
            if row.source_id not in recordings:
                recordings.add(row.source_id)
                w["Recording"].write(row.source_id)
            w["CUT_FROM"].write(clip, row.source_id)
            if row.uploader_key and (row.source_id, row.uploader_key, row.dataset) not in uploaded:
                uploaded.add((row.source_id, row.uploader_key, row.dataset))
                if row.uploader_key not in uploaders:
                    uploaders.add(row.uploader_key)
                    w["Uploader"].write(f"u:{row.uploader_key}", row.uploader_key)
                w["UPLOADED_BY"].write(row.source_id, f"u:{row.uploader_key}", row.dataset)
        elif row.family == "youtube":
            if row.source_id not in videos:
                videos.add(row.source_id)
                w["Video"].write(f"v:{row.source_id}", row.source_id)
            w["FROM_VIDEO"].write(clip, f"v:{row.source_id}")
    log_event(run_id, "build", "core_rule", clips_kept=w["Clip"].rows, clips_dropped=sum(dropped.values()),
              dropped_by_split=dict(dropped))

    without_node: Counter[str] = Counter()
    for item in _read_list_rows(rows_dir):
        if item.family == "freesound" and item.source_id in recordings:
            w["LISTS_recording"].write(item.list_name, item.source_id)
        elif item.family == "youtube" and item.source_id in videos:
            w["LISTS_video"].write(item.list_name, f"v:{item.source_id}")
        else:
            without_node[item.list_name] += 1
    for list_name, items in sorted(without_node.items()):
        log_event(run_id, "build", "list_items_without_node", list_name=list_name, items=items)
    for writer in w.values():
        writer.close()
    return w


def _import(files: dict[str, _Writer], target: Path, run_id: str) -> dict:
    command = [str(relate_bin()), "import", "--database", str(target), "--json"]
    for label in NODE_FILES:
        if files[label].rows:
            command += ["--nodes", f"{label}={files[label].path}"]
    for edge in ("IN_SPLIT", "CUT_FROM", "FROM_VIDEO", "UPLOADED_BY"):
        if files[edge].rows:
            command += ["--relationships", f"{edge}={files[edge].path}"]
    # One argument per file: relate import wants one header per file group, and the two end in different labels.
    for name in ("LISTS_recording", "LISTS_video"):
        if files[name].rows:
            command += ["--relationships", f"LISTS={files[name].path}"]
    result = subprocess.run(command, env=relate_env(), capture_output=True, text=True)
    try:
        report = json.loads(result.stdout.strip().splitlines()[-1])
    except (IndexError, ValueError):
        report = {"error": {"message": (result.stderr or result.stdout).strip()[:500]}}
    if result.returncode != 0 or "error" in report:
        message = report.get("error", {}).get("message", f"relate import exited {result.returncode}")
        log_event(run_id, "build", "import_failed", exit_code=result.returncode, error=message)
        raise BuildError(f"relate import failed: {message}")
    return report


def _remove(path: Path) -> None:
    if path.is_dir():
        shutil.rmtree(path)
    elif path.exists():
        path.unlink()


def build_store(rows_dir: Path, out: Path, run_id: str, work_dir: Path | None = None,
                models: Path | None = None, split_map: Path | None = None) -> BuildReport:
    """Build the store at `out` from the row files in `rows_dir`. An existing `out` is replaced only on success.

    `work_dir` keeps the import CSV files for inspection; without it they go to a temp folder and are removed.
    `models` and `split_map` load the model table into the new store before it replaces the old one, so a bad
    table fails the build and keeps the old store.
    """
    started = time.monotonic()
    out = Path(out)
    out.parent.mkdir(parents=True, exist_ok=True)
    folder = Path(work_dir) if work_dir else Path(tempfile.mkdtemp(prefix="crosstalk-import-"))
    folder.mkdir(parents=True, exist_ok=True)
    # relate import refuses an existing path, and a name that does not end in .rl makes a directory store.
    staged = out.with_name(out.stem + ".tmp.rl")
    try:
        files = _write_import_files(Path(rows_dir), folder, run_id)
        log_event(run_id, "build", "csv_written", rows={name: writer.rows for name, writer in files.items()})
        _remove(staged)
        report = _import(files, staged, run_id)
        loaded: dict[str, int] = {}
        if models:
            try:
                loaded = load_models(staged, models, split_map or DEFAULT_SPLIT_MAP, run_id)
            except (ModelsError, OSError) as error:
                _remove(staged)
                log_event(run_id, "build", "models_failed", models=str(models), reason=str(error))
                raise BuildError(f"model table: {error}") from error
        try:
            os.replace(staged, out)
        except PermissionError as error:
            _remove(staged)
            log_event(run_id, "build", "store_held", store=str(out))
            raise BuildError(f"{out} {HELD_MESSAGE}") from error
    finally:
        if not work_dir:
            shutil.rmtree(folder, ignore_errors=True)
    nodes, edges = dict(report["nodes_by_label"]), dict(report["relationships_by_type"])
    for name, count in loaded.items():
        (nodes if name == "Model" else edges)[name] = count
    result = BuildReport(
        nodes=nodes, edges=edges,
        seconds=round(time.monotonic() - started, 2), store_bytes=out.stat().st_size,
    )
    log_event(run_id, "build", "import_done", store=str(out), nodes=result.nodes, edges=result.edges,
              seconds=result.seconds, store_bytes=result.store_bytes, import_ms=report.get("elapsed_ms"),
              rejected=report.get("rejected", {}).get("total"))
    return result


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="crosstalk.build", description="Build the Crosstalk store.")
    parser.add_argument("--raw", type=Path, help="fetched metadata; runs the adapters into --rows first")
    parser.add_argument("--rows", type=Path, help="canonical row files (default: build/rows)")
    parser.add_argument("--out", type=Path, default=Path("build/crosstalk.rl"))
    parser.add_argument("--models", type=Path, help="the model table (default: models/models.csv when it exists)")
    parser.add_argument("--split-map", type=Path, default=DEFAULT_SPLIT_MAP)
    args = parser.parse_args(argv)
    run_id = new_run_id()
    rows_dir = args.rows or Path("build/rows")
    models = args.models
    if models is None and DEFAULT_MODELS.exists():
        models = DEFAULT_MODELS
    if models is None:
        log_event(run_id, "build", "models_skipped", reason=f"no --models and no {DEFAULT_MODELS.as_posix()}")
    try:
        if args.raw:
            collect_rows(args.raw, rows_dir, run_id)
        report = build_store(rows_dir, args.out, run_id, models=models, split_map=args.split_map)
    except BuildError as error:
        print(f"crosstalk build: {error}", file=sys.stderr)
        return 1
    print(f"built {args.out}: {sum(report.nodes.values())} nodes, {sum(report.edges.values())} relationships, "
          f"{report.nodes.get('Model', 0)} models, {report.store_bytes / 1e6:.1f} MB in {report.seconds} s")
    return 0


if __name__ == "__main__":
    sys.exit(main())
