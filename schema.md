# Crosstalk schema

This file has two parts. The graph model is section 6 of the design, word for word. The contracts are the
build plan's Contracts section: the row formats, the raw file layout, the query columns and the answer files that the
two lanes agreed before building. A change to either part needs both people.

# Graph model (design, section 6)

```
(:Split {name, dataset, role, size})          role: training | validation | benchmark
(:Clip {uid, dataset, split, clip_id, label, start_s, fold})
(:Recording {fsid})                           a Freesound sound; fsid is an integer
(:Video {ytid})                               a YouTube video
(:Uploader {key})                             a pseudonymous key, never a name
(:ExclusionList {name, owner})                WavCaps's three lists, DCASE 2024's list
(:Model {name, paper_url, overlap_statement, overlap_statement_url})

(:Clip)-[:IN_SPLIT]->(:Split)
(:Clip)-[:CUT_FROM]->(:Recording)
(:Clip)-[:FROM_VIDEO]->(:Video)
(:Recording)-[:UPLOADED_BY {source}]->(:Uploader)     one edge per dataset that names the uploader
(:ExclusionList)-[:LISTS]->(:Recording)  and  (:ExclusionList)-[:LISTS]->(:Video)
(:Model)-[:TRAINED_ON {status, coverage, exposure_type, quote, url}]->(:Split)
(:Model)-[:REPORTS {metric, value, setting, caveat, quote, url}]->(:Split)
(:Model)-[:APPLIED {quote, url}]->(:ExclusionList)    the paper says it removed a list's items
(:Model)-[:CLEANED_AGAINST {quote, url}]->(:Split)    the paper says it removed overlaps with this benchmark
```

**Model properties (my call).**
- `TRAINED_ON.status`: confirmed (the paper names this split; or a successor paper's account quoted in the row names it
  and the first paper's own counts fit it, as CLAP 2022's 5,929 unique Clotho audios fit all three Clotho splits, F2 in
  `models-and-prior-art.md`), partial (it names the dataset but not the split or subset, or only a successor names the
  split and the first paper's counts do not show it), or unclear (the text supports two readings). The counts rule is my
  call; the statuses themselves come from the table.
  Taken from `model-table-v2.csv`.
- `TRAINED_ON.coverage`: full, or subset when the paper used part of the mapped splits or left the split unstated.
  A subset makes the count an upper bound, so query 06 uses it only in the high count. Coverage is set per row in
  `models.csv`. The split map below gives the default, and a row whose quote says the paper used part of a split gets
  subset: LTU's 500K sample of AudioSet-2M and its WavCaps FreeSound clips under 10 s (quoted).
  - **Two rows on one split.** Each row loads as its own edge. A split counts toward the low number when any of the
    model's edges to it is confirmed and full. LTU has two `audioset_2m_train` rows (`model-table-v2.csv` lines 70
    and 82): the 500K sample (subset), and its audio encoder, "pretrained (with the CAV-MAE objective) and finetuned
    on AudioSet-2M" (full). So AudioSet-2M counts in LTU's low number, and the per-split rows show both edges with
    their exposure types (quoted; my call). AudioCaps test is cut from AudioSet unbalanced (975 of 975, inherited,
    section 7). So a model with a confirmed, full AudioSet-2M edge that reports AudioCaps test gets 975 of 975 in its
    low count. That is Pengi, through its training data, and LTU, through its encoder (inferred from the statuses in
    `model-table-v2.csv`). The model view shows the edge's quote beside that count (my call).
  - **Download shrinkage keeps coverage full (my call).** LTU writes "we were able to download" (lines 72, 73, 76 and
    77), and CAV-MAE "We download" and "we downloaded" (lines 100 and 101). The count uses today's lists, and the
    papers' copies differ from them in both directions. For AudioSet and AudioCaps the papers got fewer clips than
    today's lists hold: CAV-MAE has "1,772,023 AudioSet-2M training" samples after "changes in video availability",
    and LTU "a total of 46,462 audio clips" for AudioCaps train and val (quoted; section 5 has today's sizes). The
    AudioSet CSVs are the v1 files, and today's AudioCaps CSVs hold 49,838, 495 and 975 videos (section 5). If neither
    list has changed since those papers (a guess: the recon did not fetch AudioCaps 2.0, announced in Feb 2025), each
    paper's copy is a subset of today's list and the count is an upper bound (inferred). For VGGSound, both papers used
    183,727 training clips (quoted), three fewer than the 183,730 train rows in today's CSV (measured Dec 10 on the full
    file; an earlier 167,684 came from a truncated download). So VGGSound's count is an upper bound on the same
    condition as the other two (inferred). Each YouTube row in the model view
    carries the note for its dataset, and WavCaps AudioSet-SL rows get none, since WavCaps ships its audio (inferred).
- `TRAINED_ON.exposure_type`: audio and labels, audio and captions, audio only, or self-supervised.
- `REPORTS.setting`: the evaluation setting the number belongs to, as the `dataset` column of `models/models.csv`
  names it. A paper can report several numbers on one benchmark, and this tells them apart. Pengi's four ESC-50
  accuracies are two under "ESC-50 (zero-shot, all clips)", one under "ESC-50 linear probe, one layer" and one
  under "ESC-50 linear probe, three layers".
- `REPORTS.caveat`: the paper's own label on that number, quoted. Examples: LTU marks ESC-50 "ZS-: Weak zero-shot
  evaluation, the dataset is not used in training, but it is sourced from the same project". Pengi says of FSD50K
  "we do not consider this a pure zero-shot setup". LTU evaluated AudioCaps on 901 clips, not 975.
- `Model.overlap_statement`: what the paper says about overlap, quoted. When the paper says nothing about overlap, the
  field reads "No statement on overlap in the paper", in the same type as a quote (my call).
- A `TRAINED_ON` edge may point at a validation or benchmark split. Microsoft CLAP 2022 trained on Clotho eval and
  AudioCaps test by its successor's account: Microsoft CLAP 2023 writes "Unlike the authors, we did not include the
  test set of AudioCaps and Clotho" (quoted; `model-table-v2.csv` marks the first confirmed and the second partial).
  CLAP 2022's own paper does not list them. Query 06 counts such a split like any other, so a benchmark pair becomes
  exposure for that one model, and the confirmed Clotho eval row counts in the low number. Through Clotho eval it
  counts 34 ESC-50 clips and 209 UrbanSound8K slices for CLAP 2022 (measured, `overlap-matrix.csv`; LAION-CLAP's
  table has the same 34 and 209). The matrix shows those pairs as benchmark overlap, not contamination. The model
  view labels such rows "in the training data, per the successor paper", shows that paper's sentence, and says the
  model's own paper does not list the split. No model reports on a split it trained on (measured).
- `APPLIED` and `CLEANED_AGAINST` come from the three rows of `model-table-seed.csv` whose status reads "mitigated"
  (lines 19, 22 and 23). WavCaps HTSAT-BERT `APPLIED` WavCaps's three lists (inferred: the paper says it excluded
  overlapping samples and links the folder that holds the lists, but names no file; F4 in `models-and-prior-art.md`).
  LAION-CLAP `CLEANED_AGAINST` ESC-50 and UrbanSound8K: "we excluded all these overlaps from the evalation [sic] sets
  to calculate the audio classification metrics" (quoted, the Table 4 caption in LAION-CLAP's online appendix, F5 in
  the same file). The seed row's quote is about ESC-50 only, so this caption is the edges' `quote` (section 17).
  MMAudio `CLEANED_AGAINST` VGGSound test and AudioCaps test: it removed from its training data "anything that
  overlaps with any of the test sets (VGGSound and AudioCaps)" (quoted). These three load as Model nodes without
  `TRAINED_ON` or `REPORTS` edges and feed the page's "who already fixed this" strip.
- None of the seven reported models has either edge. For `APPLIED` that rests on a grep: the four that trained on
  WavCaps (Pengi, Microsoft CLAP 2023, LTU and, partly, GAMA) never mention its lists, with 0 hits each for
  "blacklist", "black list" and "exclusion list" (`models-followup.md` Q4), and the other three list no WavCaps data.
  For `CLEANED_AGAINST` it rests on reading, not a grep: `models-and-prior-art.md`, "Papers that removed overlaps",
  lists each removal we found. Microsoft CLAP 2023 left AudioCaps and Clotho test out of its 119k encoder-ablation
  set only, and states no filter for its released model, so it gets no edge. LTU and Pengi filter by split name,
  which cannot catch cross-dataset overlap, so they get none either.
- The seed's LAION-CLAP (CLAP+K2C Aug.) row, AudioSet training with a VGGSound zero-shot 46.2 (`model-table-seed.csv`
  line 18), is left out on purpose (my call). LAION says it excluded "all overlapping data in evaluation sets"; the
  WavCaps paper says LAION's AudioSet training "led to a data leakage issue" with VGGSound (both quoted in that row).
  A count beside that number would take a side in a published dispute. LAION-CLAP stays in the strip.

**Other choices.**
- **Uploader key (my call).** The first 12 hex characters of `sha256("crosstalk-v1:" + lowercased name)`. Names never
  reach a CSV, the store, a log or the page. Anyone holding the public source files can recompute the keys, so this
  keeps names out of the submission. It does not make them secret, and a key links to public Freesound IDs, so a
  person can be found from the store. `DATA_LICENSES.md` says so. A hash stays the same when someone builds a subset,
  which sequential numbering would not.
- **One uploader edge per source.** FSD50K and WavCaps name the same uploader for 94.6% of shared recordings
  (measured). Keep each source's edge rather than picking a winner.
- **Labels stay clip properties.** A `Class` layer would add 4.47M edges, 4.1M of them from AudioSet (measured).
- **`Split.size`** comes from the full source files, so percentages stay right in the trimmed store.
- **YouTube windows.** `Clip.start_s` is an integer second. AudioSet-SL rows carry no start, so the adapter takes it
  from the AudioSet segment tables when the video appears there (as the oracle did), and leaves it empty otherwise.
  Window-level counts that involve AudioSet-SL rest on those borrowed starts, so they are labelled inferred.
- **Edge names.** Lingua Atlas, a gallery entry, also uses `TRAINED_ON` and `REPORTS`. The names stay. Crosstalk's
  difference is the clip-to-recording hop, and the page leads with it.
- **Core store (my call; changed in v3).** Keep every Freesound clip, every clip in a benchmark or validation split,
  and a YouTube training clip only when its video sits in two or more splits. v2's rule dropped benchmark YouTube
  clips that overlap nothing, so counting AudioSet eval or VGGSound test nodes came out short and `explain` called
  unaffected clips missing. The v2 core measured 998,594 nodes and 1,422,523 edges in 39.2 MB. It imported in 8.4 s
  at a 129 MB peak and opened read-only in 4.6 to 5.6 s at about 1.03 GB (measured, CLI and Python). v3 adds WavCaps
  AudioSet-SL (108,317 clips, each kept because its video is also in AudioSet), the AudioSet clips of those videos,
  and the remaining benchmark clips. That is roughly 0.2 to 0.3M more nodes, under 55 MB and about 1.3 to 1.4 GB to
  open (inferred from the v2 core; the day-2 gate measures it). Every cross-split count Relate returned from the v2
  core equals
  a Python count over the full CSV files (measured; the full store was never opened in Relate).
- **Full store (optional).** 5,127,854 nodes and 5,584,223 edges. It imports in 43.6 s at a 510 MB peak into 189 MB,
  over GitHub's limit. Opening it should take 4.6 to 5.9 GB (inferred from core; not opened, because this machine
  had under 6 GB free). `crosstalk build --full` builds it. It is needed only to audit an outside clip list against
  AudioSet unbalanced. It is not shipped, and the README labels it untested and memory-heavy.

**Split-name map for models (my call).** `model-table-v2.csv` uses some split names the graph lacks.
`models/split_map.csv` maps each to graph splits and sets the default `coverage`, which a row can override (see
`TRAINED_ON.coverage`). The status stays as the table gives it. A split the paper leaves unstated maps to every
non-benchmark split of that dataset with coverage subset, so its count is an upper bound.

| Table split | Graph splits | Coverage |
|---|---|---|
| fsd50k_dev | fsd50k_train and fsd50k_val | full |
| audioset_2m_train | audioset_balanced and audioset_unbalanced | full |
| audioset_unstated | audioset_balanced and audioset_unbalanced | subset |
| audioset_strong_train | the strong-label train split if loaded; otherwise audioset_balanced and audioset_unbalanced | full if loaded; otherwise subset |
| audioset_strong_unstated | wavcaps_as (WavCaps's captioned AudioSet strong-label set, eval segments included) | subset |
| audiocaps_unstated | audiocaps_train and audiocaps_val | subset |
| clotho_unstated | clotho_dev and clotho_val | subset |
| freesound_unstated (a model's own Freesound crawl) | none. A private crawl cannot be matched by ID, so the row is dropped with a log line and the model view says the model also trained on its own crawl | none |
| wavcaps_soundbible, other | none; dropped with a log line | none |
| every other name | the graph split of the same name | full |

LTU names the strong-label train split, so it maps there, never to wavcaps_as (quoted, `models-followup.md` Q3).
Only GAMA uses audioset_strong_unstated. Its 108,311 pairs are close to AudioSet-SL's 108,317 clips (quoted,
measured).

# Contracts (build plan)

P0a freezes these. A change needs both people.

## Canonical rows and splits (`crosstalk/schema.py`)

```python
class CanonicalRow(NamedTuple):
    dataset: str          # a dataset name from the split table
    split: str            # a key of SPLITS
    clip_id: str          # the dataset's own row key (split table)
    family: str           # "freesound" | "youtube"
    source_id: str        # Freesound sound ID as decimal text, or a YouTube ID; "" only for Clotho's "Not found"
    start_s: int | None   # integer seconds; None for Freesound rows and for unknown YouTube starts
    label: str            # the dataset's class field; "" for wavcaps_fs, wavcaps_as, audiocaps, clotho
    fold: int | None      # ESC-50 1..5, UrbanSound8K 1..10, otherwise None
    uploader_key: str     # 12 lowercase hex characters, or ""

class ListRow(NamedTuple):
    list_name: str        # "ub8k_esc50_vggsound" | "all_ac" | "test_ac" | "dcase2024"
    owner: str            # "WavCaps" for the first three, "DCASE 2024" for dcase2024
    family: str
    source_id: str        # Freesound ID, or the YouTube ID with WavCaps's "Y" prefix and ".wav" removed

class SplitInfo(NamedTuple):
    dataset: str
    family: str
    role: str             # "training" | "validation" | "benchmark"
    matrix_row: bool      # a row of the 01 and 02 matrices
    matrix_col: bool      # a column of the 01 and 02 matrices

SPLITS: dict[str, SplitInfo]           # the 18 rows below
LISTS: dict[str, str]                  # list_name -> owner, the four lists
NO_LABEL_DATASETS = {"wavcaps_fs", "wavcaps_as", "audiocaps", "clotho"}
class SchemaError(ValueError): ...
def uid(split: str, clip_id: str) -> str: ...            # f"{split}:{clip_id}", for example "esc50:1-100032-A-0.wav"
def validate_row(row: CanonicalRow) -> None: ...          # raises SchemaError naming the field
def validate_list_row(row: ListRow) -> None: ...
```

Rows on disk are UTF-8 CSV files whose header is exactly the field names, one file per dataset
(`build/rows/<dataset>.csv`), with list rows in `build/rows/lists.csv`. An empty cell means None. The fixture uses
the same layout: `fixtures/tiny/rows/<dataset>.csv` and `fixtures/tiny/rows/lists.csv`, with `fixtures/tiny/models.csv`
and `fixtures/tiny/class_map.csv` beside the `rows/` folder.

| Split | Dataset | Family | Role | Row | Col | `clip_id` | Size (s5, measured) |
|---|---|---|---|---|---|---|---|
| esc50 | esc50 | freesound | benchmark | no | yes | `filename` | 2,000 |
| us8k | us8k | freesound | benchmark | no | yes | soundata's clip key | 8,732 |
| fsd50k_train | fsd50k | freesound | training | yes | no | `fname` | 36,796 |
| fsd50k_val | fsd50k | freesound | validation | yes | no | `fname` | 4,170 |
| fsd50k_eval | fsd50k | freesound | benchmark | no | yes | `fname` | 10,231 |
| clotho_dev | clotho | freesound | training | yes | no | `file_name` | 3,839 |
| clotho_val | clotho | freesound | validation | yes | yes | `file_name` | 1,045 |
| clotho_eval | clotho | freesound | benchmark | no | yes | `file_name` | 1,045 |
| wavcaps_fs | wavcaps_fs | freesound | training | yes | no | `id` | 262,300 |
| wavcaps_as | wavcaps_as | youtube | training | yes | no | `id` | 108,317 |
| audiocaps_train | audiocaps | youtube | training | yes | no | `{youtube_id}_{start_time}` | 49,838 |
| audiocaps_val | audiocaps | youtube | validation | no | yes | as above | 495 |
| audiocaps_test | audiocaps | youtube | benchmark | no | yes | as above | 975 |
| audioset_balanced | audioset | youtube | training | yes | no | `{YTID}_{int(start_seconds)}` | 22,160 |
| audioset_unbalanced | audioset | youtube | training | yes | no | as above | 2,041,789 |
| audioset_eval | audioset | youtube | benchmark | no | yes | as above | 20,371 |
| vggsound_train | vggsound | youtube | training | yes | no | `{ytid}_{start}` (CSV columns 1 and 2) | 183,730 |
| vggsound_test | vggsound | youtube | benchmark | no | yes | as above | 15,446 |

The Row and Col flags reproduce the answer key's pair set (`overlap-matrix.csv`, measured), with FSD50K dev split into
train and val, so query 01 has 24 pairs and query 02 has 20. Validation splits are columns only where papers report
on them, Clotho val and AudioCaps val, and Clotho val is a row too because the answer key has it as one. Making
AudioCaps val a row is a one-flag change here. The store copies the flags onto `Split` nodes, and the queries and the
oracle both read them, so Relate and the recount cannot disagree on which pairs exist (my call).

`label` holds each dataset's class field: ESC-50's `category`; for UrbanSound8K, the class name for the class ID in
the clip key; FSD50K's `mids`, comma-separated AudioSet MIDs, because tier 2 matches MIDs through `class_map.csv`;
AudioSet's `positive_labels`; VGGSound's CSV column 3. It stays empty for Clotho, WavCaps and AudioCaps.

AudioCaps val and test list each clip five times, once per caption, so the adapter keeps one row per
`(youtube_id, start_time)`. If any uid repeats inside a split for another reason, stop and agree a suffix rule with
the other lane, because the uid is a contract.

## Raw files (`data/raw/`, lane A, PR A2)

A2 writes these paths, and the adapters and the oracle open them, so the layout is a contract between the lanes.
`sources.json` holds one entry per downloaded file, never one per zip member, and `Source.file` is the path under
`data/raw/`. `fetch` keeps each zip as downloaded and also unpacks it into `unz/` beside it. Samples under
`tests/data/` use the same relative paths, so an adapter test and a real run open the same names.

| Folder under `data/raw/` | Files | Read by |
|---|---|---|
| `esc50/` | `esc50.csv`, `esc50_LICENSE` | A3, A9 |
| `fsd50k/` | `FSD50K.ground_truth.zip` and `FSD50K.metadata.zip`; unpacked to `unz/FSD50K.ground_truth/dev.csv` and `eval.csv`, and `unz/FSD50K.metadata/dev_clips_info_FSD50K.json` and `eval_clips_info_FSD50K.json` | A3, A9 |
| `clotho/` | `clotho_metadata_development.csv`, `clotho_metadata_validation.csv`, `clotho_metadata_evaluation.csv` | A3, A9 |
| `urbansound8k/` | `urbansound8k_index_1.0.json` | A3, A9 |
| `wavcaps/` | `fsd_final.json`, `as_final.json`, `blacklist_exclude_ub8k_esc50_vggsound.json`, `blacklist_exclude_all_ac.json`, `blacklist_exclude_test_ac.json` | A3, A4, B2, A9 |
| `dcase2024/` | the forbidden-ID CSV, under the basename of its pinned URL | A4, A9 |
| `audiocaps/` | `train.csv`, `val.csv`, `test.csv` | B2, A9 |
| `audioset/` | `eval_segments.csv`, `balanced_train_segments.csv`, `unbalanced_train_segments.csv` | B1, B2, A9 |
| `vggsound/` | `vggsound.csv` | B1, A9 |

That is 21 downloaded files: the 19 distinct files behind the recon `sources.json`'s 21 entries (measured: four of
its entries are members of two zips), plus `as_final.json` and DCASE's CSV. The recon oracle read the same files from
`dl/`, `dl2/` and `unz/` folders, so A9's port changes only the paths.

## Store

The graph is s6 as written, with these additions. `Split` carries `{name, dataset, family, role, size, matrix_row,
matrix_col}`, and `size`
counts every row of the split before the core rule. `build_store` creates a `Split` node for every key of `SPLITS`,
with `size` 0 when the split has no rows, so the loader and the model recount agree on which splits exist. TRAINED_ON
carries one property s6 does not list, `edge_id`: the row's line number in `models.csv`, with the header as line 1.
`Video` and `Uploader` nodes carry one more property, `id` (`"v:<ytid>"` and `"u:<key>"`), which is the import's
ID column: `relate import` guesses an ID column's type from its first rows and has no way to declare a string ID
(measured in A5), and the real data has 98 uploader keys made only of digits. Queries read `ytid` and `key`, never
`id`. Every property column in the import files carries an explicit type, and an empty `label` imports as null.
A5 adds no constraint or index beyond the range index the import makes on each ID column.
All four `ExclusionList` nodes exist even when a list has no items in the store. `LISTS` edges go only to sources
present in the store, and the log counts the list items that
had no node. The core rule (s6) keeps every Freesound clip, every clip in a benchmark or validation split, and a
YouTube training clip only when its video sits in two or more splits.

## Query files (`queries/`, lane A)

Every file holds one or more statements, each ending with `;` at the end of a line. `store.run_file` returns one list
of row dicts per statement. These columns are what the check, the CLI and the page read.

| File | Parameters | Rows | Lands in | Recon time on core |
|---|---|---|---|---|
| `01-matrix-freesound.cypher` | none | `train_split, eval_split, level, eval_items_affected, eval_split_size, shared_sources`, one row per non-zero cell, for every pair of different Freesound splits where the row split has `matrix_row` and the column split has `matrix_col`; `level` is `"sound_id"` | A6 | 0.48 s |
| `02-matrix-youtube.cypher` | none | the same columns and the same pair rule for the YouTube family; `level` is `"video"` (same video), `"start"` (same video and same start) or `"window"` (same video and starts under 10 s apart); a null start never counts at start or window level | A10 | 0.45 s (video) |
| `03-proof-path.cypher` | `$uid` | one row per path: `eval_uid, eval_split, source_kind, source_id, train_uid, train_split, train_role, model, model_status`; a clip with no path returns one row whose train and model columns are null; an unknown uid returns no rows | A10 | 0.3 to 0.9 s |
| `04-uploader-hop.cypher` | `$class_map` (a list of `{dataset, class, mid}`: the rows of `class_map.csv` that name a MID, as `crosstalk.tier2.load_class_map` reads them), `$train` (a list of split names), `$eval` (a split name) | one row, `eval_items_affected, eval_recordings, shared_uploaders`: tier 2, the `$eval` clips with no tier 1 match whose recording shares an uploader with a `$train` clip that carries a whole MID the map gives for the eval clip's class. No tier 1 match is measured against `$train` only. Each side uses the `UPLOADED_BY` edge its own dataset names; a benchmark whose dataset names no uploader at all (UrbanSound8K) takes any dataset's edge. A count is a floor | A16 | 0.76 to 0.78 s in recon without the class-map join; 2.0 to 2.4 s with it on the shipped store |
| `05-exclusion-coverage.cypher` | none | statement 1: `list_name, owner, train_split, eval_split, eval_items_affected, covered` for WavCaps's lists on the `wavcaps_fs` and `wavcaps_as` rows, plus `list_name = "wavcaps_any"` for the union of the three; statement 2: `list_name, eval_split, eval_items, sources` for DCASE's list on `fsd50k_eval` and `clotho_eval` | A6 | not measured |
| `06-model-exposure.cypher` | `$model` (a name, or null for all) | statement 1, one row per TRAINED_ON edge and distinct reported benchmark: `model, benchmark, edge_id, train_split, status, coverage, exposure_type, affected, benchmark_size, quote, url`; statement 2, one row per model and distinct reported benchmark: `model, benchmark, low, high, benchmark_size, cleaned, overlap_statement, overlap_url`; statement 3, the strip: `model, edge, target, quote, url`; statement 4, one row per REPORTS edge: `model, benchmark, metric, value, setting, caveat, report_quote, report_url` | A12 | not measured |
| `07-audit-manifest.cypher` | `$train` (list of split names), `$eval` (a split name), `$clip_ids` (a list of uids, or null for the whole split; s9's parameter name) | `eval_uid, source_kind, source_id, train_split`, one row per affected eval clip, shared source and training split | A10 | not measured |
| `08-benchmark-overlap.cypher` | none | `train_split, eval_split, family, level, eval_items_affected, eval_split_size, shared_sources` for every ordered pair of benchmark splits, both families, at the levels of 01 and 02 | A6 | 0.9 to 2.5 s |
| `09-fold-overlap.cypher` | none | `train_split` (`"<dataset> (other folds)"`, the answer key's name), `eval_split`, `level` (`"sound_id"`), `eval_items_affected, eval_split_size, shared_sources`: clips whose recording also has clips in another fold of the same benchmark | A10 | not measured |
| `checks/wavcaps-list-agreement.cypher` | none | `listed, derived, both`: Freesound recordings on `ub8k_esc50_vggsound`; recordings with an ESC-50 or UrbanSound8K clip and a `wavcaps_fs` clip; and the size of their intersection | A6 | not measured |
| `checks/split-sizes.cypher` | none | `split, size`, one row per `Split` node. `crosstalk audit` reads the "of 2,000" from it, because 07 returns no row when nothing is affected | A6 | not measured |
| `checks/tier2-no-uploader.cypher` | `$train` (a list of split names), `$eval` (a split name) | one row, `eval_items_no_tier1, eval_items_no_uploader`: the `$eval` clips with no tier 1 match in `$train`, and how many of them sit on a recording with no uploader query 04 can use, so the hop cannot check them (1,259 UrbanSound8K slices on the shipped store) | A16 | under 1 s |

Query 06 counts benchmark clips at source level, a shared recording or video (s7), as 01 and 02 do, so Pengi's
FSD50K-train row returns 399 ESC-50 clips. `low` is the union over the model's TRAINED_ON splits where at least one
edge to the split is confirmed with coverage full. `high` is the union over every TRAINED_ON split. `affected`, `low`
and `high` all leave out sources on any list the model APPLIED (s8 step 6; that the per-edge count does too is my
call). `cleaned` is true when the model has a CLEANED_AGAINST edge to the benchmark.

The model table has 67 `reports` rows over 29 pairs of model and benchmark, and 13 pairs carry two to six metrics
(measured). So statements 1 and 2 take each benchmark once per model, and the metrics come from statement 4. One
`models.csv` line can map to two graph splits (`fsd50k_dev` maps to train and val), so a per-edge row is identified
by `(model, benchmark, edge_id, train_split)`, and a union row by `(model, benchmark)`. Statement 2 carries the
model's overlap statement, because the page shows it beside every count and lane B adds no query files.

Query 08 covers the benchmark pairs, so 01 and 02 never pair two benchmarks. LAION-CLAP's 171 (ESC-50 clips that
share a recording with FSD50K eval) is a benchmark pair, so it comes from 08, and 08 lands on day 1 with the day-1
gate.

## Model data (`models/`, lane B)

`models/models.csv` columns: `model, paper_url, role, dataset, split, metric, value, quote, quote_url, status,
coverage, exposure_type, caveat`. The first ten copy `model-table-v2.csv`. The last three are new.

| Role | `split` holds | Fields that must be set |
|---|---|---|
| `trained_on` | the table's split name, mapped through `split_map.csv` | `status` (confirmed, partial or unclear), `exposure_type` (audio and labels, audio and captions, audio only, or self-supervised), `quote`, `quote_url`; `coverage` empty means the map's default |
| `reports` | a graph benchmark split | `metric`, `value`, `quote`, `quote_url`; `caveat` holds the paper's own label on the number, quoted, or is empty |
| `applied` | a list name | `quote`, `quote_url`, `status` confirmed |
| `cleaned_against` | a graph split | `quote`, `quote_url`, `status` confirmed |
| `overlap_statement` | empty | `quote` is the paper's statement on overlap, or exactly "No statement on overlap in the paper"; one row per model |

The three mitigation rows come from `model-table-seed.csv` lines 19, 22 and 23, mapped as s17 says. LAION-CLAP's
`quote` is the Table 4 caption from s6, with `quote_url` https://retrocirce.github.io/appendix/. The seed's LAION-CLAP
(CLAP+K2C Aug.) row, line 18, is left out on purpose (s6).

`models/split_map.csv` columns: `table_split, graph_split, coverage, fallback`. Its rows are s6's table, one row per
graph split:

```
fsd50k_dev,fsd50k_train,full,
fsd50k_dev,fsd50k_val,full,
audioset_2m_train,audioset_balanced,full,
audioset_2m_train,audioset_unbalanced,full,
audioset_unstated,audioset_balanced,subset,
audioset_unstated,audioset_unbalanced,subset,
audioset_strong_train,audioset_strong_train,full,
audioset_strong_train,audioset_balanced,subset,yes
audioset_strong_train,audioset_unbalanced,subset,yes
audioset_strong_unstated,wavcaps_as,subset,
audiocaps_unstated,audiocaps_train,subset,
audiocaps_unstated,audiocaps_val,subset,
clotho_unstated,clotho_dev,subset,
clotho_unstated,clotho_val,subset,
freesound_unstated,,none,
wavcaps_soundbible,,none,
other,,none,
```

A row with `fallback` set to `yes` applies only when the same table split's other target is not a split in the store.
With cut 4 that is always true for `audioset_strong_train`. A `none` row drops the model row with a log line. A table
split that is not in the file maps to the graph split of the same name with coverage full. If that split does not
exist, the loader and the recount both fail and name the row. A row's own `coverage` overrides the map's default.

## Recount files (`oracle/`)

`oracle/expected.json`, written by `oracle/expected.py` (lane A) from `data/raw/` alone:

```json
{"generated_by": "oracle/expected.py", "raw_sha256": {"<file>": "<hex>"},
 "split_sizes": {"esc50": 2000},
 "cells": [{"query": "01", "train_split": "wavcaps_fs", "eval_split": "esc50", "level": "sound_id",
            "eval_items_affected": 1676, "eval_split_size": 2000, "shared_sources": 1247}],
 "coverage": [{"list_name": "ub8k_esc50_vggsound", "train_split": "wavcaps_fs", "eval_split": "esc50",
               "eval_items_affected": 1676, "covered": 1676}],
 "on_list": [{"list_name": "dcase2024", "eval_split": "fsd50k_eval", "eval_items": 83, "sources": 83}]}
```

`cells` holds every cell of queries 01, 02, 08 and 09 over the pairs the flags define, zeros included, so the pair set
is visible in the file. The query 09 rows use the answer key's names, `"esc50 (other folds)"` and
`"us8k (other folds)"`, as `train_split`. The example's numbers come from `overlap-matrix.csv` and s8 step 6.

A cell missing from a reference file counts as zero. `oracle/expected.py` always writes the zeros. The hand-made
fixture files (P0b) may leave them out, which is what keeps the hand count short: the flags give 116 cells for 01,
02, 08 and 09, and the fixture's 16 cases leave most of them at zero (inferred from the case table).

`oracle/model_unions.json`, written by `oracle/model_unions.py` (lane B) from canonical rows, `models.csv` and
`split_map.csv`:

```json
{"generated_by": "oracle/model_unions.py", "rows_dir": "build/rows",
 "per_edge": [{"model": "Pengi", "benchmark": "esc50", "edge_id": 3, "train_split": "fsd50k_train",
               "status": "confirmed", "coverage": "full", "exposure_type": "audio and labels", "affected": 399}],
 "unions": [{"model": "Pengi", "benchmark": "esc50", "low": 0, "high": 0, "benchmark_size": 2000, "cleaned": false}],
 "dropped": [{"model": "<name>", "table_split": "freesound_unstated", "reason": "private crawl"}]}
```

The `low` and `high` values and the `edge_id` above are placeholders for the format, not expected values.

Both answer files are committed, and a gate never overwrites them. A gate writes a fresh copy under `build/` and
diffs it with the committed one. If they differ, the file's owner regenerates and commits it (lane B for
`model_unions.json`, A9's builder for `expected.json`), and A13 waits for that merge.

## Check lines and log lines

`crosstalk/check.py` prints one line per check: `PASS matrix fsd50k_train x esc50 sound_id relate=399 recount=399`.
The last word names the reference: `recount` (from `expected.json`), `unions` (from `model_unions.json`) or
`published` (a cited constant). It exits 1 if any line says FAIL. It compares both ways: a reference cell with no
Relate row needs the value 0, and a Relate row with no reference cell is a FAIL unless its count is 0.

`crosstalk/log.py` writes JSON lines to stderr and to `build/logs/<run_id>.jsonl`:
`{"ts": "2026-12-10T10:15:02+05:30", "run_id": "20261210T101500-3f9a1c", "stage": "fetch", "event": "file_ok", ...}`.

```python
def new_run_id() -> str: ...                                     # "%Y%m%dT%H%M%S-" + 6 hex characters
def log_event(run_id: str, stage: str, event: str, **fields: object) -> None: ...
```
