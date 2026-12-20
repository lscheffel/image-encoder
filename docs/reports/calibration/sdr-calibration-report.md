# SDR Calibration Report (Phase 5B — Provisional, No Thresholds Activated)

- **Generated at:** `2026-12-20T16:59:59.984013+00:00`
- **FFmpeg:** `7.1.6-0+deb13u1` (`sha256:51ed6e2755d9e0a9...`)
- **Filters:** `{'ssim': True, 'psnr': True, 'xpsnr': True}`
- **Measurement domain:** `yuv444p`

| Sample | pix_fmt | CRF | cpu-used | Orig B | Cand B | Savings % | s | SSIM | PSNR dB | XPSNR avg dB |
| :--- | :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| photo_gradient_noise | yuv420p | 20 | 6 | 26569 | 5211 | 80.39% | 0.681 | 0.9718 | 34.89356 | 44.78257 |
| photo_gradient_noise | yuv420p | 25 | 6 | 26569 | 4358 | 83.60% | 0.646 | 0.97109 | 34.80394 | 43.6009 |
| photo_gradient_noise | yuv420p | 32 | 6 | 26569 | 3411 | 87.16% | 0.568 | 0.96964 | 34.63949 | 42.25197 |
| photo_gradient_noise | yuv444p | 20 | 6 | 26569 | 6536 | 75.40% | 0.687 | 0.99916 | 53.44346 | 57.8546 |
| photo_gradient_noise | yuv444p | 25 | 6 | 26569 | 5836 | 78.03% | 0.818 | 0.99888 | 51.72341 | 56.18943 |
| photo_gradient_noise | yuv444p | 32 | 6 | 26569 | 4736 | 82.17% | 1.25 | 0.9979 | 48.67577 | 53.237 |
| photo_smpte_bars | yuv420p | 20 | 6 | 6193 | 728 | 88.24% | 0.925 | 0.97965 | 39.96372 | 50.8013 |
| photo_smpte_bars | yuv420p | 25 | 6 | 6193 | 662 | 89.31% | 1.201 | 0.97982 | 40.01839 | 49.91303 |
| photo_smpte_bars | yuv420p | 32 | 6 | 6193 | 626 | 89.89% | 0.818 | 0.97983 | 40.03846 | 48.85403 |
| photo_smpte_bars | yuv444p | 20 | 6 | 6193 | 637 | 89.71% | 1.476 | 1.0 | 99.99 | 99.99 |
| photo_smpte_bars | yuv444p | 25 | 6 | 6193 | 638 | 89.70% | 2.274 | 1.0 | 79.99472 | 91.2845 |
| photo_smpte_bars | yuv444p | 32 | 6 | 6193 | 635 | 89.75% | 0.984 | 1.0 | 99.99 | 99.99 |
| ui_sharp_lines | yuv420p | 20 | 6 | 6326 | 850 | 86.56% | 1.12 | 0.98963 | 42.96776 | 48.0931 |
| ui_sharp_lines | yuv420p | 25 | 6 | 6326 | 796 | 87.42% | 0.745 | 0.98975 | 42.92357 | 47.78083 |
| ui_sharp_lines | yuv420p | 32 | 6 | 6326 | 664 | 89.50% | 0.822 | 0.98945 | 43.19813 | 47.2561 |
| ui_sharp_lines | yuv444p | 20 | 6 | 6326 | 1130 | 82.14% | 1.111 | 0.99841 | 57.37342 | 55.9341 |
| ui_sharp_lines | yuv444p | 25 | 6 | 6326 | 961 | 84.81% | 0.825 | 0.99808 | 56.13182 | 54.6243 |
| ui_sharp_lines | yuv444p | 32 | 6 | 6326 | 830 | 86.88% | 0.588 | 0.99775 | 55.1062 | 53.34197 |
| photo_texture_zoneplate | yuv420p | 20 | 6 | 1685 | 322 | 80.89% | 0.367 | 1.0 | 99.99 | 99.99 |
| photo_texture_zoneplate | yuv420p | 25 | 6 | 1685 | 322 | 80.89% | 0.409 | 1.0 | 99.99 | 99.99 |
| photo_texture_zoneplate | yuv420p | 32 | 6 | 1685 | 325 | 80.71% | 0.395 | 1.0 | 99.99 | 99.99 |
| photo_texture_zoneplate | yuv444p | 20 | 6 | 1685 | 321 | 80.95% | 0.369 | 1.0 | 99.99 | 99.99 |
| photo_texture_zoneplate | yuv444p | 25 | 6 | 1685 | 321 | 80.95% | 0.344 | 1.0 | 99.99 | 99.99 |
| photo_texture_zoneplate | yuv444p | 32 | 6 | 1685 | 324 | 80.77% | 0.366 | 1.0 | 99.99 | 99.99 |

## Pareto Front (per sample)

### `photo_gradient_noise` (photo_gradient)
- `yuv420p` CRF `32` cpu-used `6` → savings `87.16%`, SSIM `0.96964`, PSNR `34.63949 dB`, XPSNR `42.25197 dB`
- `yuv420p` CRF `25` cpu-used `6` → savings `83.6%`, SSIM `0.97109`, PSNR `34.80394 dB`, XPSNR `43.6009 dB`
- `yuv444p` CRF `32` cpu-used `6` → savings `82.17%`, SSIM `0.9979`, PSNR `48.67577 dB`, XPSNR `53.237 dB`
- `yuv444p` CRF `25` cpu-used `6` → savings `78.03%`, SSIM `0.99888`, PSNR `51.72341 dB`, XPSNR `56.18943 dB`
- `yuv444p` CRF `20` cpu-used `6` → savings `75.4%`, SSIM `0.99916`, PSNR `53.44346 dB`, XPSNR `57.8546 dB`
### `photo_smpte_bars` (photo_color)
- `yuv420p` CRF `32` cpu-used `6` → savings `89.89%`, SSIM `0.97983`, PSNR `40.03846 dB`, XPSNR `48.85403 dB`
- `yuv444p` CRF `32` cpu-used `6` → savings `89.75%`, SSIM `1.0`, PSNR `99.99 dB`, XPSNR `99.99 dB`
### `ui_sharp_lines` (screenshot_ui)
- `yuv420p` CRF `32` cpu-used `6` → savings `89.5%`, SSIM `0.98945`, PSNR `43.19813 dB`, XPSNR `47.2561 dB`
- `yuv420p` CRF `25` cpu-used `6` → savings `87.42%`, SSIM `0.98975`, PSNR `42.92357 dB`, XPSNR `47.78083 dB`
- `yuv444p` CRF `32` cpu-used `6` → savings `86.88%`, SSIM `0.99775`, PSNR `55.1062 dB`, XPSNR `53.34197 dB`
- `yuv444p` CRF `25` cpu-used `6` → savings `84.81%`, SSIM `0.99808`, PSNR `56.13182 dB`, XPSNR `54.6243 dB`
- `yuv444p` CRF `20` cpu-used `6` → savings `82.14%`, SSIM `0.99841`, PSNR `57.37342 dB`, XPSNR `55.9341 dB`
### `photo_texture_zoneplate` (photo_texture)
- `yuv444p` CRF `20` cpu-used `6` → savings `80.95%`, SSIM `1.0`, PSNR `99.99 dB`, XPSNR `99.99 dB`
- `yuv444p` CRF `25` cpu-used `6` → savings `80.95%`, SSIM `1.0`, PSNR `99.99 dB`, XPSNR `99.99 dB`

## Human A/B Review Checklist (Pending Adjudication)
- [ ] Small text legibility & chroma bleed (`4:2:0` vs `4:4:4` on `ui_sharp_lines`)
- [ ] Gradient banding (`photo_gradient_noise`)
- [ ] Fine texture retention (`photo_texture_zoneplate`)
- [ ] Color bar accuracy (`photo_smpte_bars`)

> **Note:** Official profiles (`sdr_default`, `screenshot_ui`) remain `parameters_calibrated=False`.
