import pytest

import src.packet.pages as packet_pages


def test_packet_ocr_timings_are_split_by_pass_and_page(tmp_path, monkeypatch):
    import pymupdf

    pdf_path = tmp_path / "two-pages.pdf"
    doc = pymupdf.open()
    doc.new_page()
    doc.new_page()
    doc.save(pdf_path)
    doc.close()

    def render(_page, _dpi, path, _timings):
        path.write_bytes(b"page")

    inference_times = iter((0.11, 0.22, 0.33))

    def fake_run_ocr(image_path, _ocr, timings):
        timings["ocr_inference"] = next(inference_times)
        if image_path.name == "p1.png":
            return [
                {"text": text}
                for text in ("CGPA", "Fall 2024", "GPA", "Credit Hours", "Grade")
            ]
        if image_path.name == "p2.png":
            return [{"text": "Dear Sir"}]
        return []

    monkeypatch.setattr(packet_pages, "_render", render)
    monkeypatch.setattr(packet_pages, "run_ocr", fake_run_ocr)
    timings: dict[str, float | int] = {}

    kept = packet_pages.process_packet_pages(
        pdf_path,
        tmp_path / "output",
        ocr=object(),
        timings=timings,
    )

    assert [page["page"] for page in kept] == [1]
    assert timings["ocr_inference"] == pytest.approx(0.66)
    assert timings["first_pass_ocr_calls"] == 2
    assert timings["first_pass_ocr_inference"] == pytest.approx(0.44)
    assert timings["first_pass_ocr_page_1_inference_seconds"] == pytest.approx(0.11)
    assert timings["first_pass_ocr_page_2_inference_seconds"] == pytest.approx(0.33)
    assert timings["second_pass_ocr_calls"] == 1
    assert timings["second_pass_ocr_inference"] == pytest.approx(0.22)
    assert timings["second_pass_ocr_page_1_inference_seconds"] == pytest.approx(0.22)
