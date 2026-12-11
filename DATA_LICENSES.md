# Data licences

The Apache License 2.0 in [LICENSE](LICENSE) covers Crosstalk's code. It does not cover the datasets. Each dataset
keeps the terms its authors gave it, and you must follow those terms when you fetch its files or use the store.

## What the store holds

Crosstalk reads metadata files only. It downloads no audio and no video.

The shipped store, `data/crosstalk.rl`, holds clip IDs, source IDs (Freesound recording IDs and YouTube video IDs),
split membership, class labels, fold numbers and start seconds. It holds no audio, no captions, no descriptions, no
tags and no uploader names.

## Each dataset's terms

The key in the first column is the dataset's name in [sources.json](sources.json), which also gives the address and
SHA-256 of every file.

| Key | Dataset | Terms | What Crosstalk reads |
|---|---|---|---|
| `esc50` | ESC-50 | CC BY-NC 3.0. The ESC-10 subset is CC BY 3.0. | Clip names, folds, classes and source recording IDs. The attribution file, for uploader keys only. |
| `us8k` | UrbanSound8K | CC BY-NC 4.0 (Zenodo record 1203745). | Slice names, folds, classes and source recording IDs, through the index file of the soundata library. We did not check the licence of that index file. |
| `fsd50k` | FSD50K | CC BY 4.0 for the dataset. Each clip keeps its own Freesound licence (CC0, CC BY, CC BY-NC or Sampling+). | Clip IDs, splits and labels. The clip info file, for uploader keys only. |
| `clotho` | Clotho v2.1 | Each audio file keeps its Freesound licence. The captions are under Tampere University's non-commercial licence. | Clip names, splits and source recording IDs. The uploader column, for uploader keys only. No caption. |
| `wavcaps_fs` | WavCaps, FreeSound part | The Hugging Face card says CC BY 4.0. The README says "Only academic uses are allowed". | Freesound recording IDs. The author field, for uploader keys only. No caption or description. |
| `wavcaps_as` | WavCaps, AudioSet-SL part | The same terms as the FreeSound part. | YouTube video IDs and start seconds. No caption. |
| `audiocaps` | AudioCaps | Its README says "free to use for academic purposes only". | YouTube video IDs, start seconds and splits. No caption. |
| `audioset` | AudioSet | CC BY 4.0. | YouTube video IDs, start seconds, labels and splits. |
| `vggsound` | VGGSound | CC BY 4.0. | YouTube video IDs, start seconds, labels and splits. |
| `lists` | Exclusion lists | WavCaps's three lists carry WavCaps's terms. DCASE 2024 published its list of excluded Freesound IDs on the Task 6 page. We did not find a licence for it. | The listed IDs. |

## Academic-only datasets

WavCaps and AudioCaps allow academic use only. The team decided to ship their IDs and split membership in the store,
and nothing else from them. On the demo page, in screenshots and in the video, their data appears only as counts and
a few IDs.

A stricter reading is possible: that a hackathon entry is not academic use. The team accepted that risk on 9
December 2026 and records it here.

## The mirror

Five files are also attached to this repository's release, so a rebuild still works if an upstream address changes:
the three AudioSet CSV files, the VGGSound CSV file and FSD50K's ground-truth archive. All five are CC BY 4.0 and
name no person. `crosstalk fetch` checks a mirrored file against the same SHA-256 as the original.

FSD50K's clip info file is not mirrored, because it carries an uploader field. Its Zenodo record is its only source.

## Uploader keys

Four datasets name the Freesound user who uploaded a recording. Crosstalk never stores a name. It stores a key: the
first 12 hex characters of `sha256("crosstalk-v1:" + lowercased name)`. Names do not reach a CSV file, the store, a
log or the demo page.

The keys are not secret. Anyone who holds the public source files can recompute them, and a key links to public
Freesound IDs, so a person can be found from the store. The keys keep names out of this submission. They do not hide
anyone.

## The model table

`models/models.csv` quotes one sentence at a time from published papers, each with the address it came from. A
quote says what a paper states about its training data, its results or its handling of overlap. Every count beside
a quote is exposure, not effect.

## Attribution

- ESC-50: K. J. Piczak, "ESC: Dataset for Environmental Sound Classification", ACM Multimedia 2015.
- UrbanSound8K: J. Salamon, C. Jacoby and J. P. Bello, "A Dataset and Taxonomy for Urban Sound Research", ACM
  Multimedia 2014.
- FSD50K: E. Fonseca, X. Favory, J. Pons, F. Font and X. Serra, "FSD50K: An Open Dataset of Human-Labeled Sound
  Events", IEEE/ACM Transactions on Audio, Speech, and Language Processing, 2022.
- Clotho: K. Drossos, S. Lipping and T. Virtanen, "Clotho: An Audio Captioning Dataset", ICASSP 2020.
- WavCaps: X. Mei and others, "WavCaps: A ChatGPT-Assisted Weakly-Labelled Audio Captioning Dataset for
  Audio-Language Multimodal Research", 2023.
- AudioCaps: C. D. Kim, B. Kim, H. Lee and G. Kim, "AudioCaps: Generating Captions for Audios in The Wild", NAACL
  2019.
- AudioSet: J. F. Gemmeke and others, "Audio Set: An ontology and human-labeled dataset for audio events", ICASSP
  2017.
- VGGSound: H. Chen, W. Xie, A. Vedaldi and A. Zisserman, "VGGSound: A Large-scale Audio-Visual Dataset", ICASSP
  2020.
