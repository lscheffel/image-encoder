# SDR Calibration Report (Phase 5B Rev. 3 — Exploratory Only, No Thresholds Activated)

- **Generated at:** `2026-12-20T19:41:07.058583+00:00`
- **Corpus ID:** `exploratory-sdr-8280d67014aea511` (`exploratory_synthetic`)
- **Git HEAD at run:** `646114296ab2581f037c8e079109f7f6d46951f8` (`dirty=True`)
- **Script SHA-256:** `faa15e802a038138da4804de9b73cc301ad0f8f715584763e7521ef89dbdd96e`
- **Measurement domain:** `yuv444p:out_range=pc:out_color_matrix=bt709`
- **Timing scope:** `encoding_time` only (excludes metadata application and perceptual eval)
- **FFmpeg:** `7.1.6-0+deb13u1` (`sha256:51ed6e2755d9e0a99607670e0783784be02bde417c933e7fc41ec5693b450983`)
- **FFprobe:** `7.1.6-0+deb13u1` (`sha256:026397cbb06826b42acfaf121526b77b4b08645ef4dd394a43ac0d0b8233f5b1`)
- **ExifTool:** `13.25` (`sha256:aad164d81c96fe255fcc617532613b3288ba6ea2d607c58142ffbdfe408a02c4`)
- **Filters:** `{'ssim': True, 'psnr': True, 'xpsnr': True}` · **Repeats:** `2`

| Sample | pix_fmt | CRF | cpu | Final B | Sav % | Med enc s | SSIM | PSNR dB | XPSNR min | Caps |
| :--- | :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | :--- |
| photo_gradient_noise | yuv420p | 20 | 4 | 4796 | 81.95% | 1.4413 | 0.95657 | 33.60403 | 34.7525 | - |
| photo_gradient_noise | yuv420p | 25 | 4 | 4139 | 84.42% | 1.5663 | 0.95693 | 33.58934 | 34.7611 | - |
| photo_gradient_noise | yuv420p | 32 | 4 | 3307 | 87.55% | 2.5177 | 0.95352 | 33.5314 | 34.7309 | - |
| photo_gradient_noise | yuv420p | 20 | 6 | 4917 | 81.49% | 0.9307 | 0.95636 | 33.61515 | 34.7869 | - |
| photo_gradient_noise | yuv420p | 25 | 6 | 4221 | 84.11% | 0.815 | 0.95613 | 33.55254 | 34.7346 | - |
| photo_gradient_noise | yuv420p | 32 | 6 | 3388 | 87.25% | 0.7851 | 0.95453 | 33.40633 | 34.6127 | - |
| photo_gradient_noise | yuv444p | 20 | 4 | 6811 | 74.36% | 1.5635 | 0.98847 | 48.90062 | 49.6109 | - |
| photo_gradient_noise | yuv444p | 25 | 4 | 6037 | 77.28% | 1.3652 | 0.98781 | 47.87864 | 49.0612 | - |
| photo_gradient_noise | yuv444p | 32 | 4 | 4827 | 81.83% | 1.4295 | 0.98725 | 45.97388 | 47.9265 | - |
| photo_gradient_noise | yuv444p | 20 | 6 | 6890 | 74.07% | 0.694 | 0.98813 | 48.70592 | 49.5228 | - |
| photo_gradient_noise | yuv444p | 25 | 6 | 6070 | 77.15% | 0.7092 | 0.98758 | 47.73177 | 49.1647 | - |
| photo_gradient_noise | yuv444p | 32 | 6 | 5008 | 81.15% | 0.9831 | 0.98707 | 45.93145 | 48.0485 | - |
| photo_smpte_bars | yuv420p | 20 | 4 | 668 | 89.21% | 0.9596 | 0.97696 | 38.66817 | 37.5831 | - |
| photo_smpte_bars | yuv420p | 25 | 4 | 621 | 89.97% | 1.1733 | 0.97714 | 38.71549 | 37.6216 | - |
| photo_smpte_bars | yuv420p | 32 | 4 | 566 | 90.86% | 0.796 | 0.97705 | 38.78345 | 37.6378 | - |
| photo_smpte_bars | yuv420p | 20 | 6 | 720 | 88.37% | 0.5651 | 0.97703 | 38.67968 | 37.5839 | - |
| photo_smpte_bars | yuv420p | 25 | 6 | 667 | 89.23% | 0.5725 | 0.9772 | 38.72484 | 37.6368 | - |
| photo_smpte_bars | yuv420p | 32 | 6 | 654 | 89.44% | 0.5476 | 0.97685 | 38.74401 | 37.67 | - |
| photo_smpte_bars | yuv444p | 20 | 4 | 552 | 91.09% | 0.7989 | 0.99992 | 53.97593 | 54.0913 | - |
| photo_smpte_bars | yuv444p | 25 | 4 | 551 | 91.10% | 0.6181 | 0.99989 | 53.96688 | 54.0913 | - |
| photo_smpte_bars | yuv444p | 32 | 4 | 550 | 91.12% | 0.9325 | 0.99811 | 53.86702 | 52.6707 | - |
| photo_smpte_bars | yuv444p | 20 | 6 | 641 | 89.65% | 0.8123 | 0.99993 | 53.98317 | 54.0913 | - |
| photo_smpte_bars | yuv444p | 25 | 6 | 641 | 89.65% | 1.1382 | 0.99947 | 53.97231 | 54.0913 | - |
| photo_smpte_bars | yuv444p | 32 | 6 | 662 | 89.31% | 0.6904 | 0.99925 | 53.09493 | 52.8207 | - |
| ui_sharp_lines | yuv420p | 20 | 4 | 781 | 87.65% | 1.2425 | 0.98523 | 41.16656 | 40.4576 | - |
| ui_sharp_lines | yuv420p | 25 | 4 | 680 | 89.25% | 0.5781 | 0.98487 | 41.20291 | 40.6138 | - |
| ui_sharp_lines | yuv420p | 32 | 4 | 629 | 90.06% | 0.7103 | 0.98377 | 41.36249 | 40.5817 | - |
| ui_sharp_lines | yuv420p | 20 | 6 | 819 | 87.05% | 0.4748 | 0.98538 | 41.22213 | 40.5305 | - |
| ui_sharp_lines | yuv420p | 25 | 6 | 754 | 88.08% | 0.5659 | 0.98487 | 41.17101 | 40.6289 | - |
| ui_sharp_lines | yuv420p | 32 | 6 | 688 | 89.12% | 0.4258 | 0.98385 | 41.39653 | 40.276 | - |
| ui_sharp_lines | yuv444p | 20 | 4 | 807 | 87.24% | 0.9723 | 0.99547 | 52.83932 | 45.6128 | - |
| ui_sharp_lines | yuv444p | 25 | 4 | 728 | 88.49% | 0.7781 | 0.99542 | 52.46769 | 44.5304 | - |
| ui_sharp_lines | yuv444p | 32 | 4 | 687 | 89.14% | 0.8451 | 0.99489 | 51.89481 | 44.6922 | - |
| ui_sharp_lines | yuv444p | 20 | 6 | 1146 | 81.88% | 0.5558 | 0.99604 | 52.93292 | 45.7478 | - |
| ui_sharp_lines | yuv444p | 25 | 6 | 971 | 84.65% | 0.5391 | 0.99558 | 52.54899 | 44.4439 | - |
| ui_sharp_lines | yuv444p | 32 | 6 | 842 | 86.69% | 0.6435 | 0.99422 | 51.92659 | 44.5784 | - |
| photo_texture_zoneplate | yuv420p | 20 | 4 | 49389 | 91.64% | 1.4089 | 0.69564 | 18.72778 | 24.7612 | - |
| photo_texture_zoneplate | yuv420p | 25 | 4 | 42166 | 92.86% | 1.8782 | 0.69387 | 18.70737 | 24.7442 | - |
| photo_texture_zoneplate | yuv420p | 32 | 4 | 31044 | 94.74% | 4.4832 | 0.68675 | 18.6417 | 24.6918 | - |
| photo_texture_zoneplate | yuv420p | 20 | 6 | 49505 | 91.62% | 2.5737 | 0.69541 | 18.7269 | 24.7609 | - |
| photo_texture_zoneplate | yuv420p | 25 | 6 | 42191 | 92.86% | 0.5959 | 0.69384 | 18.70752 | 24.7435 | - |
| photo_texture_zoneplate | yuv420p | 32 | 6 | 30913 | 94.76% | 0.6146 | 0.68685 | 18.63938 | 24.691 | - |
| photo_texture_zoneplate | yuv444p | 20 | 4 | 84745 | 85.65% | 7.1036 | 0.99772 | 39.84347 | 47.2643 | - |
| photo_texture_zoneplate | yuv444p | 25 | 4 | 72518 | 87.72% | 3.9284 | 0.99655 | 37.92762 | 45.4009 | - |
| photo_texture_zoneplate | yuv444p | 32 | 4 | 54084 | 90.84% | 2.099 | 0.99334 | 34.93828 | 42.4363 | - |
| photo_texture_zoneplate | yuv444p | 20 | 6 | 90107 | 84.74% | 0.8482 | 0.99765 | 39.63805 | 47.0465 | - |
| photo_texture_zoneplate | yuv444p | 25 | 6 | 77384 | 86.90% | 0.8066 | 0.99644 | 37.75308 | 45.2446 | - |
| photo_texture_zoneplate | yuv444p | 32 | 6 | 57702 | 90.23% | 0.8545 | 0.99296 | 34.64411 | 42.0849 | - |

## 3D Pareto Fronts (quality ↑, savings ↑, encoding_time ↓)

### `photo_gradient_noise` (photo_gradient)
- **By `ssim_all` (12 non-dominated):**
  - `yuv420p` CRF `32` cpu `4` → `ssim_all=0.95352`, sav `87.55%`, encoding_time `2.5177s`
  - `yuv420p` CRF `32` cpu `6` → `ssim_all=0.95453`, sav `87.25%`, encoding_time `0.7851s`
  - `yuv420p` CRF `25` cpu `4` → `ssim_all=0.95693`, sav `84.42%`, encoding_time `1.5663s`
  - `yuv420p` CRF `25` cpu `6` → `ssim_all=0.95613`, sav `84.11%`, encoding_time `0.815s`
  - `yuv420p` CRF `20` cpu `4` → `ssim_all=0.95657`, sav `81.95%`, encoding_time `1.4413s`
  - `yuv444p` CRF `32` cpu `4` → `ssim_all=0.98725`, sav `81.83%`, encoding_time `1.4295s`
  - `yuv420p` CRF `20` cpu `6` → `ssim_all=0.95636`, sav `81.49%`, encoding_time `0.9307s`
  - `yuv444p` CRF `32` cpu `6` → `ssim_all=0.98707`, sav `81.15%`, encoding_time `0.9831s`
  - `yuv444p` CRF `25` cpu `4` → `ssim_all=0.98781`, sav `77.28%`, encoding_time `1.3652s`
  - `yuv444p` CRF `25` cpu `6` → `ssim_all=0.98758`, sav `77.15%`, encoding_time `0.7092s`
  - `yuv444p` CRF `20` cpu `4` → `ssim_all=0.98847`, sav `74.36%`, encoding_time `1.5635s`
  - `yuv444p` CRF `20` cpu `6` → `ssim_all=0.98813`, sav `74.07%`, encoding_time `0.694s`
- **By `xpsnr_min_db` (12 non-dominated):**
  - `yuv420p` CRF `32` cpu `4` → `xpsnr_min_db=34.7309`, sav `87.55%`, encoding_time `2.5177s`
  - `yuv420p` CRF `32` cpu `6` → `xpsnr_min_db=34.6127`, sav `87.25%`, encoding_time `0.7851s`
  - `yuv420p` CRF `25` cpu `4` → `xpsnr_min_db=34.7611`, sav `84.42%`, encoding_time `1.5663s`
  - `yuv420p` CRF `25` cpu `6` → `xpsnr_min_db=34.7346`, sav `84.11%`, encoding_time `0.815s`
  - `yuv420p` CRF `20` cpu `4` → `xpsnr_min_db=34.7525`, sav `81.95%`, encoding_time `1.4413s`
  - `yuv444p` CRF `32` cpu `4` → `xpsnr_min_db=47.9265`, sav `81.83%`, encoding_time `1.4295s`
  - `yuv420p` CRF `20` cpu `6` → `xpsnr_min_db=34.7869`, sav `81.49%`, encoding_time `0.9307s`
  - `yuv444p` CRF `32` cpu `6` → `xpsnr_min_db=48.0485`, sav `81.15%`, encoding_time `0.9831s`
  - `yuv444p` CRF `25` cpu `4` → `xpsnr_min_db=49.0612`, sav `77.28%`, encoding_time `1.3652s`
  - `yuv444p` CRF `25` cpu `6` → `xpsnr_min_db=49.1647`, sav `77.15%`, encoding_time `0.7092s`
  - `yuv444p` CRF `20` cpu `4` → `xpsnr_min_db=49.6109`, sav `74.36%`, encoding_time `1.5635s`
  - `yuv444p` CRF `20` cpu `6` → `xpsnr_min_db=49.5228`, sav `74.07%`, encoding_time `0.694s`
### `photo_smpte_bars` (photo_color)
- **By `ssim_all` (7 non-dominated):**
  - `yuv444p` CRF `32` cpu `4` → `ssim_all=0.99811`, sav `91.12%`, encoding_time `0.9325s`
  - `yuv444p` CRF `25` cpu `4` → `ssim_all=0.99989`, sav `91.1%`, encoding_time `0.6181s`
  - `yuv444p` CRF `20` cpu `4` → `ssim_all=0.99992`, sav `91.09%`, encoding_time `0.7989s`
  - `yuv444p` CRF `20` cpu `6` → `ssim_all=0.99993`, sav `89.65%`, encoding_time `0.8123s`
  - `yuv420p` CRF `32` cpu `6` → `ssim_all=0.97685`, sav `89.44%`, encoding_time `0.5476s`
  - `yuv420p` CRF `25` cpu `6` → `ssim_all=0.9772`, sav `89.23%`, encoding_time `0.5725s`
  - `yuv420p` CRF `20` cpu `6` → `ssim_all=0.97703`, sav `88.37%`, encoding_time `0.5651s`
- **By `xpsnr_min_db` (3 non-dominated):**
  - `yuv444p` CRF `32` cpu `4` → `xpsnr_min_db=52.6707`, sav `91.12%`, encoding_time `0.9325s`
  - `yuv444p` CRF `25` cpu `4` → `xpsnr_min_db=54.0913`, sav `91.1%`, encoding_time `0.6181s`
  - `yuv420p` CRF `32` cpu `6` → `xpsnr_min_db=37.67`, sav `89.44%`, encoding_time `0.5476s`
### `ui_sharp_lines` (screenshot_ui)
- **By `ssim_all` (11 non-dominated):**
  - `yuv420p` CRF `32` cpu `4` → `ssim_all=0.98377`, sav `90.06%`, encoding_time `0.7103s`
  - `yuv420p` CRF `25` cpu `4` → `ssim_all=0.98487`, sav `89.25%`, encoding_time `0.5781s`
  - `yuv444p` CRF `32` cpu `4` → `ssim_all=0.99489`, sav `89.14%`, encoding_time `0.8451s`
  - `yuv420p` CRF `32` cpu `6` → `ssim_all=0.98385`, sav `89.12%`, encoding_time `0.4258s`
  - `yuv444p` CRF `25` cpu `4` → `ssim_all=0.99542`, sav `88.49%`, encoding_time `0.7781s`
  - `yuv420p` CRF `25` cpu `6` → `ssim_all=0.98487`, sav `88.08%`, encoding_time `0.5659s`
  - `yuv444p` CRF `20` cpu `4` → `ssim_all=0.99547`, sav `87.24%`, encoding_time `0.9723s`
  - `yuv420p` CRF `20` cpu `6` → `ssim_all=0.98538`, sav `87.05%`, encoding_time `0.4748s`
  - `yuv444p` CRF `32` cpu `6` → `ssim_all=0.99422`, sav `86.69%`, encoding_time `0.6435s`
  - `yuv444p` CRF `25` cpu `6` → `ssim_all=0.99558`, sav `84.65%`, encoding_time `0.5391s`
  - `yuv444p` CRF `20` cpu `6` → `ssim_all=0.99604`, sav `81.88%`, encoding_time `0.5558s`
- **By `xpsnr_min_db` (11 non-dominated):**
  - `yuv420p` CRF `32` cpu `4` → `xpsnr_min_db=40.5817`, sav `90.06%`, encoding_time `0.7103s`
  - `yuv420p` CRF `25` cpu `4` → `xpsnr_min_db=40.6138`, sav `89.25%`, encoding_time `0.5781s`
  - `yuv444p` CRF `32` cpu `4` → `xpsnr_min_db=44.6922`, sav `89.14%`, encoding_time `0.8451s`
  - `yuv420p` CRF `32` cpu `6` → `xpsnr_min_db=40.276`, sav `89.12%`, encoding_time `0.4258s`
  - `yuv444p` CRF `25` cpu `4` → `xpsnr_min_db=44.5304`, sav `88.49%`, encoding_time `0.7781s`
  - `yuv420p` CRF `25` cpu `6` → `xpsnr_min_db=40.6289`, sav `88.08%`, encoding_time `0.5659s`
  - `yuv444p` CRF `20` cpu `4` → `xpsnr_min_db=45.6128`, sav `87.24%`, encoding_time `0.9723s`
  - `yuv420p` CRF `20` cpu `6` → `xpsnr_min_db=40.5305`, sav `87.05%`, encoding_time `0.4748s`
  - `yuv444p` CRF `32` cpu `6` → `xpsnr_min_db=44.5784`, sav `86.69%`, encoding_time `0.6435s`
  - `yuv444p` CRF `25` cpu `6` → `xpsnr_min_db=44.4439`, sav `84.65%`, encoding_time `0.5391s`
  - `yuv444p` CRF `20` cpu `6` → `xpsnr_min_db=45.7478`, sav `81.88%`, encoding_time `0.5558s`
### `photo_texture_zoneplate` (photo_texture)
- **By `ssim_all` (10 non-dominated):**
  - `yuv420p` CRF `32` cpu `6` → `ssim_all=0.68685`, sav `94.76%`, encoding_time `0.6146s`
  - `yuv420p` CRF `25` cpu `4` → `ssim_all=0.69387`, sav `92.86%`, encoding_time `1.8782s`
  - `yuv420p` CRF `25` cpu `6` → `ssim_all=0.69384`, sav `92.86%`, encoding_time `0.5959s`
  - `yuv420p` CRF `20` cpu `4` → `ssim_all=0.69564`, sav `91.64%`, encoding_time `1.4089s`
  - `yuv444p` CRF `32` cpu `4` → `ssim_all=0.99334`, sav `90.84%`, encoding_time `2.099s`
  - `yuv444p` CRF `32` cpu `6` → `ssim_all=0.99296`, sav `90.23%`, encoding_time `0.8545s`
  - `yuv444p` CRF `25` cpu `4` → `ssim_all=0.99655`, sav `87.72%`, encoding_time `3.9284s`
  - `yuv444p` CRF `25` cpu `6` → `ssim_all=0.99644`, sav `86.9%`, encoding_time `0.8066s`
  - `yuv444p` CRF `20` cpu `4` → `ssim_all=0.99772`, sav `85.65%`, encoding_time `7.1036s`
  - `yuv444p` CRF `20` cpu `6` → `ssim_all=0.99765`, sav `84.74%`, encoding_time `0.8482s`
- **By `xpsnr_min_db` (11 non-dominated):**
  - `yuv420p` CRF `32` cpu `6` → `xpsnr_min_db=24.691`, sav `94.76%`, encoding_time `0.6146s`
  - `yuv420p` CRF `32` cpu `4` → `xpsnr_min_db=24.6918`, sav `94.74%`, encoding_time `4.4832s`
  - `yuv420p` CRF `25` cpu `4` → `xpsnr_min_db=24.7442`, sav `92.86%`, encoding_time `1.8782s`
  - `yuv420p` CRF `25` cpu `6` → `xpsnr_min_db=24.7435`, sav `92.86%`, encoding_time `0.5959s`
  - `yuv420p` CRF `20` cpu `4` → `xpsnr_min_db=24.7612`, sav `91.64%`, encoding_time `1.4089s`
  - `yuv444p` CRF `32` cpu `4` → `xpsnr_min_db=42.4363`, sav `90.84%`, encoding_time `2.099s`
  - `yuv444p` CRF `32` cpu `6` → `xpsnr_min_db=42.0849`, sav `90.23%`, encoding_time `0.8545s`
  - `yuv444p` CRF `25` cpu `4` → `xpsnr_min_db=45.4009`, sav `87.72%`, encoding_time `3.9284s`
  - `yuv444p` CRF `25` cpu `6` → `xpsnr_min_db=45.2446`, sav `86.9%`, encoding_time `0.8066s`
  - `yuv444p` CRF `20` cpu `4` → `xpsnr_min_db=47.2643`, sav `85.65%`, encoding_time `7.1036s`
  - `yuv444p` CRF `20` cpu `6` → `xpsnr_min_db=47.0465`, sav `84.74%`, encoding_time `0.8482s`

> **Note:** This sweep uses an **exploratory synthetic corpus**. Official profiles (`sdr_default`, `screenshot_ui`) remain `parameters_calibrated=False`, `min_savings_pct=None`, `assurance_scope='structural_only'`.
