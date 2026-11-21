from __future__ import annotations
from src.rules.match import load_rules, match_courses, norm

import hashlib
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
from src.rules.study_plan import parse_study_plan
from src.to_transcript import build_transcript
from src.validate import validate_transcript

MAX_UPLOAD_SIZE_BYTES = 10 * 1024 * 1024
MAX_PDF_PAGES = 5
MAX_RENDER_DPI = 300 # 200
LAYOUT_REGISTRY = {"fast": "Fast layout"}
STUDY_PLAN_RULES_PATH = Path("data/rules/study_plan_parsed.json")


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


def _review_details(transcript) -> dict[str, list[dict[str, str]]]:
    transcript_rollups = {
        "one or more courses need review.",
        "one or more semesters need review.",
    }
    return {
        "courses": [
            {
                "semester": semester.label,
                "course": course.code,
                "title": course.title or "",
                "reason": reason,
            }
            for semester in transcript.semesters
            for course in semester.courses
            for reason in course.review_reasons
        ],
        "semesters": [
            {"semester": semester.label, "reason": reason}
            for semester in transcript.semesters
            for reason in semester.review_reasons
            if reason.casefold() != "one or more courses need review"
        ],
        "transcript": [
            {"reason": reason}
            for reason in transcript.review_reasons
            if reason.casefold() not in transcript_rollups
        ],
    }


def _plan_review_rows(transcript, review: list[dict[str, str]]) -> list[dict[str, str]]:
    review_codes = {item["transcript_code"] for item in review}
    return [
        {
            "semester": semester.label,
            "course": course.code,
            "title": course.title or "",
            "reason": "No study-plan course or accepted equivalent is configured for this code.",
        }
        for semester in transcript.semesters
        for course in semester.courses
        if course.code in review_codes
    ]


def _save_study_plan_rules(rules: dict[str, Any]) -> None:
    STUDY_PLAN_RULES_PATH.parent.mkdir(parents=True, exist_ok=True)
    temporary_path = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            dir=STUDY_PLAN_RULES_PATH.parent,
            suffix=".tmp",
            delete=False,
        ) as temporary_file:
            temporary_path = Path(temporary_file.name)
            json.dump(rules, temporary_file, indent=1, ensure_ascii=False)
            temporary_file.write("\n")
        os.replace(temporary_path, STUDY_PLAN_RULES_PATH)
    finally:
        if temporary_path is not None and temporary_path.exists():
            temporary_path.unlink()


def _add_course_to_study_plan(code: str, title: str) -> None:
    rules = load_rules("study_plan_parsed")
    normalized_code = code.strip()
    if not any(
        norm(course["fast_code"]) == norm(normalized_code)
        for course in rules["courses"]
    ):
        rules["courses"].append(
            {"fast_code": normalized_code, "title": title.strip() or normalized_code}
        )

    equivalence = next(
        (
            item
            for item in rules.setdefault("equivalences", [])
            if norm(item["fast_code"]) == norm(normalized_code)
        ),
        None,
    )
    if equivalence is None:
        rules["equivalences"].append(
            {"fast_code": normalized_code, "accepts": [normalized_code]}
        )
    elif not any(norm(alias) == norm(normalized_code) for alias in equivalence["accepts"]):
        equivalence["accepts"].append(normalized_code)
    _save_study_plan_rules(rules)


def _mark_course_as_extra(code: str) -> None:
    rules = load_rules("study_plan_parsed")
    ignored_codes = rules.setdefault("ignored_transcript_codes", [])
    if not any(norm(ignored) == norm(code) for ignored in ignored_codes):
        ignored_codes.append(code.strip())
    _save_study_plan_rules(rules)


def _add_course_equivalence(transcript_code: str, plan_code: str) -> None:
    rules = load_rules("study_plan_parsed")
    target_course = next(
        (
            course
            for course in rules["courses"]
            if norm(course["fast_code"]) == norm(plan_code)
        ),
        None,
    )
    if target_course is None:
        raise ValueError(f"{plan_code} is not in the study plan.")

    equivalence = next(
        (
            item
            for item in rules.setdefault("equivalences", [])
            if norm(item["fast_code"]) == norm(target_course["fast_code"])
        ),
        None,
    )
    if equivalence is None:
        equivalence = {"fast_code": target_course["fast_code"], "accepts": []}
        rules["equivalences"].append(equivalence)
    if not any(
        norm(alias) == norm(transcript_code)
        for alias in equivalence["accepts"]
    ):
        equivalence["accepts"].append(transcript_code.strip())
    _save_study_plan_rules(rules)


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


def process_study_plan_upload(
    uploaded_file: Any,
    ocr_engine=None,
    render_dpi: int = MAX_RENDER_DPI,
) -> dict[str, Any]:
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

    page_items: list[list[dict[str, Any]]] = []
    with tempfile.TemporaryDirectory() as tmp_dir:
        tmp_path = Path(tmp_dir)
        source_path = tmp_path / Path(filename).name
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

        for page in pages:
            page_items.append(
                run_ocr_indra(page, ocr_engine, source_dpi=float(render_dpi))
            )

    parsed = parse_study_plan(page_items)
    timings["total_processing"] = time.perf_counter() - total_start
    return {
        "file_name": filename,
        "parsed": parsed,
        "timings": timings,
    }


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
        study_plan_upload = st.file_uploader(
            "Upload study plan",
            type=["pdf", "png", "jpg", "jpeg"],
            key="study_plan_upload",
        )
        uploaded_files = st.file_uploader(
            "Upload transcript file(s)",
            accept_multiple_files=True,
            type=["pdf", "png", "jpg", "jpeg"],
        )

        if st.button("Clear session"):
            for key in list(st.session_state.keys()):
                st.session_state.pop(key)
            st.rerun()

    if study_plan_upload is not None:
        try:
            study_plan_name, study_plan_payload = _coerce_uploaded_file(study_plan_upload)
            upload_id = hashlib.sha256(
                study_plan_name.encode("utf-8") + b"\0" + study_plan_payload
            ).hexdigest()
            cached_plan = st.session_state.get("study_plan_result")
            if cached_plan is not None and cached_plan.get("upload_id") != upload_id:
                st.session_state.pop("study_plan_result", None)
                cached_plan = None
            if cached_plan is None:
                with st.status(f"Processing study plan {study_plan_name}", expanded=True) as status:
                    result = process_study_plan_upload(study_plan_upload)
                    for step_name, elapsed in result["timings"].items():
                        status.write(f"{step_name.title()}: {elapsed:.2f}s")
                    status.update(label=f"Completed study plan {study_plan_name}", state="complete")
                st.session_state["study_plan_result"] = {
                    "upload_id": upload_id,
                    **result,
                }
        except Exception as exc:  # pragma: no cover - app UI path only
            st.error(f"Study plan {study_plan_upload.name}: {exc}")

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

    plan_result = st.session_state.get("study_plan_result")
    if plan_result:
        parsed_plan = plan_result["parsed"]
        st.subheader(f"Parsed study plan: {plan_result['file_name']}")
        st.metric("Semester columns", parsed_plan["columns"])
        if parsed_plan["courses"]:
            st.dataframe(
                pd.DataFrame(parsed_plan["courses"]),
                use_container_width=True,
                hide_index=True,
            )
        else:
            st.warning("No course codes were found in this study plan.")
        if parsed_plan["review"]:
            with st.expander("Study plan review"):
                for reason in parsed_plan["review"]:
                    st.write(f"- {reason}")
        st.download_button(
            "Download parsed study plan JSON",
            json.dumps(parsed_plan, indent=2),
            file_name=f"{Path(plan_result['file_name']).stem}_parsed.json",
            mime="application/json",
        )

    if not st.session_state.get("processed_files"):
        if not plan_result:
            st.markdown("No files uploaded yet. Add a transcript or study plan PDF/image to get started.")
        return

    tabs = st.tabs(list(st.session_state["processed_files"].keys()))
    for tab, file_name in zip(tabs, st.session_state["processed_files"].keys()):
        with tab:
            result = st.session_state["processed_files"][file_name]
            transcript = result["transcript"]
            course_df = _course_rows(transcript)
            review_details = _review_details(transcript)

            n_courses = sum(len(s.courses) for s in transcript.semesters)
            if n_courses == 0:
                st.error("No courses were read from this file. Upload the transcript, not the exemption form.")
            else:
                codes = [c.code for s in transcript.semesters for c in s.courses
                         if (c.grade or "").strip().upper() not in ("W", "I", "F")]
                rec = match_courses(codes, load_rules("study_plan_parsed"))
                st.warning("PLACEHOLDER RULES: not official exemption policy.")
                st.subheader("Plan matching")
                st.write("Exempted:", [e["fast_code"] for e in rec["exempted"]])
                st.write("Can take:", [m["fast_code"] for m in rec["must_take"]])
                plan_review_rows = _plan_review_rows(transcript, rec["review"])
                if plan_review_rows:
                    st.caption(
                        "These transcript courses did not match a study-plan course or "
                        "an accepted equivalent. They may be extra courses, OCR errors, "
                        "or missing equivalence mappings."
                    )
                    plan_courses = load_rules("study_plan_parsed")["courses"]
                    plan_course_options = list(
                        dict.fromkeys(course["fast_code"] for course in plan_courses)
                    )
                    for review_index, row in enumerate(plan_review_rows):
                        action_id = hashlib.sha256(
                            f"{file_name}\0{row['semester']}\0{row['course']}\0{review_index}".encode("utf-8")
                        ).hexdigest()[:12]
                        with st.container(border=True):
                            st.markdown(
                                f"**{row['semester']} · {row['course']}**"
                                + (f" — {row['title']}" if row["title"] else "")
                            )
                            st.caption(row["reason"])
                            add_column, extra_column = st.columns(2)
                            with add_column:
                                if st.button("Add to plan", key=f"add_plan_{action_id}"):
                                    try:
                                        _add_course_to_study_plan(row["course"], row["title"])
                                    except (OSError, ValueError, KeyError) as exc:
                                        st.error(f"Could not add {row['course']} to the plan: {exc}")
                                    else:
                                        st.rerun()
                            with extra_column:
                                if st.button(
                                    "Mark as extra (remove from review)",
                                    key=f"mark_extra_{action_id}",
                                ):
                                    try:
                                        _mark_course_as_extra(row["course"])
                                    except (OSError, ValueError, KeyError) as exc:
                                        st.error(f"Could not mark {row['course']} as extra: {exc}")
                                    else:
                                        st.rerun()

                            if plan_course_options:
                                with st.form(key=f"equivalence_form_{action_id}"):
                                    target_code = st.selectbox(
                                        "Or match this code to a plan course",
                                        plan_course_options,
                                        key=f"equivalence_target_{action_id}",
                                    )
                                    submitted = st.form_submit_button("Add equivalence")
                                    if submitted:
                                        try:
                                            _add_course_equivalence(row["course"], target_code)
                                        except (OSError, ValueError, KeyError) as exc:
                                            st.error(f"Could not add the equivalence: {exc}")
                                        else:
                                            st.rerun()
                else:
                    st.caption("No unmatched transcript courses.")
            if n_courses == 0:
                st.subheader("Plan matching")
                st.caption("No transcript courses are available to compare with the study plan.")

            course_df = _course_rows(transcript)

            st.subheader(file_name)
            cols = st.columns(4)
            cols[0].metric("Semesters", len(transcript.semesters))
            cols[1].metric("Courses", sum(len(s.courses) for s in transcript.semesters))
            cols[2].metric("Flagged courses", sum(1 for s in transcript.semesters for c in s.courses if c.needs_review))
            finding_count = sum(len(items) for items in review_details.values())
            cols[3].metric("Review findings", finding_count)

            if transcript.semesters:
                for semester in transcript.semesters:
                    with st.container():
                        st.markdown(f"### {semester.label}")
                        summary_cols = st.columns(4)
                        summary_cols[0].metric("Credits attempted", semester.credits_attempted or 0.0)
                        summary_cols[1].metric("Credits earned", semester.credits_earned or 0.0)
                        summary_cols[2].metric("GPA", semester.gpa or 0.0)
                        summary_cols[3].metric("CGPA", semester.cgpa or 0.0)

            # if transcript.footer:
            #     footer = transcript.footer
            #     st.markdown("### Footer")
            #     footer_cols = st.columns(4)
            #     footer_cols[0].metric("CGPA required", footer.cgpa_required or 0.0)
            #     footer_cols[1].metric("CGPA earned", footer.cgpa_earned or 0.0)
            #     footer_cols[2].metric("Credits required", footer.credits_required or 0.0)
            #     footer_cols[3].metric("Credits completed", footer.credits_completed or 0.0)

            st.subheader("Course checks")
            if review_details["courses"]:
                st.dataframe(
                    pd.DataFrame(review_details["courses"]),
                    use_container_width=True,
                    hide_index=True,
                )
            else:
                st.caption(
                    "No course-level validation issues. Plan-matching findings are shown above."
                )

            st.subheader("Semester and transcript checks")
            has_semester_or_transcript_findings = bool(
                review_details["semesters"] or review_details["transcript"]
            )
            if review_details["semesters"]:
                st.dataframe(
                    pd.DataFrame(review_details["semesters"]),
                    use_container_width=True,
                    hide_index=True,
                )
            if review_details["transcript"]:
                st.markdown("**Transcript-level checks**")
                for finding in review_details["transcript"]:
                    st.write(f"- {finding['reason']}")
            if not has_semester_or_transcript_findings:
                st.caption("No semester- or transcript-level validation issues.")

            preview_enabled = st.checkbox("Show OCR page preview", key=f"preview_{file_name}")
            if preview_enabled and result.get("page_ocr"):
                page_numbers = [entry["page"] for entry in result["page_ocr"]]
                preview_page = st.selectbox("Select page", page_numbers, key=f"preview_page_{file_name}")
                st.image(_render_preview(result["page_ocr"], preview_page), width='stretch')

            edited_df = st.data_editor(course_df, use_container_width=True, hide_index=True, key=f"editor_{file_name}")
            if not edited_df.equals(course_df):
                _apply_edited_rows(transcript, edited_df)
                st.session_state["processed_files"][file_name]["transcript"] = transcript
                st.success("Validation re-run after edits.")
                updated_details = _review_details(transcript)
                st.write("Updated course checks:")
                if updated_details["courses"]:
                    st.dataframe(
                        pd.DataFrame(updated_details["courses"]),
                        use_container_width=True,
                        hide_index=True,
                    )
                else:
                    st.caption("No course-level validation issues.")
                if updated_details["semesters"] or updated_details["transcript"]:
                    st.write("Updated semester and transcript checks:")
                    for finding in updated_details["semesters"]:
                        st.write(f"{finding['semester']}: {finding['reason']}")
                    for finding in updated_details["transcript"]:
                        st.write(f"- {finding['reason']}")

            json_payload = transcript.model_dump_json(indent=2)
            csv_payload = edited_df.to_csv(index=False)
            st.download_button("Download corrected JSON", json_payload, file_name=f"{Path(file_name).stem}.json", mime="application/json")
            st.download_button("Download course CSV", csv_payload, file_name=f"{Path(file_name).stem}.csv", mime="text/csv")

            st.caption(f"Render/OCR timings: {result['timings']}")


if __name__ == "__main__":
    main()
