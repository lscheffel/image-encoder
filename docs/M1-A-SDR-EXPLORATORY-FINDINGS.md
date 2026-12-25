# M1-A SDR Exploratory Findings (`BILAT-20261223-060` / `061`)

> [!IMPORTANT]
> **Exploratory evidence only — NOT a production approval or official calibration.**
> All governance invariants remain unchanged:
> `parameters_calibrated=false`, `min_savings_pct=null`, `assurance_scope="structural_only"`,
> `hdr_strict.operational=false`, `TD-001=OPEN`, `TD-002=OPEN`, `TD-006=DEFERRED`, `DEC-011=OPEN`.

## 1. Execution & Environment

- **Source handoffs:** `BILAT-20261223-059` → `BILAT-20261223-060` → `BILAT-20261223-061`
- **Repository state:** branch `feat/m1-corpus-acquisition`, `HEAD` `67fad7dbaa72802a7a1b17624eb1d76834cb88c6`
- **Corpus version:** `v1.1` (340 physical media/ICC files; 7 helper files excluded; 4 official manifests unmodified)
- **Runtime environment:** CPython `3.12` (`.venv/bin/python`), `ffmpeg` `7.1.6-0+deb13u1` (`libaom-av1`, `libsvtav1`; filters `ssim`, `psnr`, `xpsnr`), `ffprobe` `7.1.6-0+deb13u1`, `exiftool` `13.25`

### Official v1.1 Manifest SHA-256 (verified before & after execution)

| Manifest | SHA-256 |
| :--- | :--- |
| `corpus-index.json` | `5347285a8b1eeeabb9a3e672b9b9f562d0f9191d70f3ca568551ff7622ae5a2d` |
| `expected-results.json` | `92ab7f0bc9cf1d0118f006befea8f8efa5f10e34232ad3bf8a5d104a6cea4247` |
| `files.csv` | `70240abfe08e8fe6052bf06451ae77e4b196387f1072ad98f7f658b94b97fd66` |
| `licenses.csv` | `9b8c0cefa44e1030c903e469ae95b69644394367f0a8839344619ba8759cfa94` |

*(Note: `BILAT-20261223-060` contained a transcription typo in the trailing half of `licenses.csv`'s SHA-256; the file on disk matches the canonical v1.1 hash above.)*

## 2. Separated Results: Synthetic Baseline vs. Corpus v1.1

### 2.1 Synthetic Baseline (`scripts/calibrate_sdr.py`)

- **FACT:** `scripts/calibrate_sdr.py` does **not** ingest corpus `v1.1`; it generates 4 synthetic `ffmpeg -f lavfi` PNGs (`photo_gradient_noise`, `photo_smpte_bars`, `ui_sharp_lines`, `photo_texture_zoneplate`), corpus ID `exploratory-sdr-8280d67014aea511`.
- **Execution:** 4 unique synthetic samples × 2 `pix_fmt` × 2 `cpu-used` × 3 `CRF` (`20, 25, 32`) × 1 repeat = **48 executions**.
- **Outcome:** `48` scored, `0` rejected, `0` encode failures, `0` PSNR/XPSNR caps (`9m30s`).
- **Observed range (example `photo_gradient_noise`, `yuv420p`):** savings `81.49%–87.55%`, `ssim_all` `0.95352–0.95693`, `psnr_avg_db` `33.41–33.62`, `xpsnr_min_db` `34.61–34.79`.

### 2.2 Corpus v1.1 Fast Stratified Run (`run_corpus_v11_exploratory.py`)

- **FACT:** Initial full run (`task-507`, 31 samples × 2 CRFs = 62 executions) was cancelled after the first ~40 MP `libaom-av1` encode took `83.77s` at `cpu-used=8` (~50 min projected runtime).
- **Completed stratified run:** **14 unique samples** → **22 executions** (`19` scored, `3` `PERCEPTUAL_REJECTED`, `0` `ENCODE_FAILED`, duration `7m10s`, `libaom-av1`, `yuv420p`, `cpu-used=8`, `threads=4`).

| Origin Class | Unique Files | Executions | Scored | Rejected | Failed | Notes |
| :--- | ---: | ---: | ---: | ---: | ---: | :--- |
| `CAMERA_ORIGINAL` | 4 (of 18 in v1.1) | 4 (`crf=28`) | 1 | 3 | 0 | **3/3 ICC-bearing samples rejected** (`icc_present_only_original`). Only `NO_ICC` Nikon Z 6_2 (`CORPUS-V11-0033`) scored: `sav=88.35%`, `ssim=0.992605`, `enc=46.98s`. |
| `SYNTHETIC_OR_PHOTO_NO_EXIF` (`gb82-cc0`) | 3 | 6 (`crf=25,32`) | 6 | 0 | 0 | `NO_ICC`, `rgb24`: median `sav=96.58%` (`crf=25`) / `97.74%` (`crf=32`), `ssim=0.958529–0.985576`. |
| `SYNTHETIC_CONFORMANCE` (`Toolster`) | 5 | 10 (`crf=25,32`) | 10 | 0 | 0 | `NO_ICC`, `4:2:0`/`4:2:2`/`4:4:4`: median `sav=92.08%` (`crf=25`) / `93.72%` (`crf=32`), `ssim=0.961152–0.992582`. |
| `PHOTO_NO_EXIF` (`clic2025`, `LOCAL_ONLY`) | 2 | 2 (`crf=28`) | 2 | 0 | 0 | `NO_ICC`, `rgb24`: `sav=92.86%–97.96%`, `ssim=0.95574–0.965985`. |
| **Total** | **14** | **22** | **19** | **3** | **0** | Pre-validation raw savings of rejected rows MUST NOT be cited as validated savings. |

### 2.3 Statistical Denominator Qualification

- **FACT:** Only **3** ICC-bearing `CAMERA_ORIGINAL` files were executed in the fast run (1 `yuvj444p`, 1 `yuvj420p` Galaxy S23, 1 `yuvj422p` Olympus E-M10MarkII), representing **3 of the 16** ICC-bearing camera JPEGs in corpus `v1.1` (`16/18` carry embedded ICC).
- **FACT:** The `median_savings_pct=96.80%` reported in `BILAT-060` for `CAMERA_ORIGINAL` combined `1` scored (`88.35%`) and `3` rejected (`96.22%`, `97.38%`, `97.53%`) raw file-size ratios before perceptual validation; it is **not** a validated savings figure.
- **License-bucket denominators (executions, not unique files):**
  - `DISTRIBUTABLE`: `19` executions (`17` scored, `2` rejected)
  - `CONDITIONAL_ATTRIBUTION`: `1` execution (`0` scored, `1` rejected)
  - `LOCAL_ONLY`: `2` executions (`2` scored, `0` rejected)

## 3. Material Blocker: ICC Profile Loss in AVIF Output

- **FACT (Root Cause):** `exiftool` `13.25` **does not write `ICC_Profile` into AVIF/ISOBMFF containers** and **exits with `rc=0` silently**.
  - Verified directly on a `64×64` crop of `sdr_01_20241207_123129_Little_Free_Library_96_Atlas_Ave.jpg` (`632 B` ICC) encoded to AVIF:
    - `-tagsFromFile src -EXIF:All -GPS:All -XMP:All -ICC_Profile:All ... cand.avif` → `rc=0`, `"1 image files updated"`, `icc_out_bytes=0`.
    - `-ICC_Profile<=src.icc cand.avif` → `rc=0`, `"0 image files updated / 1 image files unchanged"`, `icc_out_bytes=0`.
    - `-tagsFromFile src -ICC_Profile cand.avif` → `rc=0`, `"0 image files updated / 1 image files unchanged"`, `icc_out_bytes=0`.
- **FACT (Code paths):**
  - `src/image_encoder/adapters/exiftool_applier.py` (`ExifToolMetadataApplier.apply_metadata`, L40–80) passes `-ICC_Profile:All` and treats `rc=0` as success without verifying that ICC was written. Its `detect()` method (L38) omits `preserves_icc` from `capabilities`.
  - `src/image_encoder/adapters/ffmpeg_encoder.py` (`build_color_args`, L62–108) only emits `-colorspace`, `-color_primaries`, `-color_trc`, `-color_range`, and `-vf scale=...`; it does not embed ICC profiles.
  - `src/image_encoder/core/encoder/contracts.py` (`MetadataPolicy`, L250–255) defaults `preserve_icc: bool = True`.
  - `src/image_encoder/adapters/ffmpeg_perceptual.py` (`_validate_icc_profiles`, L527–589) behaved **correctly (fail-closed)**, rejecting mismatched ICC presence with `icc_present_only_original`.
  - Existing regression test `tests/test_phase5b_perceptual.py:578` writes `-ICC_Profile<=icc` only to non-AVIF targets, leaving the AVIF gap uncovered.
- **INFERENCE:** Until ICC is embedded into AVIF by an ICC-capable writer/muxer (or handled explicitly under a revised policy), `16/18` (`88.9%`) of real camera SDR JPEGs in corpus `v1.1` will be rejected fail-closed by `FfmpegPerceptualMetricProvider`.
- **UNKNOWN:** Exact impact on HDR paths is not assessed here (no real-camera HEIC 10-bit PQ/HLG corpus exists).

### Proposed Fix (`PROPOSAL` — NOT authorized / NOT implemented)

1. Introduce an explicit ICC preservation mechanism capable of embedding `colr`/`prof` ICC boxes into AVIF (e.g., native stdlib ISOBMFF `colr` (`prof`) box writer inside `src/image_encoder/adapters/` — zero mandatory deps — or an established external tool like `avifenc`/`libavif` if justified), **and/or** fail-closed verification inside `ExifToolMetadataApplier.apply_metadata` checking `icc_sha256` after writing when `policy.preserve_icc=True`.
2. Add real `.avif` ICC-preservation regression tests covering: (a) source JPEG with sRGB ICC → AVIF retains identical `icc_sha256`; (b) source JPEG with Display P3 / Adobe RGB ICC → AVIF retains identical `icc_sha256`; (c) `FfmpegPerceptualMetricProvider.compare()` succeeds (does not emit `icc_present_only_original`) on the encoded AVIF.

## 4. Performance Observations & Limitations

- **FACT:** Full-resolution ~40 MP `libaom-av1` still encodes took `73.98s–83.77s` per image at `cpu-used=8` (`threads=4`). Lower-resolution phone/camera photos took `12.86s–46.98s`.
- **FACT:** Single repeat was executed in both runs; timing variance across repeats was not measured.
- **INFERENCE:** `libsvtav1` or tuned tiling/encoder settings should be evaluated before designing interactive GUI UX expectations.

## 5. Artifacts & Hashes (External to Git)

| Artifact | SHA-256 |
| :--- | :--- |
| `$HOME/corpora/image-encoder-corpus/reports/m1-a-exploratory/synthetic-sweep/sdr-calibration-report.json` | `5dc19797eea806621df4cc99de1e68b5159367d29835885edf76072e72d33263` |
| `$HOME/corpora/image-encoder-corpus/reports/m1-a-exploratory/synthetic-sweep/sdr-calibration-report.md` | `92be0953b80a473572787ad0c486acfeb3d70ffb376fb7148784416e56abc71c` |
| `$HOME/corpora/image-encoder-corpus/reports/m1-a-exploratory/corpus-v11-exploratory/corpus-v11-exploratory-report.json` | `c35b89d52bf95a260802564ea5d8a9e1d6e2b982338515bd1a524fe6aca665f0` |
| `$HOME/corpora/image-encoder-corpus/reports/m1-a-exploratory/run_corpus_v11_exploratory.py` | `b9a6ccbf430748cb8c307d3a871dfc9213676f646f3dc9c25b958b8fc4060c8c` |

## 6. Post-Investigation Fix Verification (`BILAT-20261223-065` / `fix/avif-icc-preservation`)

- **Implementation branch:** `fix/avif-icc-preservation` (isolated worktree based on `origin/main` `ad8a605`).
- **Scope:** Added optional `AvifencEncoderAdapter` (`libavif`/`avifenc 1.2.1`, BSD-2-Clause) with fail-closed post-write ICC SHA-256 verification, updated `ExifToolMetadataApplier` to fail closed on silent AVIF ICC drop, surfaced `avifenc` in `doctor`, and added `tests/test_avif_icc_preservation.py`.
- **Verified results:** `ruff` PASS, `mypy --strict` PASS (3 source files), `pytest` `37/37` PASS across `test_avif_icc_preservation.py`, `test_phase5a_encode.py`, `test_phase5b_perceptual.py`, `test_td004_color_tags.py`, and `test_phase4a_cli.py` (including sRGB, Display P3 SDR, and Adobe RGB exact ICC SHA-256 roundtrips and `FfmpegPerceptualMetricProvider.compare()` succeeding with `icc_comparison.status == "equal"`).
- **Governance:** `parameters_calibrated=false`, `min_savings_pct=null`, `assurance_scope="structural_only"`, `hdr_strict.operational=false`, `pyproject.toml dependencies=[]`, `M1-A` recalibration NOT yet executed.
