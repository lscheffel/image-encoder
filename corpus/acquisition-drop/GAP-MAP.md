# Gap map after BILAT-039

| Gap | Current evidence | Proposed closure | Classification |
|---|---|---|---|
| JPEG 4:2:2 | 0 conventional camera originals | Toolster chart + landscape 4:2:2 fixtures; optionally derive from an accepted camera original | Synthetic/derived conformance, not calibration |
| JPEG 4:2:0 | 1 conventional camera original | Toolster chart + landscape 4:2:0 fixtures; optionally derive additional variant | Synthetic/derived conformance, not calibration |
| Matrix/range metadata absent | 0 real-camera files reported with explicitly absent tags | Inspect JFIF-only fixtures and actual parser output; document what JPEG stores vs what decoder infers | Conformance; do not overstate as a missing EXIF tag |
| ICC profile | Real sRGB, Display P3 SDR, Adobe RGB already covered | Toolster embedded sRGB ICC fixture | Synthetic conformance |
| EXIF orientation | Existing camera originals; exact edge cases not enumerated in latest return | Toolster orientation 1–8 families | Synthetic conformance |
| EXIF GPS | Existing real GPS coverage in corpus; more controlled stripping tests useful | Toolster synthetic GPS fixture (Greenwich) | Synthetic conformance; never real location |
| XMP | Existing conflict fixture and Ultra HDR XMP | Toolster XMP fixture | Synthetic conformance |
| CMYK / grayscale | Existing corpus coverage may be incomplete | Toolster CMYK and grayscale fixtures | Synthetic conformance |
| Progressive / restart markers | Not reported in current SDR camera matrix | Toolster progressive and restart-marker fixtures | Synthetic conformance |
| HEIC 10-bit PQ/HLG camera original | 0 | Separate targeted acquisition remains necessary | M1-B blocker; no substitute |

## Critical distinction

The 15 accepted SDR camera JPEGs meet the minimum count, but do not constitute a balanced sampling design. Toolster fixtures can close codec/metadata conformance gaps; they cannot be counted toward camera-original calibration. Any re-encoded variants derived from camera originals must also remain separate from the original-camera calibration set.
