import hashlib
import io
import threading
import zipfile
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

from crosstalk.fetch import FetchError, Source, fetch, load_sources

REPO = Path(__file__).resolve().parent.parent

# The Raw files table in schema.md: every file A2 downloads, as a path under data/raw/.
CONTRACT_FILES = {
    "esc50/esc50.csv",
    "esc50/esc50_LICENSE",
    "fsd50k/FSD50K.ground_truth.zip",
    "fsd50k/FSD50K.metadata.zip",
    "clotho/clotho_metadata_development.csv",
    "clotho/clotho_metadata_validation.csv",
    "clotho/clotho_metadata_evaluation.csv",
    "urbansound8k/urbansound8k_index_1.0.json",
    "wavcaps/fsd_final.json",
    "wavcaps/as_final.json",
    "wavcaps/blacklist_exclude_ub8k_esc50_vggsound.json",
    "wavcaps/blacklist_exclude_all_ac.json",
    "wavcaps/blacklist_exclude_test_ac.json",
    "dcase2024/dcase2024_task6_excluded_freesound_ids.csv",
    "audiocaps/train.csv",
    "audiocaps/val.csv",
    "audiocaps/test.csv",
    "audioset/eval_segments.csv",
    "audioset/balanced_train_segments.csv",
    "audioset/unbalanced_train_segments.csv",
    "vggsound/vggsound.csv",
}


class RecordingHandler(SimpleHTTPRequestHandler):
    requests: list[str] = []

    def do_GET(self):
        type(self).requests.append(self.path)
        super().do_GET()

    def log_message(self, *args):
        pass


@pytest.fixture(autouse=True)
def run_in_tmp(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)  # log files go under the test's own folder


@pytest.fixture
def web(tmp_path):
    root = tmp_path / "web"
    root.mkdir()
    RecordingHandler.requests = []
    server = ThreadingHTTPServer(("127.0.0.1", 0), partial(RecordingHandler, directory=str(root)))
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield root, f"http://127.0.0.1:{server.server_address[1]}"
    server.shutdown()
    server.server_close()


MIRROR = "https://github.com/Pratham-204/crosstalk/releases/download/data-mirror-v1/"
MIRRORED = {"audioset_eval", "audioset_balanced", "audioset_unbalanced", "vggsound", "fsd50k_ground_truth"}


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def source(file: str, url: str, data: bytes, mirror_url: str = "") -> Source:
    return Source("sample", "sample", file, url, sha(data), len(data), "test licence", mirror_url)


def test_layout_matches_contract():
    sources = load_sources(REPO / "sources.json")
    assert {s.file for s in sources} == CONTRACT_FILES
    assert len({s.name for s in sources}) == len(sources)
    assert all(len(s.sha256) == 64 and s.size_bytes > 0 and s.license for s in sources)


def test_every_source_pinned():
    for s in load_sources(REPO / "sources.json"):
        for url in (s.url, s.mirror_url):
            assert "/main/" not in url and "/master/" not in url and "resolve/main" not in url, s.name


def test_the_mirror_holds_the_five_files_that_name_no_person_and_no_other():
    sources = load_sources(REPO / "sources.json")
    # FSD50K's clip info names uploaders, so it is one of the files that must have no copy.
    assert {s.name for s in sources if s.mirror_url} == MIRRORED
    assert all(s.mirror_url == MIRROR + Path(s.file).name for s in sources if s.mirror_url)


def test_skips_file_with_right_hash(tmp_path, web):
    _, base = web
    raw = tmp_path / "raw"
    (raw / "esc50").mkdir(parents=True)
    (raw / "esc50" / "esc50.csv").write_bytes(b"already here")
    paths = fetch([source("esc50/esc50.csv", f"{base}/esc50.csv", b"already here")], raw, "t")
    assert paths == [raw / "esc50" / "esc50.csv"]
    assert RecordingHandler.requests == []


def test_downloads_missing_file_and_checks_hash(tmp_path, web):
    root, base = web
    (root / "esc50.csv").write_bytes(b"fold,target\n")
    raw = tmp_path / "raw"
    fetch([source("esc50/esc50.csv", f"{base}/esc50.csv", b"fold,target\n")], raw, "t")
    assert (raw / "esc50" / "esc50.csv").read_bytes() == b"fold,target\n"
    assert not list(raw.rglob("*.part"))


def test_mismatch_uses_mirror(tmp_path, web):
    root, base = web
    (root / "wrong.csv").write_bytes(b"tampered")
    (root / "right.csv").write_bytes(b"the real file")
    raw = tmp_path / "raw"
    fetch([source("vggsound/vggsound.csv", f"{base}/wrong.csv", b"the real file", f"{base}/right.csv")], raw, "t")
    assert (raw / "vggsound" / "vggsound.csv").read_bytes() == b"the real file"


def test_mismatch_without_mirror_names_file(tmp_path, web):
    root, base = web
    (root / "wrong.csv").write_bytes(b"tampered")
    raw = tmp_path / "raw"
    with pytest.raises(FetchError) as caught:
        fetch([source("vggsound/vggsound.csv", f"{base}/wrong.csv", b"the real file")], raw, "t")
    assert "vggsound/vggsound.csv" in str(caught.value)
    assert "the shipped store in data/crosstalk.rl still works" in str(caught.value)
    assert not (raw / "vggsound" / "vggsound.csv").exists()
    assert not list(raw.rglob("*.part"))


def zip_bytes(members: dict[str, bytes]) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        for name, data in members.items():
            archive.writestr(name, data)
    return buffer.getvalue()


def test_zip_unpacked_beside_it(tmp_path, web):
    root, base = web
    data = zip_bytes({"FSD50K.ground_truth/dev.csv": b"fname,labels,mids,split\n"})
    (root / "gt.zip").write_bytes(data)
    raw = tmp_path / "raw"
    fetch([source("fsd50k/FSD50K.ground_truth.zip", f"{base}/gt.zip", data)], raw, "t")
    assert (raw / "fsd50k" / "FSD50K.ground_truth.zip").read_bytes() == data
    assert (raw / "fsd50k" / "unz" / "FSD50K.ground_truth" / "dev.csv").read_bytes() == b"fname,labels,mids,split\n"


def test_zip_member_outside_unz_is_refused(tmp_path, web):
    root, base = web
    data = zip_bytes({"../../escaped.txt": b"outside"})
    (root / "bad.zip").write_bytes(data)
    raw = tmp_path / "raw"
    with pytest.raises(FetchError, match="outside"):
        fetch([source("fsd50k/FSD50K.metadata.zip", f"{base}/bad.zip", data)], raw, "t")
    assert not (tmp_path / "escaped.txt").exists() and not (raw / "escaped.txt").exists()
