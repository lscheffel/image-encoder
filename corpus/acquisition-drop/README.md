# Corpus acquisition drop — 2026-12-22

This directory is a **handoff package**, not an official corpus integration.

## Purpose

Close the remaining SDR conformance gaps identified after BILAT-039 without another broad, low-yield Wikimedia search. The package identifies a CC0 JPEG fixture dataset with verified structural metadata for 4:2:2, 4:2:0, ICC, EXIF orientation, GPS, XMP, CMYK, progressive JPEG, restart markers, and malformed inputs.

## Primary source

- Dataset: https://huggingface.co/datasets/Toolster/jpeg-variants-test-images
- Dataset card declares: CC0-1.0.
- Dataset card reports 78 fixtures and exposes structural metadata including sampling factors, chroma subsampling, APP markers, ICC/EXIF/XMP presence, SHA-256, byte size, and expected behavior.
- The source includes synthetic chart/landscape images. These are **conformance fixtures only**, never camera originals and never M1-A photographic calibration samples.
- Before importing, Gemini must pin the repository revision, inspect its LICENSE/CC0 evidence, download the source files and metadata, and verify every selected SHA-256 against the source metadata.

## Priority fixtures

The machine-readable manifest lists exact file paths, expected sizes, SHA-256 values, and technical purpose. Highest priority:
- 4:2:2: `files/subsampling/chart_422.jpg` and `files/subsampling/landscape_422.jpg`
- 4:2:0 control: `files/subsampling/chart_420.jpg` and `files/subsampling/landscape_420.jpg`
- No embedded ICC / EXIF / XMP (JFIF-only baseline): the 4:2:2 and 4:2:0 fixtures above.
- ICC: `files/color/chart_srgb_icc.jpg`
- EXIF orientation: `files/orientation/chart_orientation_6.jpg` (download the full orientation 1–8 family if useful)
- EXIF + GPS: `files/metadata/chart_exif_gps.jpg` — GPS is synthetic (Greenwich), not a real capture location.
- XMP: `files/metadata/chart_xmp.jpg`
- CMYK: `files/color/chart_cmyk_adobe.jpg`
- Progressive and restart-marker variants: listed in the manifest.

## Real-camera coverage

This source does not close the real-camera 4:2:2 gap. If needed, create a **derived conformance fixture** by re-encoding one already accepted SDR camera original to JPEG 4:2:2, and optionally 4:2:0, with:
1. source file ID and SHA-256;
2. exact command and encoder/library version;
3. output SHA-256 and verified SOF sampling factors;
4. metadata-preservation/removal policy;
5. explicit classification as DERIVED_CONFORMANCE, not CAMERA_ORIGINAL and not a new calibration sample.

Do not fabricate camera metadata. Do not label a JPEG with absent ICC as having a verified matrix/range tag omission; record actual JPEG markers and decoder-reported color fields separately.

## Other leads (not accepted as JPEG fixtures yet)

- Hitokage sample collection: https://hitokageproduction.com/article/88
- The page states CC0 and that the source photograph was captured on a Panasonic Lumix S5 II, but its "JPG" section is described as **JPEG 2000**. Treat its YUV422/YUV420 downloads as candidate format-conformance material only after codec/container verification; do not count them as ordinary JPEG camera originals.
- CIPA Exif standard's 4:2:2 example is a useful structural reference, not a redistributable binary fixture absent explicit rights: https://www.cipa.jp/std/documents/e/DC-008-2012_E.pdf

## Storage and governance

- This Git directory contains only acquisition metadata and instructions. Keep corpus binaries in the established external corpus staging area; do not add binary corpus payloads to Git.
- Gemini owns download, source-revision pinning, file verification, staging placement, attribution records, and the next consolidated inventory.
- Do not alter official manifests, ADRs, main documentation, code, calibration state, or tests as part of this drop.
- No commits, pushes, merges, or PRs beyond this isolated acquisition-drop branch are authorized by this package.
