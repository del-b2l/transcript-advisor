# Indra OCR Evaluation State

**Branch**: `indra-eval`  
**Current Phase**: Phase 3 (Completed & Verified)  
**Date**: November 3, 2026  
**Status**: Adapter implemented and verified on synthetic documents. Standing by for Phase 4 approval.

---

## 1. Environment & Architecture Isolation

- **Primary PaddleOCR Environment**: `.venv` (Python 3.13.14, PaddleOCR 3.7.0, PaddlePaddle 3.2.0, PyMuPDF 1.28.2). Completely untouched.
- **Dedicated Indra Evaluation Environment**: `venv/indra-eval` (Python 3.13.14, `indra-ocr` 1.1.2, `onnxruntime` 1.31.1, `opencv-python-headless` 5.0.0.93, `pypdfium2` 5.14.0).
- **Execution Constraints**: Strictly single-worker, single-threaded (`threads=1`, `cores=1`). No multiprocessing.

---

## 2. Git State & Working-Tree History

- **Branch**: `indra-eval` branched from `main` (commit `3a4a7b1`).
- **Pre-Existing Uncommitted Files** (Preserved from October 19, 2026; untouched during this evaluation):
  - Modified tracked files: `src/ocr.py`, `src/packet/pages.py`, `src/pdf_to_images.py`, `src/run_batch.py`, `src/to_transcript.py`, `streamlit_app.py`.
  - Untracked files: `src/benchmark_ocr.py`, `tests/test_ocr_benchmark.py`, `tests/test_packet_timing.py`.
- **Authorized Deliverables Created in this Evaluation**:
  - `src/ocr_indra.py` (Indra adapter)
  - `tests/test_indra.py` (Synthetic verification suite)
  - `INDRA_EVAL_STATE.md` (State documentation)

---

## 3. Indra Adapter Specifications (`src/ocr_indra.py`)

### A. Interface Parity with `src/ocr.py`
Returns a list of dictionaries with line-level bounding boxes and confidences:
```json
[
  {
    "text": "CS 1001 PROGRAMMING FUNDAMENTALS",
    "confidence": 0.958,
    "bbox": [298.2, 469.5, 1177.7, 500.8]
  }
]
```
- Coordinates are strictly normalized to **300-DPI pixel space** for seamless consumption by `src/reconstruct.py` and `src/packet/form.py`.
- Confidence values are strictly clamped to the `[0.0, 1.0]` range.
- Empty pages return an empty list `[]`.

### B. PDF Processing & Modes (`mode="auto"` vs `mode="ocr"`)
- Uses Indra's native PDF pipeline (`conv.pdf_page(str(pdf_path), doc, page_index)`).
- **`mode="auto"`**: Checks the embedded PDF text layer (`read_text_layer`). If the text layer is valid and sound, it extracts text directly (`page.source == "text"`). If no text layer exists (e.g. scanned image PDF), it falls back to visual OCR (`page.source == "ocr"`).
- **`mode="ocr"`**: Completely bypasses the PDF digital text layer, forcing pure visual OCR across all pages (`page.source == "ocr"`).

### C. Deterministic DPI & Coordinate Conversion
- **Target Coordinate Space**: 300 DPI.
- **Conversion Formula**:
  $$\text{scale\_factor} = \frac{\text{TARGET\_DPI}}{\text{source\_dpi}} = \frac{300.0}{\text{source\_dpi}}$$
  $$x_{300} = x_{\text{source}} \times \text{scale\_factor}, \quad y_{300} = y_{\text{source}} \times \text{scale\_factor}$$
- **Resolution Derivation**:
  - **PDF Documents**: Derived directly from the actual rendering scale computed by Indra: `source_dpi = conv.page_scale(page) * 72.0` (default 200.0 DPI $\rightarrow$ scale factor = 1.5000).
  - **Image Files**: Extracted from verified image metadata (PNG `pHYs` chunk or JPEG JFIF `APP0` density). If metadata is absent, an explicit `source_dpi` parameter must be provided.
  - **NumPy Arrays**: Explicit `source_dpi` parameter is mandatory.
  - **Heuristic Removal**: All image-dimension-based guessing has been removed. If DPI cannot be verified, `ValueError` is raised immediately.

---

## 4. Resource & Memory Measurements

Measured via Windows kernel working set API (`ctypes.windll.psapi.GetProcessMemoryInfo`):

| Metric | Measurement (MB) | Details |
| :--- | :---: | :--- |
| **Base Process Working Set** | 101.04 MB | Python interpreter + imported C runtimes |
| **Post-Model Initialization Working Set** | 375.15 MB | ONNX models & weights loaded into memory |
| **Model Initialization Overhead** | 274.11 MB | Incremental allocation for engine loading |
| **Post-Inference Working Set** | 384.88 MB | Active working set during page processing |
| **Inference Incremental Memory** | 9.72 MB | Dynamic working buffer allocation |
| **Total Process Peak Working Set** | **720.77 MB** | Highest physical memory high-water mark |
| **Memory Constraint (Ceiling)** | **2048.00 MB** | Maximum permissible memory |
| **Headroom Under Limit** | **1327.23 MB** | **64.8% safety headroom** (Used 35.2%) |

---

## 5. Synthetic Verification Results (`tests/test_indra.py`)

All tests use 100% synthetic generated documents:

1. **Empty Page Handling**: PASSED (returns `[]` on empty NumPy arrays and blank PDFs).
2. **Coordinate Scaling Calculation**: PASSED (150 DPI = 2.0, 200 DPI = 1.5, 300 DPI = 1.0; 0 and negative DPI raise `ValueError`).
3. **Unknown DPI Handling**: PASSED (raises `ValueError` when `source_dpi` is omitted for images/arrays without metadata).
4. **Coordinate Accuracy**: PASSED (verified synthetic text bounding boxes against known drawn coordinates).
5. **Mode `auto` vs `ocr` on Text PDF**: PASSED (verified `page.source == 'text'` in auto mode, `page.source == 'ocr'` in forced OCR mode).
6. **Mode `auto` on Scanned PDF**: PASSED (verified fallback to `page.source == 'ocr'`).
7. **2 GB RAM Constraint**: PASSED ($720.77\text{ MB} \ll 2048\text{ MB}$).

---

## 6. Safety & Compliance Constraints

- **Real Student Data**: Strictly zero interaction. No real documents read, logged, or processed.
- **Multiprocessing**: Strictly disabled. 1 worker, 1 thread (`threads=1`).
- **Documentation Integrity**: Existing source code and pre-existing working-tree changes preserved.

