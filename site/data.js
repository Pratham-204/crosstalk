// Written by crosstalk/export_page.py. Do not edit; export again.
window.CROSSTALK = {
 "benchmark_pairs": [
  {
   "eval_items_affected": 1,
   "eval_split": "fsd50k_eval",
   "eval_split_size": 1,
   "family": "freesound",
   "level": "sound_id",
   "shared_sources": 1,
   "train_split": "esc50"
  },
  {
   "eval_items_affected": 1,
   "eval_split": "esc50",
   "eval_split_size": 5,
   "family": "freesound",
   "level": "sound_id",
   "shared_sources": 1,
   "train_split": "fsd50k_eval"
  },
  {
   "eval_items_affected": 1,
   "eval_split": "vggsound_test",
   "eval_split_size": 2,
   "family": "youtube",
   "level": "video",
   "shared_sources": 1,
   "train_split": "audioset_eval"
  },
  {
   "eval_items_affected": 1,
   "eval_split": "audioset_eval",
   "eval_split_size": 3,
   "family": "youtube",
   "level": "video",
   "shared_sources": 1,
   "train_split": "vggsound_test"
  }
 ],
 "coverage": {
  "dcase": [
   {
    "eval_items": 1,
    "eval_split": "clotho_eval",
    "list_name": "dcase2024",
    "sources": 1
   }
  ],
  "wavcaps": [
   {
    "covered": 0,
    "eval_items_affected": 1,
    "eval_split": "audioset_eval",
    "list_name": "all_ac",
    "owner": "WavCaps",
    "train_split": "wavcaps_as"
   },
   {
    "covered": 0,
    "eval_items_affected": 1,
    "eval_split": "audioset_eval",
    "list_name": "test_ac",
    "owner": "WavCaps",
    "train_split": "wavcaps_as"
   },
   {
    "covered": 0,
    "eval_items_affected": 1,
    "eval_split": "audioset_eval",
    "list_name": "ub8k_esc50_vggsound",
    "owner": "WavCaps",
    "train_split": "wavcaps_as"
   },
   {
    "covered": 0,
    "eval_items_affected": 1,
    "eval_split": "audioset_eval",
    "list_name": "wavcaps_any",
    "owner": "WavCaps",
    "train_split": "wavcaps_as"
   },
   {
    "covered": 0,
    "eval_items_affected": 1,
    "eval_split": "vggsound_test",
    "list_name": "all_ac",
    "owner": "WavCaps",
    "train_split": "wavcaps_as"
   },
   {
    "covered": 0,
    "eval_items_affected": 1,
    "eval_split": "vggsound_test",
    "list_name": "test_ac",
    "owner": "WavCaps",
    "train_split": "wavcaps_as"
   },
   {
    "covered": 0,
    "eval_items_affected": 1,
    "eval_split": "vggsound_test",
    "list_name": "ub8k_esc50_vggsound",
    "owner": "WavCaps",
    "train_split": "wavcaps_as"
   },
   {
    "covered": 0,
    "eval_items_affected": 1,
    "eval_split": "vggsound_test",
    "list_name": "wavcaps_any",
    "owner": "WavCaps",
    "train_split": "wavcaps_as"
   },
   {
    "covered": 0,
    "eval_items_affected": 3,
    "eval_split": "esc50",
    "list_name": "all_ac",
    "owner": "WavCaps",
    "train_split": "wavcaps_fs"
   },
   {
    "covered": 0,
    "eval_items_affected": 3,
    "eval_split": "esc50",
    "list_name": "test_ac",
    "owner": "WavCaps",
    "train_split": "wavcaps_fs"
   },
   {
    "covered": 2,
    "eval_items_affected": 3,
    "eval_split": "esc50",
    "list_name": "ub8k_esc50_vggsound",
    "owner": "WavCaps",
    "train_split": "wavcaps_fs"
   },
   {
    "covered": 2,
    "eval_items_affected": 3,
    "eval_split": "esc50",
    "list_name": "wavcaps_any",
    "owner": "WavCaps",
    "train_split": "wavcaps_fs"
   },
   {
    "covered": 0,
    "eval_items_affected": 1,
    "eval_split": "fsd50k_eval",
    "list_name": "all_ac",
    "owner": "WavCaps",
    "train_split": "wavcaps_fs"
   },
   {
    "covered": 0,
    "eval_items_affected": 1,
    "eval_split": "fsd50k_eval",
    "list_name": "test_ac",
    "owner": "WavCaps",
    "train_split": "wavcaps_fs"
   },
   {
    "covered": 0,
    "eval_items_affected": 1,
    "eval_split": "fsd50k_eval",
    "list_name": "ub8k_esc50_vggsound",
    "owner": "WavCaps",
    "train_split": "wavcaps_fs"
   },
   {
    "covered": 0,
    "eval_items_affected": 1,
    "eval_split": "fsd50k_eval",
    "list_name": "wavcaps_any",
    "owner": "WavCaps",
    "train_split": "wavcaps_fs"
   }
  ]
 },
 "folds": [
  {
   "eval_items_affected": 2,
   "eval_split": "esc50",
   "eval_split_size": 5,
   "level": "sound_id",
   "shared_sources": 1,
   "train_split": "esc50 (other folds)"
  }
 ],
 "generated_by": "crosstalk/export_page.py",
 "matrix": {
  "freesound": [
   {
    "eval_items_affected": 1,
    "eval_split": "clotho_eval",
    "eval_split_size": 1,
    "level": "sound_id",
    "shared_sources": 1,
    "train_split": "fsd50k_train"
   },
   {
    "eval_items_affected": 2,
    "eval_split": "esc50",
    "eval_split_size": 5,
    "level": "sound_id",
    "shared_sources": 1,
    "train_split": "fsd50k_train"
   },
   {
    "eval_items_affected": 1,
    "eval_split": "us8k",
    "eval_split_size": 1,
    "level": "sound_id",
    "shared_sources": 1,
    "train_split": "fsd50k_val"
   },
   {
    "eval_items_affected": 3,
    "eval_split": "esc50",
    "eval_split_size": 5,
    "level": "sound_id",
    "shared_sources": 2,
    "train_split": "wavcaps_fs"
   },
   {
    "eval_items_affected": 1,
    "eval_split": "fsd50k_eval",
    "eval_split_size": 1,
    "level": "sound_id",
    "shared_sources": 1,
    "train_split": "wavcaps_fs"
   }
  ],
  "youtube": [
   {
    "eval_items_affected": 1,
    "eval_split": "audiocaps_test",
    "eval_split_size": 1,
    "level": "start",
    "shared_sources": 1,
    "train_split": "audioset_unbalanced"
   },
   {
    "eval_items_affected": 1,
    "eval_split": "audioset_eval",
    "eval_split_size": 3,
    "level": "start",
    "shared_sources": 1,
    "train_split": "wavcaps_as"
   },
   {
    "eval_items_affected": 1,
    "eval_split": "audiocaps_test",
    "eval_split_size": 1,
    "level": "video",
    "shared_sources": 1,
    "train_split": "audioset_unbalanced"
   },
   {
    "eval_items_affected": 1,
    "eval_split": "audioset_eval",
    "eval_split_size": 3,
    "level": "video",
    "shared_sources": 1,
    "train_split": "vggsound_train"
   },
   {
    "eval_items_affected": 1,
    "eval_split": "audioset_eval",
    "eval_split_size": 3,
    "level": "video",
    "shared_sources": 1,
    "train_split": "wavcaps_as"
   },
   {
    "eval_items_affected": 1,
    "eval_split": "vggsound_test",
    "eval_split_size": 2,
    "level": "video",
    "shared_sources": 1,
    "train_split": "wavcaps_as"
   },
   {
    "eval_items_affected": 1,
    "eval_split": "audiocaps_test",
    "eval_split_size": 1,
    "level": "window",
    "shared_sources": 1,
    "train_split": "audioset_unbalanced"
   },
   {
    "eval_items_affected": 1,
    "eval_split": "audioset_eval",
    "eval_split_size": 3,
    "level": "window",
    "shared_sources": 1,
    "train_split": "wavcaps_as"
   }
  ]
 },
 "relate_version": "1.5.0",
 "splits": {
  "audiocaps_test": {
   "dataset": "audiocaps",
   "family": "youtube",
   "matrix_col": true,
   "matrix_row": false,
   "role": "benchmark",
   "size": 1
  },
  "audiocaps_train": {
   "dataset": "audiocaps",
   "family": "youtube",
   "matrix_col": false,
   "matrix_row": true,
   "role": "training",
   "size": 0
  },
  "audiocaps_val": {
   "dataset": "audiocaps",
   "family": "youtube",
   "matrix_col": true,
   "matrix_row": false,
   "role": "validation",
   "size": 0
  },
  "audioset_balanced": {
   "dataset": "audioset",
   "family": "youtube",
   "matrix_col": false,
   "matrix_row": true,
   "role": "training",
   "size": 0
  },
  "audioset_eval": {
   "dataset": "audioset",
   "family": "youtube",
   "matrix_col": true,
   "matrix_row": false,
   "role": "benchmark",
   "size": 3
  },
  "audioset_unbalanced": {
   "dataset": "audioset",
   "family": "youtube",
   "matrix_col": false,
   "matrix_row": true,
   "role": "training",
   "size": 2
  },
  "clotho_dev": {
   "dataset": "clotho",
   "family": "freesound",
   "matrix_col": false,
   "matrix_row": true,
   "role": "training",
   "size": 1
  },
  "clotho_eval": {
   "dataset": "clotho",
   "family": "freesound",
   "matrix_col": true,
   "matrix_row": false,
   "role": "benchmark",
   "size": 1
  },
  "clotho_val": {
   "dataset": "clotho",
   "family": "freesound",
   "matrix_col": true,
   "matrix_row": true,
   "role": "validation",
   "size": 0
  },
  "esc50": {
   "dataset": "esc50",
   "family": "freesound",
   "matrix_col": true,
   "matrix_row": false,
   "role": "benchmark",
   "size": 5
  },
  "fsd50k_eval": {
   "dataset": "fsd50k",
   "family": "freesound",
   "matrix_col": true,
   "matrix_row": false,
   "role": "benchmark",
   "size": 1
  },
  "fsd50k_train": {
   "dataset": "fsd50k",
   "family": "freesound",
   "matrix_col": false,
   "matrix_row": true,
   "role": "training",
   "size": 2
  },
  "fsd50k_val": {
   "dataset": "fsd50k",
   "family": "freesound",
   "matrix_col": false,
   "matrix_row": true,
   "role": "validation",
   "size": 1
  },
  "us8k": {
   "dataset": "us8k",
   "family": "freesound",
   "matrix_col": true,
   "matrix_row": false,
   "role": "benchmark",
   "size": 1
  },
  "vggsound_test": {
   "dataset": "vggsound",
   "family": "youtube",
   "matrix_col": true,
   "matrix_row": false,
   "role": "benchmark",
   "size": 2
  },
  "vggsound_train": {
   "dataset": "vggsound",
   "family": "youtube",
   "matrix_col": false,
   "matrix_row": true,
   "role": "training",
   "size": 1
  },
  "wavcaps_as": {
   "dataset": "wavcaps_as",
   "family": "youtube",
   "matrix_col": false,
   "matrix_row": true,
   "role": "training",
   "size": 2
  },
  "wavcaps_fs": {
   "dataset": "wavcaps_fs",
   "family": "freesound",
   "matrix_col": false,
   "matrix_row": true,
   "role": "training",
   "size": 2
  }
 },
 "store": {
  "file": "tiny.rl",
  "fixture": true,
  "nodes": 59,
  "relationships": 53,
  "sha256": "d820b88fdc5a6f42647e8205a107882f424c13540dbc50eb8c65fb4428af0d72"
 },
 "worked": [
  {
   "paths": [
    {
     "eval_split": "esc50",
     "eval_uid": "esc50:1-1001-A-0.wav",
     "model": null,
     "model_status": null,
     "source_id": "1001",
     "source_kind": "recording",
     "train_role": "training",
     "train_split": "fsd50k_train",
     "train_uid": "fsd50k_train:1001"
    },
    {
     "eval_split": "esc50",
     "eval_uid": "esc50:1-1001-A-0.wav",
     "model": null,
     "model_status": null,
     "source_id": "1001",
     "source_kind": "recording",
     "train_role": "training",
     "train_split": "wavcaps_fs",
     "train_uid": "wavcaps_fs:1001"
    }
   ],
   "uid": "esc50:1-1001-A-0.wav"
  },
  {
   "paths": [
    {
     "eval_split": "audioset_eval",
     "eval_uid": "audioset_eval:fixtureVidA_30",
     "model": null,
     "model_status": null,
     "source_id": "fixtureVidA",
     "source_kind": "video",
     "train_role": "training",
     "train_split": "wavcaps_as",
     "train_uid": "wavcaps_as:YfixtureVidA.wav"
    }
   ],
   "uid": "audioset_eval:fixtureVidA_30"
  }
 ]
};
