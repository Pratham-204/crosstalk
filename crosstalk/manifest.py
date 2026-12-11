"""The clean manifest (design goal 5): a split minus the clips that share a source with chosen training splits.

    clean       the clips of one split that query 07 does not return, as rows of uid, split and clip_id
    read_uids   the uids a manifest file lists, whatever shell wrote it
    audit       query 07 on the listed clips, one result per split in the file

Query 07 decides what is affected in both directions, so cleaning and then auditing must come back with zero.
The command lines, their messages and their logs are in crosstalk/cli.py. Nothing here prints or logs.
"""
import codecs
import csv
import io
from pathlib import Path

from crosstalk.schema import SPLITS
from crosstalk.store import REPO_ROOT, open_store, run_file

QUERIES = REPO_ROOT / "queries"
COLUMNS = ("uid", "split", "clip_id")                                    # the manifest, as the store's Clip holds them
AUDIT_COLUMNS = ("eval_uid", "source_kind", "source_id", "train_split")   # what query 07 returns
NAMED = 3   # an error names this many of the uids the store does not hold


class ManifestError(ValueError):
    """A manifest that cannot be audited. The message is one line for the person who ran the command.

    `reason` and `counts` go to the log, which never carries a uid: a clip id can be a file name its uploader wrote.
    """

    def __init__(self, reason: str, message: str, **counts: int) -> None:
        super().__init__(message)
        self.reason, self.counts = reason, counts


def clean(store: Path, eval_split: str, train: list[str]) -> dict:
    """Split `eval_split` without the clips that share a source with a clip of `train`.

    `size` is the split's own size and `held` the clips this store holds for it. They differ for a YouTube training
    split, where the store keeps a clip only when its video sits in two or more splits.
    """
    conn = open_store(store)
    try:
        clips = conn.execute("MATCH (c:Clip)-[:IN_SPLIT]->(:Split {name: $eval}) "
                             "RETURN c.uid AS uid, c.split AS split, c.clip_id AS clip_id", {"eval": eval_split}).fetchall()
        (affected,) = run_file(conn, QUERIES / "07-audit-manifest.cypher",
                               {"eval": eval_split, "train": train, "clip_ids": None})
        (sizes,) = run_file(conn, QUERIES / "checks" / "split-sizes.cypher")
    finally:
        conn.close()
    dropped = {row["eval_uid"] for row in affected}
    kept = sorted(({column: row[column] for column in COLUMNS} for row in clips if row["uid"] not in dropped),
                  key=lambda row: row["uid"])
    return {"size": {row["split"]: row["size"] for row in sizes}.get(eval_split, len(clips)), "held": len(clips),
            "dropped": len(dropped), "kept": kept}


def write_csv(rows: list[dict], handle) -> None:
    """The manifest as CSV: a header, then one row per clip. One LF per row on every system."""
    writer = csv.DictWriter(handle, fieldnames=COLUMNS, lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)


def _text(path: Path) -> str:
    """The file as text. `>` in Windows PowerShell 5.1 writes UTF-16 with a byte order mark; everything else UTF-8."""
    try:
        data = path.read_bytes()
    except FileNotFoundError:
        raise ManifestError("missing_file", f"{path} does not exist") from None
    except OSError as error:
        raise ManifestError("unreadable", f"{path} cannot be read: {error.strerror}") from None
    utf16 = data.startswith((codecs.BOM_UTF16_LE, codecs.BOM_UTF16_BE))
    try:
        return data.decode("utf-16" if utf16 else "utf-8-sig")
    except UnicodeDecodeError:
        raise ManifestError("not_text", f"{path} is not UTF-8 or UTF-16 text") from None


def read_uids(path: Path) -> list[str]:
    """The uids a manifest lists, each once, in file order. Only the uid column is read."""
    try:
        rows = [row for row in csv.reader(io.StringIO(_text(path), newline="")) if any(cell.strip() for cell in row)]
    except csv.Error as error:
        raise ManifestError("not_csv", f"{path} is not CSV: {error}") from None
    if not rows:
        raise ManifestError("empty", f"{path} lists no clips: it is empty")
    header = [cell.strip().lower() for cell in rows[0]]
    if "uid" not in header:
        raise ManifestError("no_uid_column", f"{path} has no uid column. Its first line must be a header that names "
                                             f"one, for example {','.join(COLUMNS)}")
    column = header.index("uid")
    uids = [row[column].strip() for row in rows[1:] if len(row) > column and row[column].strip()]
    if not uids:
        raise ManifestError("empty", f"{path} lists no clips: no row follows its header")
    return list(dict.fromkeys(uids))


def audit(store: Path, uids: list[str], train: list[str]) -> list[dict]:
    """Query 07 on the listed clips: one result per split in the manifest, with the rows 07 returns for it.

    A clip's split is the part of its uid before the colon (crosstalk.schema.uid), so the file needs no split column.
    """
    by_split: dict[str, list[str]] = {}
    for clip in uids:
        split = clip.split(":", 1)[0]
        if ":" in clip and split in SPLITS:
            by_split.setdefault(split, []).append(clip)
    own = [split for split in by_split if split in train]
    if own:
        raise ManifestError("split_in_train", f"the manifest lists clips of {', '.join(own)}, which --train names; "
                                              "a split is never audited against itself", splits=len(own))
    conn = open_store(store)
    try:
        held: set[str] = set()
        for split, listed in by_split.items():
            held.update(row["uid"] for row in conn.execute(
                "MATCH (c:Clip)-[:IN_SPLIT]->(:Split {name: $eval}) WHERE c.uid IN $ids RETURN c.uid AS uid",
                {"eval": split, "ids": listed}).fetchall())
        missing = [clip for clip in uids if clip not in held]
        if missing:
            more = f" and {len(missing) - NAMED:,} more" if len(missing) > NAMED else ""
            raise ManifestError("unknown_uids", f"the store does not hold {len(missing):,} of the {len(uids):,} uids: "
                                                f"{', '.join(missing[:NAMED])}{more}",
                                missing=len(missing), listed=len(uids))
        results = []
        for split in sorted(by_split):
            (rows,) = run_file(conn, QUERIES / "07-audit-manifest.cypher",
                               {"eval": split, "train": train, "clip_ids": by_split[split]})
            rows = sorted(({column: row[column] for column in AUDIT_COLUMNS} for row in rows),
                          key=lambda row: (row["eval_uid"], row["train_split"], row["source_id"]))
            results.append({"split": split, "listed": len(by_split[split]),
                            "affected": len({row["eval_uid"] for row in rows}), "rows": rows})
    finally:
        conn.close()
    return results
