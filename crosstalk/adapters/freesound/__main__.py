"""python -m crosstalk.adapters.freesound --raw data/raw --out build/rows"""
import argparse
import sys
import time
from pathlib import Path

from crosstalk.adapters.freesound import ADAPTERS
from crosstalk.log import log_event, new_run_id
from crosstalk.rows import write_rows


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="crosstalk.adapters.freesound",
                                     description="Write one canonical row file per Freesound dataset.")
    parser.add_argument("--raw", type=Path, default=Path("data/raw"))
    parser.add_argument("--out", type=Path, default=Path("build/rows"))
    args = parser.parse_args(argv)
    run_id = new_run_id()
    started = time.monotonic()
    for dataset, adapter in ADAPTERS.items():
        written = write_rows(args.out / f"{dataset}.csv", adapter(args.raw, run_id))
        log_event(run_id, "adapter", "file_written", dataset=dataset, rows=written, file=f"{dataset}.csv")
    log_event(run_id, "adapter", "all_done", datasets=len(ADAPTERS), seconds=round(time.monotonic() - started, 1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
