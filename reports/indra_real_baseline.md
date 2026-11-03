# Indra OCR Real-Document Baseline Report

## 1. Objective and Scope

A two-document preliminary baseline to verify that Indra OCR 1.1.2 executes correctly on
real production documents and to record timing and memory figures for academic evaluation.

This is **not** a comparative benchmark. Results from two documents do not generalise to
production accuracy.

## 2. Verification Corrections Applied

Two issues were identified and corrected before the final run:

### Correction 1 — Forced OCR mode confirmed at load time

**Issue:** The previous baseline passed `mode="ocr"` as a keyword to the adapter's
`run_ocr_indra()`. However, the adapter only uses that keyword to create a new converter
when `ocr=None`. If an already-initialised `ocr` object is passed in, the keyword is
silently ignored and the converter's own baked-in mode applies.

**Fix:** `indra_ocr.load(threads=1, mode="ocr")` is now called explicitly so `mode` is
set on the `Converter` object itself. Immediately after loading, the script asserts
`ocr.mode == "ocr"` and aborts if it does not match. This was confirmed:

```
ocr.mode confirmed: 'ocr'
```

### Correction 2 — All PDF pages processed

**Issue:** `run_ocr_indra()` processes only one page by default (`page_index=0`). The
previous baseline ran only the first page and reported 150 lines, incorrectly implying
full-document coverage.

**Fix:** The script now iterates `page_index` from `0` to `page_count - 1`, collecting
per-page line counts and times, then reports totals. The 3-page PDF yielded 349 lines
across all pages.

## 3. Environment

| Property | Value |
|---|---|
| Git branch | `indra-eval` |
| Python | 3.13.14 |
| Virtual environment | `venv/indra-eval` |
| Indra OCR version | 1.1.2 |
| CPU cores used | 1 (`threads=1`) |
| Multiprocessing | None |
| OS | Windows 11 |
| Pillow | Not installed — PNG DPI read from `pHYs` chunk via stdlib `struct` |

## 4. Documents Processed

| Label | Type | Description |
|---|---|---|
| Document 1 | PDF | A 3-page student exemption form. Filename withheld. |
| Document 2 | Image | A single-page PNG scan from a packet directory. Filename withheld. |

Both documents were processed entirely in memory. No raw OCR text was printed, logged,
or saved.

## 5. Method

- Indra loaded with `indra_ocr.load(threads=1, mode="ocr")`.
- `ocr.mode` verified `== "ocr"` before any inference.
- PDF: all pages iterated with `page_index=0..N-1` via `run_ocr_indra(pdf_path, ocr=ocr, page_index=i)`.
- Image: `run_ocr_indra(img_path, ocr=ocr, source_dpi=96.0)`.
- DPI for image read from PNG `pHYs` chunk; confirmed 96.0 DPI.
- Scale factor to 300 DPI: `300 / 96 = 3.125`.
- Timing: `time.perf_counter()`.
- Peak memory: Windows `GetProcessMemoryInfo` (`PeakWorkingSetSize`).

## 6. Results

### Initialisation

| Metric | Value |
|---|---|
| Model initialisation time | 2.08 s |
| Peak working-set after init | ~426 MB |
| `ocr.mode` confirmed | `"ocr"` |

### Document 1 — PDF (all 3 pages)

| Metric | Value |
|---|---|
| Page count | 3 |
| OCR mode | forced (`ocr`), confirmed via `ocr.mode` |
| Page 1 — lines | 149 (1.81 s) |
| Page 2 — lines | 39 (0.78 s) |
| Page 3 — lines | 161 (1.89 s) |
| **Total lines (all pages)** | **349** |
| **Total OCR time** | **4.48 s** |
| Confidence values in [0, 1] | PASS |
| Bounding-box coordinates valid | PASS |
| Accuracy | not measured |

> **Note:** The previous run reported 150 lines from page 1 only. The corrected total
> across all 3 pages is 349 lines.

### Document 2 — Image

| Metric | Value |
|---|---|
| Dimensions | 2550 × 3513 px |
| DPI (pHYs chunk) | 96.0 |
| Scale factor to 300 DPI | 3.1250 |
| OCR mode | forced (`ocr`), confirmed via `ocr.mode` |
| Lines detected | 148 |
| OCR time | 1.43 s |
| Confidence values in [0, 1] | PASS |
| Bounding-box coordinates valid | PASS |
| Accuracy | not measured |

### Memory

| Metric | Value |
|---|---|
| Peak working-set (total process) | **509.1 MB** |
| Measurement type | Windows `PeakWorkingSetSize` (high-water mark) |
| Coverage | Includes interpreter baseline, model weights, and all inference (PDF all pages + image) |

Peak is well within the 2 GB constraint.

## 7. Accuracy

Ground-truth field files are not available for these documents. Accuracy was not measured.
"Lines detected" is an output line count only; it does not imply correct recognition.

## 8. Privacy and Data Handling

- Original filenames and full paths are not included in this report.
- No student names, IDs, or any extracted text appear in this report.
- No OCR output was written to disk.
- Only the two specified documents were processed.

## 9. Repository State After Execution

Pre-existing working-tree modifications (from Oct 19) remain untouched:

```
 M src/ocr.py
 M src/packet/pages.py
 M src/pdf_to_images.py
 M src/run_batch.py
 M src/to_transcript.py
 M streamlit_app.py
```

New untracked files from this evaluation:

```
?? INDRA_EVAL_STATE.md
?? reports/indra_real_baseline.md   ← this report
?? scripts/indra_real_baseline.py   ← baseline script
?? src/ocr_indra.py
?? tests/test_indra.py
```

Protected files (`src/ocr.py`, `src/reconstruct.py`, `src/form.py`, `src/classify.py`,
`src/validate.py`) were **not** modified.

## 10. Limitations

- Two-document sample; results are not statistically significant.
- Image DPI is 96 (screen resolution); production scans should be 300 DPI for best
  recognition quality. The 3.125× scale factor corrects bounding-box coordinates but
  does not improve underlying image resolution.
- No comparative benchmark against PaddleOCR, Tesseract, or RapidOCR.
- Accuracy unmeasured — no ground-truth field files available.
- Peak memory includes the full Python interpreter; Indra model weights alone account
  for approximately 380–426 MB.

## 11. Commands to Reproduce

```powershell
# Run the baseline (prints anonymised stats only)
cd C:\Users\peeep\Desktop\transcript-advisor
venv\indra-eval\Scripts\python.exe scripts\indra_real_baseline.py

# With PowerShell wall-clock timing
Measure-Command { venv\indra-eval\Scripts\python.exe scripts\indra_real_baseline.py }
```

The script prints per-page OCR time and the model init time separately, so you can
distinguish cold-start overhead from inference in your own measurements.

---

*Generated by `scripts/indra_real_baseline.py` on the `indra-eval` branch.
No student text was exposed.*
