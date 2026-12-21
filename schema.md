# Crosstalk schema

Crosstalk links dataset clips to their source recordings or videos. Queries use those links to count shared
sources across splits and trace them to model training claims.

## Graph model

```
(:Split {name, dataset, family, role, size, matrix_row, matrix_col})
(:Clip {uid, dataset, split, clip_id, label, start_s, fold})
(:Recording {fsid})
(:Video {id, ytid})
(:Uploader {id, key})
(:ExclusionList {name, owner})
(:Model {name, paper_url, overlap_statement, overlap_statement_url})

(:Clip)-[:IN_SPLIT]->(:Split)
(:Clip)-[:CUT_FROM]->(:Recording)
(:Clip)-[:FROM_VIDEO]->(:Video)
(:Recording)-[:UPLOADED_BY {source}]->(:Uploader)
(:ExclusionList)-[:LISTS]->(:Recording)
(:ExclusionList)-[:LISTS]->(:Video)
(:Model)-[:TRAINED_ON {status, coverage, exposure_type, quote, url, edge_id}]->(:Split)
(:Model)-[:REPORTS {metric, value, setting, caveat, quote, url}]->(:Split)
(:Model)-[:APPLIED {quote, url}]->(:ExclusionList)
(:Model)-[:CLEANED_AGAINST {quote, url}]->(:Split)
```

`Recording.fsid` is a Freesound sound ID stored as an integer. `Video.ytid` is a YouTube video ID stored as text.
A Clotho row whose source is marked "Not found" still has a `Clip` node and has no `CUT_FROM` edge.

`Uploader.key` is a stable pseudonym. The adapters keep raw uploader names out of canonical rows, the store, logs,
and the site. The keys can be recomputed from public metadata and linked to public Freesound IDs. See
[DATA_LICENSES.md](DATA_LICENSES.md). The `source` property on `UPLOADED_BY` names the dataset that supplied the
key. The build keeps one edge per distinct recording, key, and dataset.

`TRAINED_ON.edge_id` is the row's line number in `models/models.csv`, with the header at line 1. Each mapped split
gets its own edge. The loader accepts `confirmed`, `partial`, and `unclear` for `status`. A confirmed row identifies
the split from the paper or a successor's account supported by the original paper's counts. A partial row leaves
the split or subset uncertain. An unclear row records ambiguous evidence.

`TRAINED_ON.coverage` is `full` or `subset`. Coverage describes the stated training split. Counts use the dataset
lists in Crosstalk. The model view documents download gaps for AudioSet, AudioCaps, and VGGSound. Where the paper
downloaded fewer clips, the count is an upper bound if its download used the same list. LTU's AudioSet sample and
its encoder's AudioSet training have separate edges. The sample has subset coverage and the encoder has full
coverage.

`REPORTS.setting` comes from the CSV's `dataset` column and distinguishes multiple results on one split.
`REPORTS.caveat` carries the paper's qualification on the result when available. Each `Model` has an overlap
statement with its source URL. The table uses "No statement on overlap in the paper" when the paper is silent.

`APPLIED` means the model's training data excluded sources on a list. The WavCaps paper describes removing
overlaps and links to a folder of lists. Crosstalk infers the three individual list edges for WavCaps HTSAT-BERT.

`CLEANED_AGAINST` means the training data excluded overlaps with a particular split. LAION-CLAP used ESC-50 and
UrbanSound8K, and MMAudio used VGGSound test and AudioCaps test. These three models have only mitigation edges.
The seven models with `REPORTS` edges have no recorded mitigation edges. See the quotations and sources in
[models/models.csv](models/models.csv).

A `TRAINED_ON` edge can point to a split of any role. Microsoft CLAP 2022 has edges to Clotho evaluation and
AudioCaps test based on the successor paper. The table marks them confirmed and partial, respectively. The Clotho
evaluation edge gives 34 ESC-50 clips and 209 UrbanSound8K slices in the model exposure query. The matrix counts
the same split pairs as benchmark overlap.

## Canonical rows and splits

[crosstalk/schema.py](crosstalk/schema.py) defines the canonical row types and validates their values.

```python
class CanonicalRow(NamedTuple):
	dataset: str
	split: str
	clip_id: str
	family: str
	source_id: str
	start_s: int | None
	label: str
	fold: int | None
	uploader_key: str

class ListRow(NamedTuple):
	list_name: str
	owner: str
	family: str
	source_id: str

class SplitInfo(NamedTuple):
	dataset: str
	family: str
	role: str
	matrix_row: bool
	matrix_col: bool
```

`SPLITS` maps a split name to its `SplitInfo`. A canonical row's dataset and family must match its split.
`uid(split, clip_id)` joins the split name and clip ID as `<split>:<clip_id>`. The canonical `source_id` is decimal
text for Freesound IDs and text for YouTube IDs. An empty source ID is allowed for Clotho. `start_s` is a
non-negative whole second or `None`. It is always `None` for Freesound rows. ESC-50 folds run from 1 to 5 and
UrbanSound8K folds from 1 to 10. Other datasets use `None`. An uploader key is 12 lowercase hex characters or
an empty string.

`LISTS` maps `ub8k_esc50_vggsound`, `all_ac`, and `test_ac` to `WavCaps`, and `dcase2024` to `DCASE 2024`.
A list row must use the named list's owner, the `freesound` or `youtube` family, and a nonempty source ID.
The list adapter strips WavCaps's `Y` prefix and `.wav` suffix from YouTube IDs. `validate_row` and
`validate_list_row` raise `SchemaError` naming the first invalid field.

The CSV files use UTF-8 and the field names above in order as their headers. The build reads
`build/rows/<dataset>.csv` and `build/rows/lists.csv`. Empty `start_s` and `fold` cells read as `None`. Text cells
read as strings, including empty strings. [fixtures/tiny/rows/](fixtures/tiny/rows) uses the same layout.

| Split | Dataset | Family | Role | Row | Col | `clip_id` | Full size |
|---|---|---|---|---|---|---|---|
| esc50 | esc50 | freesound | benchmark | no | yes | `filename` | 2,000 |
| us8k | us8k | freesound | benchmark | no | yes | Soundata clip key | 8,732 |
| fsd50k_train | fsd50k | freesound | training | yes | no | `fname` | 36,796 |
| fsd50k_val | fsd50k | freesound | validation | yes | no | `fname` | 4,170 |
| fsd50k_eval | fsd50k | freesound | benchmark | no | yes | `fname` | 10,231 |
| clotho_dev | clotho | freesound | training | yes | no | `file_name` | 3,839 |
| clotho_val | clotho | freesound | validation | yes | yes | `file_name` | 1,045 |
| clotho_eval | clotho | freesound | benchmark | no | yes | `file_name` | 1,045 |
| wavcaps_fs | wavcaps_fs | freesound | training | yes | no | Sound ID parsed from `id` | 262,300 |
| wavcaps_as | wavcaps_as | youtube | training | yes | no | `id` | 108,317 |
| audiocaps_train | audiocaps | youtube | training | yes | no | `{youtube_id}_{int(start_time)}` | 49,838 |
| audiocaps_val | audiocaps | youtube | validation | no | yes | `{youtube_id}_{int(start_time)}` | 495 |
| audiocaps_test | audiocaps | youtube | benchmark | no | yes | `{youtube_id}_{int(start_time)}` | 975 |
| audioset_balanced | audioset | youtube | training | yes | no | `{YTID}_{int(start_seconds)}` | 22,160 |
| audioset_unbalanced | audioset | youtube | training | yes | no | `{YTID}_{int(start_seconds)}` | 2,041,789 |
| audioset_eval | audioset | youtube | benchmark | no | yes | `{YTID}_{int(start_seconds)}` | 20,371 |
| vggsound_train | vggsound | youtube | training | yes | no | `{ytid}_{int(start)}` | 183,730 |
| vggsound_test | vggsound | youtube | benchmark | no | yes | `{ytid}_{int(start)}` | 15,446 |

The Row and Col flags set `matrix_row` and `matrix_col`. The Freesound matrix has 24 pairs and the YouTube matrix
has 20. Clotho validation is both a row and a column. AudioCaps validation is a column. Full split sizes come
from [oracle/expected.json](oracle/expected.json).

The `label` field holds ESC-50's `category`, the UrbanSound8K class name, FSD50K's comma-separated `mids`,
AudioSet's `positive_labels`, or VGGSound's third CSV column. Clotho, WavCaps, and AudioCaps leave it empty.
The AudioCaps adapter keeps one row per video and start, even when several caption rows describe the same clip.

WavCaps AudioSet-SL captions AudioSet's strong-label set, which includes evaluation segments. It gives a video
ID but no start second. The adapter borrows the start from the AudioSet segment tables when available. Counts at
the start and window levels that use these starts are inferred. AudioCaps comes from AudioSet unbalanced. All
975 test clips and all 495 validation clips share a video with that split.

## Raw files

[sources.json](sources.json) lists the 21 files fetched under `data/raw/`. Each `file` path is relative to that
directory. The fetch command keeps each zip and extracts its members into `unz/` beside it. The adapters and the
recount read the same layout. Tests use metadata samples under [tests/data/](tests/data).

| Folder under `data/raw/` | Files |
|---|---|
| `esc50/` | `esc50.csv`, `esc50_LICENSE` |
| `fsd50k/` | `FSD50K.ground_truth.zip`, `FSD50K.metadata.zip`. The adapters and recount read `unz/FSD50K.ground_truth/dev.csv`, `unz/FSD50K.ground_truth/eval.csv`, `unz/FSD50K.metadata/dev_clips_info_FSD50K.json`, and `unz/FSD50K.metadata/eval_clips_info_FSD50K.json`. |
| `clotho/` | `clotho_metadata_development.csv`, `clotho_metadata_validation.csv`, `clotho_metadata_evaluation.csv` |
| `urbansound8k/` | `urbansound8k_index_1.0.json` |
| `wavcaps/` | `fsd_final.json`, `as_final.json`, `blacklist_exclude_ub8k_esc50_vggsound.json`, `blacklist_exclude_all_ac.json`, `blacklist_exclude_test_ac.json` |
| `dcase2024/` | `dcase2024_task6_excluded_freesound_ids.csv` |
| `audiocaps/` | `train.csv`, `val.csv`, `test.csv` |
| `audioset/` | `eval_segments.csv`, `balanced_train_segments.csv`, `unbalanced_train_segments.csv` |
| `vggsound/` | `vggsound.csv` |

## Store

The shipped store, `data/crosstalk.rl`, has 1,316,360 nodes and 1,967,817 relationships in 79,720,448 bytes.
`MATCH (n) RETURN count(n)` counts the nodes and `MATCH ()-[r]->() RETURN count(r)` counts the relationships.
The store includes all 5,929 Clotho clips and 28,682 distinct uploader keys. The browser Explorer excludes
Clotho clips and uploader nodes.

The store keeps all Freesound clips and all clips in benchmark and validation splits. It keeps a YouTube training
clip when its video appears in at least two splits. `Split.size` counts all canonical rows in that split before
this filter. The build writes a `Split` node for every split, including those of size zero.

`Video.id` and `Uploader.id` are the import IDs, with the prefixes `v:` and `u:` respectively. The prefixes keep
Relate from inferring a numeric type. Queries use the separate typed properties `ytid` and `key`. The build
imports an empty `label` as null. The import creates range indexes on the ID columns.

The build writes all four `ExclusionList` nodes. It adds `LISTS` edges only for sources in the store and logs the
count of list items with no matching source. [crosstalk/build.py](crosstalk/build.py) defines the import headers.
[crosstalk/load_models.py](crosstalk/load_models.py) writes the model nodes and edges.

## Query files

Each statement in [queries/](queries) ends with a semicolon at the end of a line.
`store.run_file` returns one list of row dictionaries per statement.

| File | Parameters | Rows |
|---|---|---|
| `01-matrix-freesound.cypher` | none | `train_split, eval_split, level, eval_items_affected, eval_split_size, shared_sources`. One row per nonzero cell for different Freesound splits with the row and column flags. The level is `sound_id`. |
| `02-matrix-youtube.cypher` | none | The same columns and pair rule for YouTube, in three statements. The levels are `video` for the same video, `start` for the same video and start second, and `window` for the same video and starts under 10 seconds apart. The last two levels require known starts. |
| `03-proof-path.cypher` | `$uid` | `eval_uid, eval_split, source_kind, source_id, train_uid, train_split, train_role, model, model_status`. One row per path from the clip through a shared source to another split and any model trained on it. A clip with no path has one row with null train and model columns. An unknown UID has no rows. |
| `04-uploader-hop.cypher` | `$class_map` (list of `{dataset, class, mid}` objects with a MID from `class_map.csv`), `$train` (list of split names), `$eval` (split name) | One row, `eval_items_affected, eval_recordings, shared_uploaders`. Counts eval clips with no shared recording in the selected training splits when a training clip shares the uploader and its label contains a whole AudioSet MID mapped to the eval clip's class. |
| `05-exclusion-coverage.cypher` | none | Statement 1 returns `list_name, owner, train_split, eval_split, eval_items_affected, covered` for the WavCaps lists on the `wavcaps_fs` and `wavcaps_as` rows, including `wavcaps_any` for the union. `covered` counts affected clips whose shared source is listed. Statement 2 returns `list_name, eval_split, eval_items, sources` for the DCASE list on `fsd50k_eval` and `clotho_eval`. |
| `06-model-exposure.cypher` | `$model` (model name or null for all) | Statement 1 returns `model, benchmark, edge_id, train_split, status, coverage, exposure_type, affected, benchmark_size, quote, url`. Statement 2 returns `model, benchmark, low, high, benchmark_size, cleaned, overlap_statement, overlap_url`. Statement 3 returns `model, edge, target, quote, url` for mitigation edges. Statement 4 returns `model, benchmark, metric, value, setting, caveat, report_quote, report_url` for each `REPORTS` edge. |
| `07-audit-manifest.cypher` | `$train` (list of split names), `$eval` (split name), `$clip_ids` (list of UIDs or null for the whole split) | `eval_uid, source_kind, source_id, train_split`. One row per affected eval clip, shared source, and training split. |
| `08-benchmark-overlap.cypher` | none | `train_split, eval_split, family, level, eval_items_affected, eval_split_size, shared_sources`. One row per nonzero cell for ordered pairs of different benchmark splits in the same family. Uses the levels in queries 01 and 02. |
| `09-fold-overlap.cypher` | none | `train_split, eval_split, level, eval_items_affected, eval_split_size, shared_sources`. Counts clips whose recording also has a clip in another fold of the same benchmark. The level is `sound_id` and `train_split` is `"<dataset> (other folds)"`. |
| `checks/wavcaps-list-agreement.cypher` | none | `listed, derived, both`. Counts Freesound recordings on `ub8k_esc50_vggsound`, recordings with a WavCaps FreeSound clip and an ESC-50 or UrbanSound8K clip, and the intersection. |
| `checks/split-sizes.cypher` | none | `split, size`. One row per split. The audit uses this denominator even when query 07 returns zero rows. |
| `checks/tier2-no-uploader.cypher` | `$train` (list of split names), `$eval` (split name) | One row, `eval_items_no_tier1, eval_items_no_uploader`. Counts eval clips without a shared recording in the selected training splits and how many of those have no usable uploader edge for query 04. |

Query 04 uses the uploader edge supplied by the clip's own dataset on each side. If the eval dataset supplies no uploader
edges for that split, as with UrbanSound8K, the query accepts any dataset's uploader edge for the eval
recording. Clips with no usable uploader or class mapping fall outside the count, so the result is a lower bound.

Query 06 counts distinct benchmark clips at the source level. A clip is affected when a training clip shares its
Freesound recording or YouTube video. The query leaves out sources on lists the model `APPLIED` from `affected`,
`low`, and `high`. The `low` union includes splits with at least one confirmed, full `TRAINED_ON` edge. The
`high` union includes all of the model's `TRAINED_ON` splits. The query omits comparisons of a split with itself.
`cleaned` indicates a `CLEANED_AGAINST` edge to the benchmark.

Statement 1 returns one row per training edge and distinct reported benchmark, including zero counts. The
row key is `(model, benchmark, edge_id, train_split)` because a CSV line can map to more than one split.
Statement 2 gives one row per `(model, benchmark)`. Query 08 handles the benchmark pairs. For example, 171 ESC-50
clips share a recording with FSD50K evaluation. Pengi's FSD50K training edge gives 399 ESC-50 clips in query 06.

## Model data

[models/models.csv](models/models.csv) has the columns `model, paper_url, role, dataset, split, metric, value,
quote, quote_url, status, coverage, exposure_type, caveat`. The loader requires `model`, `role`, `quote`, and
`quote_url` for every row. If multiple rows supply a `paper_url` for one model, the URLs must agree.

| Role | `split` holds | Other fields |
|---|---|---|
| `trained_on` | A table split name, resolved through `models/split_map.csv` | `status` and `exposure_type` are required. Exposure types are `audio and labels`, `audio and captions`, `audio only`, and `self-supervised`. Empty `coverage` uses the map's default. |
| `reports` | The graph split evaluated | `metric` and numeric `value` are required. `dataset` supplies the setting. `caveat` holds the paper's qualification or is empty. |
| `applied` | An exclusion list name | `status` must be `confirmed`. |
| `cleaned_against` | A graph split | `status` must be `confirmed`. |
| `overlap_statement` | Empty | Exactly one row per model. `quote` is the paper's overlap statement or "No statement on overlap in the paper". |

The three mitigation entries come from [models/source/model-table-seed.csv](models/source/model-table-seed.csv)
lines 19, 22, and 23. The LAION-CLAP mitigation edges cite the Table 4 caption of its online appendix. The
LAION-CLAP (CLAP+K2C Aug.) result on line 18 is omitted because its sources disagree about VGGSound overlap.

[models/split_map.csv](models/split_map.csv) has the columns `table_split, graph_split, coverage, fallback`.
The table summarizes the mappings.

| Table split | Graph splits | Default coverage |
|---|---|---|
| `fsd50k_dev` | `fsd50k_train`, `fsd50k_val` | full |
| `audioset_2m_train` | `audioset_balanced`, `audioset_unbalanced` | full |
| `audioset_unstated` | `audioset_balanced`, `audioset_unbalanced` | subset |
| `audioset_strong_train` | `audioset_strong_train` if present. Otherwise `audioset_balanced`, `audioset_unbalanced`. | full for the strong-label split, subset for the fallback |
| `audioset_strong_unstated` | `wavcaps_as` | subset |
| `audiocaps_unstated` | `audiocaps_train`, `audiocaps_val` | subset |
| `clotho_unstated` | `clotho_dev`, `clotho_val` | subset |
| `freesound_unstated`, `wavcaps_soundbible`, `other` | No target | none |
| Any name absent from the map | The graph split of the same name | full |

The loader uses existing primary targets first. It uses targets flagged `fallback=yes` only if none of the
primary targets exist. The shipped store uses the fallback for `audioset_strong_train`. Coverage `none` drops
the training row and logs the reason. This includes private Freesound crawls. If a mapping requires a target and
none exists, the loader and recount report the row as an error. Nonempty row coverage overrides the map.

## Recount files

[oracle/expected.py](oracle/expected.py) recounts the metadata in `data/raw/` independently of the graph.
[oracle/expected.json](oracle/expected.json) contains `generated_by`, `raw_sha256`, `split_sizes`, `cells`,
`coverage`, and `on_list`. The `cells` entries contain `query, train_split, eval_split, level, eval_items_affected,
eval_split_size, shared_sources`. They list all 116 cells for queries 01, 02, 08, and 09, including zeros.
The `coverage` entries contain `list_name, train_split, eval_split, eval_items_affected, covered`. The `on_list`
entries contain `list_name, eval_split, eval_items, sources`.

[oracle/model_unions.py](oracle/model_unions.py) recounts model exposure from the canonical rows and the model
and split-map CSV files. [oracle/model_unions.json](oracle/model_unions.json) contains `generated_by`, `rows_dir`,
`per_edge`, `unions`, and `dropped`. The `per_edge` entries contain `model, benchmark, edge_id, train_split, status, coverage, exposure_type,
affected`. The `unions` entries contain `model, benchmark, low, high, benchmark_size, cleaned`. Each `dropped`
entry records `model, table_split, reason`.

The build writes fresh recounts under `build/` and checks them against the committed files. It compares cell
recounts when raw files are provided and model recounts when a model table and reference are available.

## Check lines and log lines

[crosstalk/check.py](crosstalk/check.py) prints one line per check, such as
`PASS matrix fsd50k_train x esc50 sound_id relate=399 recount=399`. The field after `relate` names the
comparison source. Examples include `recount`, `unions`, and `published`. A missing matrix cell on either side
counts as zero. A nonzero difference fails the check, and any failed check gives it exit status 1. The small fixture can omit zero cells.

[crosstalk/log.py](crosstalk/log.py) writes JSON lines to stderr and `build/logs/<run_id>.jsonl`. Each record
has `ts`, `run_id`, `stage`, and `event`, plus fields specific to the event. Run IDs combine a timestamp in
`%Y%m%dT%H%M%S` format with a hyphen and six lowercase hex characters.
