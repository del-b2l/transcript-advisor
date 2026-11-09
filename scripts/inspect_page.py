import pypdfium2 as pdfium
from src.ocr_indra import make_ocr_indra

PDF = r"data\samples\exemption-forms\BU\Rabia Waqar - ISB (sent).pdf"  # redacted or synthetic only

conv = make_ocr_indra(threads=1, mode="ocr")
conv.dpi = 300
conv.mode = "ocr"  # force OCR on the image, ignore the scanner's hidden text layer

doc = pdfium.PdfDocument(PDF)
page = conv.pdf_page(PDF, doc, 0)

print("returned type:", type(page).__name__)
for name in sorted(vars(page)) if hasattr(page, "__dict__") else dir(page):
    if name.startswith("_"):
        continue
    val = getattr(page, name)
    if hasattr(val, "shape"):
        print(f"  {name}: array shape {val.shape}, dtype {val.dtype}")
    elif isinstance(val, (list, tuple)):
        print(f"  {name}: {type(val).__name__} of length {len(val)}")
    elif isinstance(val, (int, float, str, bool, type(None))):
        print(f"  {name}: {type(val).__name__} = {val!r}"[:120])
    else:
        print(f"  {name}: {type(val).__name__}")