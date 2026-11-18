from __future__ import annotations
from src.rules.match import load_rules, match_courses

import io
import json
import os
import tempfile
import time
import tracemalloc
from pathlib import Path
from typing import Any
from rules import apply_rules, summarize, polish

# import hmac, streamlit as st

# if not st.session_state.get("authed"):
#     entered = st.text_input("Password", type="password")
#     if entered and hmac.compare_digest(entered, st.secrets.get("password", "")):
#         st.session_state["authed"] = True
#         st.rerun()
#     st.stop()
import pandas as pd
from PIL import Image, ImageDraw

try:
    import streamlit as st
except Exception:  # pragma: no cover - streamlit is installed in app runtime
    st = None

from src.ocr_indra import make_ocr_indra, run_ocr_indra
from src.pdf_to_images import pdf_to_images
from src.reconstruct import reconstruct
from src.to_transcript import build_transcript
from src.validate import validate_transcript

MAX_UPLOAD_SIZE_BYTES = 10 * 1024 * 1024
MAX_PDF_PAGES = 5
MAX_RENDER_DPI = 300 # 200
LAYOUT_REGISTRY = {"fast": "Fast layout"}


def _cache_resource(func):
    if st is not None:
        return st.cache_resource(show_spinner=False)(func)
    return func


@_cache_resource
def get_ocr_engine():
    return make_ocr_indra(threads=1, mode="ocr")


# def _require_access() -> bool:
#     if st is None:
#         return True

#     password = None
#     try:
#         password = st.secrets["app"]["password"]
#     except Exception:
#         password = os.environ.get("TRANSCRIPT_ADVISOR_PASSWORD")

#     if not password:
#         return True

#     if st.session_state.get("app_authenticated"):
#         return True

#     st.title("Transcript Advisor")
#     st.caption("Uploaded files are processed in memory and deleted after the session. Do not upload real student records to a public deployment.")
#     entered = st.text_input("Password", type="password", key="transcript_password")
#     if st.button("Unlock"):
#         if entered == password:
#             st.session_state["app_authenticated"] = True
#             st.rerun()
#         else:
#             st.error("Incorrect password.")
#     st.stop()
#     return False


def _course_rows(transcript) -> pd.DataFrame:
    rows: list[dict[str, Any]] = []
    for semester in transcript.semesters:
        for course in semester.courses:
            rows.append(
                {
                    "semester": semester.label,
                    "code": course.code,
                    "title": course.title or "",
                    "credit_hours": course.credit_hours,
                    "points": course.points_earned,
                    "grade": course.grade or "",
                    "remarks": course.remarks or "",
                    "needs_review": course.needs_review,
                    "reasons": " | ".join(course.review_reasons),
                }
            )
    return pd.DataFrame(rows)


def _apply_edited_rows(transcript, edited_df: pd.DataFrame) -> None:
    row_map = {
        (semester.label, course.code): course
        for semester in transcript.semesters
        for course in semester.courses
    }

    for _, row in edited_df.iterrows():
        course = row_map.get((row["semester"], row["code"]))
        if course is None:
            continue
        course.title = row["title"] or None
        course.credit_hours = None if pd.isna(row["credit_hours"]) else float(row["credit_hours"])
        course.points_earned = None if pd.isna(row["points"]) else float(row["points"])
        course.grade = row["grade"] or None
        course.remarks = row["remarks"] or None

    for semester in transcript.semesters:
        semester.needs_review = False
        semester.review_reasons = []
        for course in semester.courses:
            course.needs_review = False
            course.review_reasons = []

    validate_transcript(transcript)


def _image_for_ocr(page_path: str | Path | None, items: list[dict[str, Any]], preview_bytes: bytes | None = None) -> Image.Image:
    if preview_bytes is not None:
        image = Image.open(io.BytesIO(preview_bytes)).convert("RGB")
    else:
        image = Image.open(page_path).convert("RGB")
    draw = ImageDraw.Draw(image)
    for item in items:
        bbox = item.get("bbox") or [0, 0, 0, 0]
        try:
            x1, y1, x2, y2 = bbox
        except ValueError:
            continue
        draw.rectangle((x1, y1, x2, y2), outline=(255, 0, 0), width=2)
    return image


def _coerce_uploaded_file(uploaded_file: Any) -> tuple[str, bytes]:
    if hasattr(uploaded_file, "name") and hasattr(uploaded_file, "getvalue"):
        return uploaded_file.name, uploaded_file.getvalue()
    if isinstance(uploaded_file, (str, os.PathLike)):
        path = Path(uploaded_file)
        return path.name, path.read_bytes()
    raise TypeError("Uploaded content must be a file-like object or a path.")


def process_uploaded_file(uploaded_file: Any, university: str = "fast", ocr_engine=None, render_dpi: int = MAX_RENDER_DPI) -> dict[str, Any]:
    timings: dict[str, float] = {}
    total_start = time.perf_counter()
    if ocr_engine is None:
        init_start = time.perf_counter()
        ocr_engine = get_ocr_engine()
        timings["ocr_initialization"] = time.perf_counter() - init_start
    else:
        timings["ocr_initialization"] = 0.0

    filename, payload = _coerce_uploaded_file(uploaded_file)
    if len(payload) > MAX_UPLOAD_SIZE_BYTES:
        raise ValueError(f"{filename} is too large. Keep uploads under {MAX_UPLOAD_SIZE_BYTES / (1024 * 1024):.0f} MB.")
    source_path = None
    page_ocr: list[dict[str, Any]] = []
    try:
        with tempfile.TemporaryDirectory() as tmp_dir:
            tmp_path = Path(tmp_dir)
            source_path = tmp_path / filename
            source_path.write_bytes(payload)

            if source_path.suffix.lower() == ".pdf":
                pages = pdf_to_images(
                    source_path,
                    tmp_path / "rendered",
                    dpi=render_dpi,
                    timings=timings,
                    max_pages=MAX_PDF_PAGES,
                )
            else:
                pages = [source_path]
                timings["pdf_open_page_count"] = 0.0
                timings["page_rendering"] = 0.0

            reconstructed: list[dict[str, Any]] = []
            for page_index, page in enumerate(pages, start=1):
                items = run_ocr_indra(page, ocr_engine, source_dpi=float(render_dpi))
                reconstruction_start = time.perf_counter()
                reconstructed.extend(reconstruct({"items": items}))
                timings["reconstruction"] = (
                    timings.get("reconstruction", 0.0)
                    + time.perf_counter() - reconstruction_start
                )
                preview_buffer = io.BytesIO()
                Image.open(page).save(preview_buffer, format="PNG")
                page_ocr.append({
                    "page": page_index,
                    "items": items,
                    "preview_bytes": preview_buffer.getvalue(),
                })

            validation_before_build = timings.get("pydantic_validation", 0.0)
            parse_start = time.perf_counter()
            transcript = build_transcript(reconstructed, university, timings)
            build_elapsed = time.perf_counter() - parse_start
            timings["transcript_building"] = max(
                0.0,
                build_elapsed
                - (timings.get("pydantic_validation", 0.0) - validation_before_build),
            )

            validation_start = time.perf_counter()
            validate_transcript(transcript)
            timings["transcript_validation"] = time.perf_counter() - validation_start
            timings["total_processing"] = time.perf_counter() - total_start

            return {
                "file_name": filename,
                "transcript": transcript,
                "page_ocr": page_ocr,
                "timings": timings,
                "status": "needs_review" if transcript.needs_review else "ok",
            }
    finally:
        if source_path is not None and source_path.exists():
            source_path.unlink(missing_ok=True)


def _render_preview(page_ocr: list[dict[str, Any]], page_number: int) -> Image.Image:
    page_record = next((entry for entry in page_ocr if entry["page"] == page_number), None)
    if page_record is None:
        raise ValueError(f"Page {page_number} not found in OCR result.")
    return _image_for_ocr(None, page_record["items"], preview_bytes=page_record.get("preview_bytes"))


def smoke_test_fixture(file_path: str | Path = "tests/fixtures/ocr_result.example.json", university: str = "University ABC") -> Any:
    fixture_path = Path(file_path)
    ocr_payload = json.loads(fixture_path.read_text(encoding="utf-8"))
    transcript = build_transcript(reconstruct(ocr_payload), university)
    validate_transcript(transcript)
    return transcript


def benchmark_fixture(file_path: str | Path = "tests/fixtures/ocr_result.example.json") -> dict[str, float | int]:
    fixture_path = Path(file_path)
    tracemalloc.start()
    start = time.perf_counter()
    transcript = smoke_test_fixture(fixture_path)
    elapsed = time.perf_counter() - start
    _, peak_bytes = tracemalloc.get_traced_memory()
    tracemalloc.stop()
    page_count = 1 if "page" not in json.loads(fixture_path.read_text(encoding="utf-8")) else int(json.loads(fixture_path.read_text(encoding="utf-8"))['page'])
    return {
        "semester_count": len(transcript.semesters),
        "page_count": page_count,
        "seconds_total": elapsed,
        "seconds_per_page": elapsed / max(page_count, 1),
        "peak_memory_bytes": int(peak_bytes),
    }


def main() -> None:
    if st is None:
        raise RuntimeError("streamlit must be installed to run the app.")

    # _require_access()

    st.title("Transcript Advisor")
    st.caption("Upload transcript PDFs or page images, review flagged values, and export corrected JSON or CSV results.")
    st.info("Uploaded files are processed in memory and deleted after the session. Do not upload real student records to a public deployment.")

    with st.sidebar:
        st.header("Controls")
        university = st.selectbox("Layout / university", list(LAYOUT_REGISTRY.keys()), index=0)
        study_plan = st.selectbox("Study plan", ["BS(CS) - Fall 2025"])
        uploaded_files = st.file_uploader(
            "Upload transcript file(s)",
            accept_multiple_files=True,
            type=["pdf", "png", "jpg", "jpeg"],
        )

        if st.button("Clear session"):
            for key in list(st.session_state.keys()):
                st.session_state.pop(key)
            st.rerun()

    if uploaded_files:
        st.session_state.setdefault("processed_files", {})
        for uploaded_file in uploaded_files:
            if uploaded_file.name in st.session_state["processed_files"]:
                continue

            if uploaded_file.size > MAX_UPLOAD_SIZE_BYTES:
                st.warning(f"{uploaded_file.name} is too large. Keep uploads under {MAX_UPLOAD_SIZE_BYTES / (1024 * 1024):.0f} MB.")
                continue

            try:
                with st.status(f"Processing {uploaded_file.name}", expanded=True) as status:
                    result = process_uploaded_file(uploaded_file, university=university)
                    for step_name, elapsed in result["timings"].items():
                        status.write(f"{step_name.title()}: {elapsed:.2f}s")
                    status.update(label=f"Completed {uploaded_file.name}", state="complete")
                    st.session_state["processed_files"][uploaded_file.name] = result
            except Exception as exc:  # pragma: no cover - app UI path only
                st.error(f"{uploaded_file.name}: {exc}")

    if not st.session_state.get("processed_files"):
        st.markdown("No files uploaded yet. Add a transcript PDF or image and the review screen will appear here.")
        return

    tabs = st.tabs(list(st.session_state["processed_files"].keys()))
    for tab, file_name in zip(tabs, st.session_state["processed_files"].keys()):
        with tab:
            result = st.session_state["processed_files"][file_name]
            transcript = result["transcript"]
            course_df = _course_rows(transcript)
            
            n_courses = sum(len(s.courses) for s in transcript.semesters)
            if n_courses == 0:
                st.error("No courses were read from this file. Upload the transcript, not the exemption form.")
            else:
                codes = [c.code for s in transcript.semesters for c in s.courses
                         if (c.grade or "").strip().upper() not in ("W", "I", "F")]
                rec = match_courses(codes, load_rules("bs_cs_fall2025"))
                st.warning("PLACEHOLDER RULES: not official exemption policy.")
                st.subheader("Recommendation")
                st.write("Exempted:", [e["fast_code"] for e in rec["exempted"]])
                st.write("Still to take:", [m["fast_code"] for m in rec["must_take"]])
                st.write("Review (no rule yet):", [r["transcript_code"] for r in rec["review"]]) # 

            course_df = _course_rows(transcript)

            st.subheader(file_name)
            cols = st.columns(4)
            cols[0].metric("Semesters", len(transcript.semesters))
            cols[1].metric("Courses", sum(len(s.courses) for s in transcript.semesters))
            cols[2].metric("Flagged courses", sum(1 for s in transcript.semesters for c in s.courses if c.needs_review))
            cols[3].metric("Checks failed", len(transcript.review_reasons))

            if transcript.semesters:
                for semester in transcript.semesters:
                    with st.container():
                        st.markdown(f"### {semester.label}")
                        summary_cols = st.columns(4)
                        summary_cols[0].metric("Credits attempted", semester.credits_attempted or 0.0)
                        summary_cols[1].metric("Credits earned", semester.credits_earned or 0.0)
                        summary_cols[2].metric("GPA", semester.gpa or 0.0)
                        summary_cols[3].metric("CGPA", semester.cgpa or 0.0)

            if transcript.footer:
                footer = transcript.footer
                st.markdown("### Footer")
                footer_cols = st.columns(4)
                footer_cols[0].metric("CGPA required", footer.cgpa_required or 0.0)
                footer_cols[1].metric("CGPA earned", footer.cgpa_earned or 0.0)
                footer_cols[2].metric("Credits required", footer.credits_required or 0.0)
                footer_cols[3].metric("Credits completed", footer.credits_completed or 0.0)

            if transcript.review_reasons:
                with st.expander("Review reasons"):
                    for reason in transcript.review_reasons:
                        st.write(f"- {reason}")

            with st.expander("Course review list"):
                for semester in transcript.semesters:
                    for course in semester.courses:
                        if course.review_reasons:
                            st.write(f"{semester.label} / {course.code}: {'; '.join(course.review_reasons)}")

            preview_enabled = st.checkbox("Show OCR page preview", key=f"preview_{file_name}")
            if preview_enabled and result.get("page_ocr"):
                page_numbers = [entry["page"] for entry in result["page_ocr"]]
                preview_page = st.selectbox("Select page", page_numbers, key=f"preview_page_{file_name}")
                st.image(_render_preview(result["page_ocr"], preview_page), use_column_width=True)

            edited_df = st.data_editor(course_df, use_container_width=True, hide_index=True, key=f"editor_{file_name}")
            if not edited_df.equals(course_df):
                _apply_edited_rows(transcript, edited_df)
                st.session_state["processed_files"][file_name]["transcript"] = transcript
                st.success("Validation re-run after edits.")
                st.write("Current checks:")
                for reason in transcript.review_reasons:
                    st.write(f"- {reason}")
                for semester in transcript.semesters:
                    for course in semester.courses:
                        if course.review_reasons:
                            st.write(f"{semester.label} / {course.code}: {'; '.join(course.review_reasons)}")

            json_payload = transcript.model_dump_json(indent=2)
            csv_payload = edited_df.to_csv(index=False)
            st.download_button("Download corrected JSON", json_payload, file_name=f"{Path(file_name).stem}.json", mime="application/json")
            st.download_button("Download course CSV", csv_payload, file_name=f"{Path(file_name).stem}.csv", mime="text/csv")

            st.caption(f"Render/OCR timings: {result['timings']}")


if __name__ == "__main__":
    main()
