"""Minimal Indra OCR baseline for two real documents.

Verification corrections applied:
  1. Forced OCR mode is set at indra_ocr.load(mode='ocr'), not via adapter keyword.
     ocr.mode is confirmed == 'ocr' before any inference.
  2. All PDF pages are processed in a loop using page_index; results aggregated.
     DPI metadata is read from the PNG pHYs chunk without Pillow (pure stdlib).

Reports only anonymised statistics. No raw OCR text is printed or saved.
"""

import sys
import subprocess
import time
import struct
import pathlib
import ctypes
from ctypes import wintypes

# Ensure project root (parent of scripts/) is on sys.path
_PROJECT_ROOT = pathlib.Path(__file__).resolve().parents[1]
if str(_PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(_PROJECT_ROOT))

# -------------------------------------------------------------------
# Git branch check
# -------------------------------------------------------------------
def get_current_branch() -> str:
    result = subprocess.run(
        ["git", "-C", str(_PROJECT_ROOT), "rev-parse", "--abbrev-ref", "HEAD"],
        capture_output=True, text=True, check=False,
    )
    return result.stdout.strip()


# -------------------------------------------------------------------
# Windows peak working-set helper (process high-water mark)
# -------------------------------------------------------------------
class PROCESS_MEMORY_COUNTERS(ctypes.Structure):
    _fields_ = [
        ("cb", wintypes.DWORD),
        ("PageFaultCount", wintypes.DWORD),
        ("PeakWorkingSetSize", ctypes.c_size_t),
        ("WorkingSetSize", ctypes.c_size_t),
        ("QuotaPeakPagedPoolUsage", ctypes.c_size_t),
        ("QuotaPagedPoolUsage", ctypes.c_size_t),
        ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t),
        ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
        ("PagefileUsage", ctypes.c_size_t),
        ("PeakPagefileUsage", ctypes.c_size_t),
    ]


def get_peak_working_set_mb() -> float:
    """Return the process peak working-set (high-water mark) in MB."""
    GetProcessMemoryInfo = ctypes.windll.psapi.GetProcessMemoryInfo
    GetProcessMemoryInfo.argtypes = [
        wintypes.HANDLE, ctypes.POINTER(PROCESS_MEMORY_COUNTERS), wintypes.DWORD,
    ]
    GetProcessMemoryInfo.restype = wintypes.BOOL
    counters = PROCESS_MEMORY_COUNTERS()
    counters.cb = ctypes.sizeof(PROCESS_MEMORY_COUNTERS)
    GetProcessMemoryInfo(
        ctypes.windll.kernel32.GetCurrentProcess(),
        ctypes.byref(counters), counters.cb,
    )
    return counters.PeakWorkingSetSize / (1024 * 1024)


# -------------------------------------------------------------------
# Pure-stdlib PNG DPI reader (no Pillow required)
# -------------------------------------------------------------------
def read_png_metadata(path: pathlib.Path) -> dict:
    """Return dict: width, height, dpi_x, dpi_y (or None if pHYs absent/unit=0)."""
    PNG_SIG = b'\x89PNG\r\n\x1a\n'
    data = path.read_bytes()
    if data[:8] != PNG_SIG:
        raise ValueError(f"{path.name} is not a PNG file")
    meta = {"width": None, "height": None, "dpi_x": None, "dpi_y": None}
    offset = 8
    while offset < len(data):
        length = struct.unpack(">I", data[offset:offset + 4])[0]
        chunk_type = data[offset + 4:offset + 8]
        chunk_data = data[offset + 8:offset + 8 + length]
        if chunk_type == b"IHDR":
            meta["width"] = struct.unpack(">I", chunk_data[0:4])[0]
            meta["height"] = struct.unpack(">I", chunk_data[4:8])[0]
        elif chunk_type == b"pHYs":
            ppu_x = struct.unpack(">I", chunk_data[0:4])[0]
            ppu_y = struct.unpack(">I", chunk_data[4:8])[0]
            unit = chunk_data[8]
            if unit == 1:  # metres — convert to DPI
                meta["dpi_x"] = round(ppu_x / 39.3701, 1)
                meta["dpi_y"] = round(ppu_y / 39.3701, 1)
            # unit==0: aspect ratio only, DPI unknown — leave None
        elif chunk_type == b"IEND":
            break
        offset += 4 + 4 + length + 4
    return meta


# -------------------------------------------------------------------
def main():
    # 1. Verify git branch
    branch = get_current_branch()
    if branch != "indra-eval":
        print(f"ERROR: Current branch is '{branch}'. Expected 'indra-eval'. Aborting.")
        sys.exit(1)
    print(f"Branch: {branch}  [OK]")

    # 2. Verify the two real documents exist
    pdf_path = _PROJECT_ROOT / "data/samples/exemption-forms/BU/Rabia Waqar - ISB (sent).pdf"
    img_path = _PROJECT_ROOT / "data/tmp/packet1/page_1.png"
    for p in (pdf_path, img_path):
        if not p.is_file():
            print(f"ERROR: Required file not found: {p}")
            sys.exit(1)
    print("Both input files located.  [OK]")

    # 3. Verify Indra import and version
    try:
        import indra_ocr
    except Exception as exc:
        print(f"ERROR: Cannot import indra_ocr: {exc}")
        sys.exit(1)
    version = getattr(indra_ocr, "__version__", "unknown")
    print(f"Indra OCR version: {version}  [OK]")

    # 4. Load model — CORRECTION 1:
    #    mode="ocr" is passed directly to indra_ocr.load() so it is baked into
    #    the Converter object, not assumed from an adapter keyword argument.
    #    We then verify ocr.mode == "ocr" before any inference.
    start_init = time.perf_counter()
    try:
        ocr = indra_ocr.load(threads=1, mode="ocr")
    except Exception as exc:
        print(f"ERROR: indra_ocr.load failed: {exc}")
        sys.exit(1)
    init_time = time.perf_counter() - start_init
    mem_after_init = get_peak_working_set_mb()

    # Confirm mode attribute
    confirmed_mode = getattr(ocr, "mode", "UNKNOWN")
    if confirmed_mode != "ocr":
        print(
            f"ERROR: Expected ocr.mode == 'ocr' after load, but got '{confirmed_mode}'. "
            "Cannot guarantee forced OCR. Aborting."
        )
        sys.exit(1)
    print(f"Model init: {init_time:.2f}s  |  ocr.mode confirmed: '{confirmed_mode}'  |  "
          f"peak RAM after init: {mem_after_init:.1f} MB")

    # 5. Import adapter (do not modify)
    try:
        from src.ocr_indra import run_ocr_indra, calculate_scale_factor
    except Exception as exc:
        print(f"ERROR: Cannot import src.ocr_indra: {exc}")
        sys.exit(1)

    summary = []

    # -------------------------------------------------------------------
    # 6a. PDF — CORRECTION 2: iterate ALL pages via page_index
    # -------------------------------------------------------------------
    try:
        import pypdfium2 as pdfium
        pdf_doc = pdfium.PdfDocument(str(pdf_path))
        page_count = len(pdf_doc)
        pdf_doc.close()
    except Exception as exc:
        print(f"ERROR: Could not open PDF with pypdfium2: {exc}")
        sys.exit(1)

    print(f"\nProcessing PDF: {page_count} page(s)  [forced OCR, one thread]")

    pdf_total_lines = 0
    pdf_page_lines = []
    pdf_page_times = []
    pdf_failure = None

    pdf_total_start = time.perf_counter()
    for idx in range(page_count):
        try:
            t0 = time.perf_counter()
            page_result = run_ocr_indra(pdf_path, ocr=ocr, page_index=idx)
            elapsed = time.perf_counter() - t0
            n = len(page_result)
            pdf_page_lines.append(n)
            pdf_page_times.append(elapsed)
            pdf_total_lines += n
            print(f"  Page {idx + 1}/{page_count}: {n} lines  ({elapsed:.2f}s)")
        except Exception as exc:
            pdf_failure = str(exc)
            print(f"  Page {idx + 1}/{page_count}: FAILED — {exc}")
            break
    pdf_total_time = time.perf_counter() - pdf_total_start

    if pdf_failure is None:
        # Validate schema on a sample of lines (not printing text)
        # Re-run page 0 briefly just to get items for validation
        sample = run_ocr_indra(pdf_path, ocr=ocr, page_index=0)
        valid_conf = all(0.0 <= r["confidence"] <= 1.0 for r in sample)
        valid_bbox = all(
            len(r["bbox"]) == 4
            and r["bbox"][0] <= r["bbox"][2]
            and r["bbox"][1] <= r["bbox"][3]
            for r in sample
        )
        summary.append({
            "type": "pdf",
            "status": "success",
            "pages": page_count,
            "page_lines": pdf_page_lines,
            "page_times": pdf_page_times,
            "total_lines": pdf_total_lines,
            "total_time": pdf_total_time,
            "valid_confidence": valid_conf,
            "valid_bbox": valid_bbox,
        })
    else:
        summary.append({"type": "pdf", "status": "failure", "error": pdf_failure})

    # -------------------------------------------------------------------
    # 6b. Image — DPI from pHYs chunk, forced OCR mode (already in ocr object)
    # -------------------------------------------------------------------
    try:
        png_meta = read_png_metadata(img_path)
    except Exception as exc:
        print(f"\nERROR reading PNG metadata: {exc}")
        sys.exit(1)

    width, height = png_meta["width"], png_meta["height"]
    dpi_x = png_meta["dpi_x"]

    if dpi_x is None:
        print(
            f"\nERROR: '{img_path.name}' pHYs chunk reports aspect-ratio only (unit=0) — "
            "DPI is unknown. Please confirm the intended DPI."
        )
        sys.exit(1)

    source_dpi = dpi_x
    scale = calculate_scale_factor(source_dpi)
    print(f"\nProcessing Image: {width}x{height}px  |  DPI from pHYs: {source_dpi}  "
          f"|  scale to 300 DPI: {scale:.4f}  [forced OCR, one thread]")

    try:
        t0 = time.perf_counter()
        img_result = run_ocr_indra(img_path, ocr=ocr, source_dpi=source_dpi)
        img_time = time.perf_counter() - t0

        valid_conf = all(0.0 <= r["confidence"] <= 1.0 for r in img_result)
        valid_bbox = all(
            len(r["bbox"]) == 4
            and r["bbox"][0] <= r["bbox"][2]
            and r["bbox"][1] <= r["bbox"][3]
            for r in img_result
        )
        summary.append({
            "type": "image",
            "status": "success",
            "dimensions": (width, height),
            "dpi": source_dpi,
            "scale_factor": scale,
            "lines": len(img_result),
            "ocr_time": img_time,
            "valid_confidence": valid_conf,
            "valid_bbox": valid_bbox,
        })
        print(f"  1/1: {len(img_result)} lines  ({img_time:.2f}s)")
    except Exception as exc:
        summary.append({"type": "image", "status": "failure", "error": str(exc)})
        print(f"  Image processing FAILED: {exc}")

    # -------------------------------------------------------------------
    # 7. Peak memory — process-wide high-water mark
    # -------------------------------------------------------------------
    peak_mem = get_peak_working_set_mb()

    # -------------------------------------------------------------------
    # 8. Anonymised summary (no raw OCR text)
    # -------------------------------------------------------------------
    print("\n=== Anonymised Results ===")
    print(f"Indra OCR version:               {version}")
    print(f"OCR mode (confirmed at load):    {confirmed_mode}")
    print(f"Model init time (s):             {init_time:.2f}")
    print(f"Peak working-set (MB):           {peak_mem:.1f}")
    print(f"  [Windows PeakWorkingSetSize — interpreter + model weights + all inference]")

    for entry in summary:
        print()
        if entry["status"] == "success":
            if entry["type"] == "pdf":
                print("Document 1 (PDF)")
                print(f"  Page count:          {entry['pages']}")
                print(f"  OCR mode:            forced ('ocr', confirmed via ocr.mode)")
                for i, (ln, t) in enumerate(zip(entry["page_lines"], entry["page_times"]), 1):
                    print(f"  Page {i} lines:        {ln}  ({t:.2f}s)")
                print(f"  Total lines (all):   {entry['total_lines']}")
                print(f"  Total OCR time (s):  {entry['total_time']:.2f}")
                print(f"  Confidence 0-1:      {'PASS' if entry['valid_confidence'] else 'FAIL'}")
                print(f"  BBox valid:          {'PASS' if entry['valid_bbox'] else 'FAIL'}")
                print(f"  Accuracy:            not measured")
            else:
                w, h = entry["dimensions"]
                print("Document 2 (Image)")
                print(f"  Dimensions:          {w}x{h}px")
                print(f"  DPI (pHYs chunk):    {entry['dpi']}")
                print(f"  Scale to 300 DPI:    {entry['scale_factor']:.4f}")
                print(f"  OCR mode:            forced ('ocr', confirmed via ocr.mode)")
                print(f"  Lines detected:      {entry['lines']}")
                print(f"  OCR time (s):        {entry['ocr_time']:.2f}")
                print(f"  Confidence 0-1:      {'PASS' if entry['valid_confidence'] else 'FAIL'}")
                print(f"  BBox valid:          {'PASS' if entry['valid_bbox'] else 'FAIL'}")
                print(f"  Accuracy:            not measured")
        else:
            print(f"{entry['type'].capitalize()} processing FAILED: {entry.get('error')}")

    print("\nDone. No student text was printed, logged, or saved.")


if __name__ == "__main__":
    main()
