"""Read only IDs, split assignments, folds and starts for the recount.

Split sizes count all rows, including rows without source IDs. AudioCaps val
and test collapse repeated captions to one item per (video, start). The
literal "Not found" is a missing ID in Clotho and in exclusion lists.
"""

import csv
import hashlib
import io
import json
import math
import re
from collections import Counter, defaultdict
from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import Path
from zipfile import BadZipFile, ZipFile

from crosstalk.log import log_event


VIDEO_ID = re.compile(r"[A-Za-z0-9_-]{11}")
WAVCAPS_VIDEO = re.compile(r"Y([A-Za-z0-9_-]{11})\.wav")
FOLD_PATH = re.compile(r"/fold(\d+)/")
WAVCAPS_LISTS = ("ub8k_esc50_vggsound", "all_ac", "test_ac")

Start = float | None
Videos = dict[str, set[Start]]


@dataclass
class Inputs:
    sizes: Counter[str] = field(default_factory=Counter)
    fs: dict[str, Counter[int]] = field(default_factory=dict)
    yt: dict[str, Videos] = field(default_factory=dict)
    folds: dict[str, dict[int, set[int]]] = field(default_factory=dict)
    fs_lists: dict[str, set[int]] = field(default_factory=dict)
    yt_lists: dict[str, set[str]] = field(default_factory=dict)
    raw_sha256: dict[str, str] = field(default_factory=dict)


class RawFiles:
    def __init__(self, root: Path, run_id: str, hashes: dict[str, str]):
        self.root = root
        self.run_id = run_id
        self.hashes = hashes

    @contextmanager
    def open(self, name: str):
        try:
            with (self.root / name).open("rb") as handle:
                self.hashes[name] = hashlib.file_digest(handle, "sha256").hexdigest()
                handle.seek(0)
                yield handle
        except (OSError, ValueError, LookupError, TypeError, AttributeError, csv.Error, BadZipFile) as exc:
            error = type(exc).__name__
            log_event(self.run_id, "oracle", "read_failed", path=name, error=error)
            raise ValueError(f"Failed to read {name} ({error})") from None

    @contextmanager
    def text(self, name: str, encoding: str = "utf-8"):
        with self.open(name) as handle, io.TextIOWrapper(handle, encoding=encoding, newline="") as stream:
            yield stream

    def read(self, name: str, rows: int, drops: Counter[str]):
        log_event(self.run_id, "oracle", "file_read", path=name, rows=rows)
        for reason, count in sorted(drops.items()):
            log_event(self.run_id, "oracle", "dropped", path=name, reason=reason, count=count)


def sound_id(value, drops: Counter[str]) -> int | None:
    value = str(value).strip()
    if value == "Not found":
        drops["not_found"] += 1
    elif value.isascii() and value.isdecimal():
        return int(value)
    else:
        drops["invalid_sound_id"] += 1
    return None


def start_time(value: str | None, drops: Counter[str]) -> Start:
    try:
        seconds = float(value) if value is not None else None
    except ValueError:
        seconds = None
    if seconds is not None and math.isfinite(seconds):
        return seconds
    drops["unusable_start_for_time_match"] += 1
    return None


def load_folds(raw: RawFiles, data: Inputs):
    name = "esc50/esc50.csv"
    clips, folds, drops = Counter(), defaultdict(set), Counter()
    with raw.text(name) as handle:
        for row in csv.DictReader(handle):
            data.sizes["esc50"] += 1
            sid = sound_id(row["src_file"], drops)
            if sid is not None:
                clips[sid] += 1
                folds[sid].add(int(row["fold"]))
    raw.read(name, data.sizes["esc50"], drops)
    data.fs["esc50"], data.folds["esc50"] = clips, folds

    name = "urbansound8k/urbansound8k_index_1.0.json"
    clips, folds, drops = Counter(), defaultdict(set), Counter()
    with raw.text(name) as handle:
        entries = json.load(handle)["clips"]
        for key, row in entries.items():
            parts = key.split("-")
            fold = FOLD_PATH.search(row["audio"][0])
            if len(parts) != 4 or not all(part.isdecimal() for part in parts) or fold is None:
                drops["invalid_clip_key_or_fold"] += 1
                continue
            sid = int(parts[0])
            clips[sid] += 1
            folds[sid].add(int(fold[1]))
    data.sizes["us8k"] = len(entries)
    raw.read(name, len(entries), drops)
    data.fs["us8k"], data.folds["us8k"] = clips, folds


def load_fsd50k(raw: RawFiles, data: Inputs):
    """Read the CSV members from the pinned ZIP whose bytes we hash."""
    name = "fsd50k/FSD50K.ground_truth.zip"
    split_names = {"train": "fsd50k_train", "val": "fsd50k_val", "eval": "fsd50k_eval"}
    data.fs.update({split: Counter() for split in split_names.values()})
    drops = Counter()
    with raw.open(name) as handle, ZipFile(handle) as archive:
        for member in ("dev", "eval"):
            with archive.open(f"FSD50K.ground_truth/{member}.csv") as contents:
                with io.TextIOWrapper(contents, encoding="utf-8", newline="") as stream:
                    for row in csv.DictReader(stream):
                        split = "fsd50k_eval" if member == "eval" else split_names[row["split"]]
                        data.sizes[split] += 1
                        sid = sound_id(row["fname"], drops)
                        if sid is not None:
                            if sid in data.fs[split]:
                                drops["duplicate_clip"] += 1
                            data.fs[split][sid] = 1
    raw.read(name, sum(data.sizes[split] for split in split_names.values()), drops)


def load_clotho(raw: RawFiles, data: Inputs):
    for split, suffix, encoding in (("clotho_dev", "development", "latin-1"),
                                    ("clotho_val", "validation", "latin-1"),
                                    ("clotho_eval", "evaluation", "utf-8")):
        name = f"clotho/clotho_metadata_{suffix}.csv"
        clips, drops = Counter(), Counter()
        with raw.text(name, encoding) as handle:
            for row in csv.DictReader(handle):
                data.sizes[split] += 1
                sid = sound_id(row["sound_id"], drops)
                if sid is not None:
                    clips[sid] += 1
        raw.read(name, data.sizes[split], drops)
        data.fs[split] = clips


def wavcaps_ids(handle):
    """Decode one WavCaps data object at a time and retain only its ID."""
    text = handle.read()
    decoder = json.JSONDecoder()
    offset = text.index("[", text.index('"data"')) + 1
    while offset < len(text):
        if text[offset] in " \t\r\n,":
            offset += 1
        elif text[offset] == "]":
            return
        else:
            row, offset = decoder.raw_decode(text, offset)
            yield row.get("id", "")
    raise ValueError("Unterminated WavCaps data array")


def load_wavcaps(raw: RawFiles, data: Inputs):
    name = "wavcaps/fsd_final.json"
    drops = Counter()
    clips = Counter()
    with raw.text(name) as handle:
        for value in wavcaps_ids(handle):
            data.sizes["wavcaps_fs"] += 1
            sid = sound_id(value, drops)
            if sid is not None:
                if sid in clips:
                    drops["duplicate_clip"] += 1
                clips[sid] = 1
    raw.read(name, data.sizes["wavcaps_fs"], drops)
    data.fs["wavcaps_fs"] = clips

    name = "wavcaps/as_final.json"
    drops = Counter()
    videos = {}
    with raw.text(name) as handle:
        for value in wavcaps_ids(handle):
            data.sizes["wavcaps_as"] += 1
            match = WAVCAPS_VIDEO.fullmatch(str(value))
            if match is None:
                drops["invalid_video_id"] += 1
                continue
            if match[1] in videos:
                drops["duplicate_clip"] += 1
            videos[match[1]] = {None}
    raw.read(name, data.sizes["wavcaps_as"], drops)
    data.yt["wavcaps_as"] = videos


def load_lists(raw: RawFiles, data: Inputs):
    for list_name in WAVCAPS_LISTS:
        name = f"wavcaps/blacklist_exclude_{list_name}.json"
        drops = Counter()
        fsids, videos = set(), set()
        with raw.text(name) as handle:
            entries = json.load(handle)
            for value in entries["FreeSound"]:
                sid = sound_id(value, drops)
                if sid is not None:
                    if sid in fsids:
                        drops["duplicate_sound_id"] += 1
                    fsids.add(sid)
            for value in entries["AudioSet"]:
                match = WAVCAPS_VIDEO.fullmatch(str(value))
                if match is None:
                    drops["not_found" if value == "Not found" else "invalid_video_id"] += 1
                    continue
                if match[1] in videos:
                    drops["duplicate_video_id"] += 1
                videos.add(match[1])
        raw.read(name, len(entries["FreeSound"]) + len(entries["AudioSet"]), drops)
        data.fs_lists[list_name], data.yt_lists[list_name] = fsids, videos

    name = "dcase2024/dcase2024_task6_excluded_freesound_ids.csv"
    drops = Counter()
    fsids = set()
    total = 0
    with raw.text(name) as handle:
        for row in csv.DictReader(handle):
            total += 1
            sid = sound_id(row["sound_id"], drops)
            if sid is not None:
                if sid in fsids:
                    drops["duplicate_sound_id"] += 1
                fsids.add(sid)
    raw.read(name, total, drops)
    data.fs_lists["dcase2024"] = fsids


def add_segment(videos: Videos, video: str, start: Start, drops: Counter[str]) -> bool:
    """Keep no-start items at video level and count repeated segments once."""
    if not VIDEO_ID.fullmatch(video):
        drops["invalid_video_id"] += 1
    else:
        starts = videos.setdefault(video, set())
        if start in starts:
            drops["duplicate_segment"] += 1
            return False
        starts.add(start)
    return True


def load_audiocaps(raw: RawFiles, data: Inputs):
    """Deduplicate val/test captions before computing each split size."""
    for suffix in ("train", "val", "test"):
        name, split = f"audiocaps/{suffix}.csv", f"audiocaps_{suffix}"
        videos, drops = {}, Counter()
        total = 0
        with raw.text(name) as handle:
            for row in csv.DictReader(handle):
                total += 1
                start = start_time(row["start_time"], drops)
                new_item = add_segment(videos, row["youtube_id"] or "", start, drops)
                data.sizes[split] += int(new_item or suffix == "train")
        raw.read(name, total, drops)
        data.yt[split] = videos


def load_vggsound(raw: RawFiles, data: Inputs):
    name = "vggsound/vggsound.csv"
    splits = {"train": "vggsound_train", "test": "vggsound_test"}
    data.yt.update({split: {} for split in splits.values()})
    drops = Counter()
    total = 0
    with raw.text(name) as handle:
        for row in csv.reader(handle):
            total += 1
            if len(row) != 4 or row[3] not in splits:
                drops["unassigned_split"] += 1
                continue
            split = splits[row[3]]
            data.sizes[split] += 1
            add_segment(data.yt[split], row[0], start_time(row[1], drops), drops)
    raw.read(name, total, drops)


def load_audioset(raw: RawFiles, data: Inputs):
    """Keep only unbalanced videos named by another split, counting every row.

    AudioSet-SL has no starts of its own. Borrow the full set of starts from
    one AudioSet table per video. The recon visits eval, balanced, then
    unbalanced, so the last table with the video wins.
    """
    tables = {"audioset_eval": "eval_segments.csv",
              "audioset_balanced": "balanced_train_segments.csv",
              "audioset_unbalanced": "unbalanced_train_segments.csv"}
    asl = data.yt["wavcaps_as"]
    needed = set().union(*data.yt.values())
    borrowed_from = Counter()
    for split, filename in tables.items():
        name = f"audioset/{filename}"
        videos, drops = {}, Counter()
        with raw.text(name) as handle:
            for line in handle:
                if line.startswith("#"):
                    drops["comment"] += 1
                    continue
                data.sizes[split] += 1
                parts = line.split(", ", 2)
                if len(parts) < 3 or not VIDEO_ID.fullmatch(parts[0]):
                    drops["invalid_video_id"] += 1
                    continue
                video = parts[0]
                if split == "audioset_unbalanced" and video not in needed:
                    drops["unshared_video"] += 1
                    continue
                add_segment(videos, video, start_time(parts[1], drops), drops)
        raw.read(name, data.sizes[split], drops)
        needed.update(videos)
        data.yt[split] = videos
        matched = asl.keys() & videos.keys()
        borrowed_from[split] = len(matched)
        for video in matched:
            asl[video] = videos[video]
    log_event(raw.run_id, "oracle", "wavcaps_starts_borrowed", matches_by_table=borrowed_from,
              videos_without_start=sum(starts == {None} for starts in asl.values()))


def load(root: Path, run_id: str) -> Inputs:
    data = Inputs()
    raw = RawFiles(root, run_id, data.raw_sha256)
    load_folds(raw, data)
    load_fsd50k(raw, data)
    load_clotho(raw, data)
    load_wavcaps(raw, data)
    load_lists(raw, data)
    load_audiocaps(raw, data)
    load_vggsound(raw, data)
    load_audioset(raw, data)
    return data
