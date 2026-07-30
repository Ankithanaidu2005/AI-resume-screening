#!/usr/bin/env python3
"""
Flask Web Application for Resume Screening Agent
Provides a web GUI for ranking resumes against job descriptions with Gemini AI.
"""

import os
import json
from pathlib import Path
from flask import Flask, render_template, request, jsonify, send_from_directory
from werkzeug.utils import secure_filename

# Import screening functions from agent.py
import agent

app = Flask(__name__, template_folder="templates", static_folder="static")

BASE_DIR = Path(__file__).parent.resolve()
SAMPLE_DATA_DIR = BASE_DIR / "sample_data"
SAMPLE_RESUMES_DIR = SAMPLE_DATA_DIR / "resumes"
SAMPLE_JD_PATH = SAMPLE_DATA_DIR / "job_description.txt"
UPLOADS_DIR = BASE_DIR / "uploads"
OUTPUT_DIR = BASE_DIR / "output"

UPLOADS_DIR.mkdir(exist_ok=True)
OUTPUT_DIR.mkdir(exist_ok=True)

# Ensure env file is loaded
agent.load_env_file()


def format_size(size_in_bytes: int) -> str:
    """Format byte sizes into human readable strings."""
    if size_in_bytes < 1024:
        return f"{size_in_bytes} B"
    elif size_in_bytes < 1024 * 1024:
        return f"{size_in_bytes / 1024:.1f} KB"
    else:
        return f"{size_in_bytes / (1024 * 1024):.1f} MB"


@app.route("/")
def index():
    return render_template("index.html")


@app.route("/api/config", methods=["GET"])
def get_config():
    gemini_key = os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY")
    anthropic_key = os.environ.get("ANTHROPIC_API_KEY")
    has_llm_key = bool(gemini_key or anthropic_key)
    return jsonify({
        "has_llm_key": has_llm_key,
        "default_model": "gemini-3.6-flash",
        "has_gemini": bool(gemini_key),
        "has_anthropic": bool(anthropic_key)
    })


@app.route("/api/jd", methods=["GET", "POST"])
def manage_jd():
    if request.method == "POST":
        data = request.get_json() or {}
        text = data.get("text", "").strip()
        if text:
            custom_jd_file = UPLOADS_DIR / "current_jd.txt"
            custom_jd_file.write_text(text, encoding="utf-8")
            extracted_skills = agent.extract_skills(text)
            return jsonify({
                "status": "success",
                "message": "Job description updated",
                "extracted_skills": extracted_skills
            })
        return jsonify({"status": "error", "message": "Job description cannot be empty"}), 400

    # GET
    custom_jd_file = UPLOADS_DIR / "current_jd.txt"
    if custom_jd_file.exists():
        jd_text = custom_jd_file.read_text(encoding="utf-8", errors="ignore")
    elif SAMPLE_JD_PATH.exists():
        jd_text = SAMPLE_JD_PATH.read_text(encoding="utf-8", errors="ignore")
    else:
        jd_text = "Backend Software Engineer position..."
    return jsonify({
        "text": jd_text,
        "extracted_skills": agent.extract_skills(jd_text)
    })


@app.route("/api/resumes", methods=["GET"])
def list_resumes():
    source = request.args.get("source", "all")
    resumes = []
    seen_names = set()

    # Sample resumes
    if source in ("all", "sample") and SAMPLE_RESUMES_DIR.exists():
        for p in sorted(SAMPLE_RESUMES_DIR.glob("*.*")):
            if p.suffix.lower() in (".pdf", ".docx", ".txt", ".md"):
                resumes.append({
                    "name": p.name,
                    "type": "sample",
                    "size": p.stat().st_size,
                    "formatted_size": format_size(p.stat().st_size)
                })
                seen_names.add(p.name)

    # Uploaded resumes
    if source in ("all", "uploaded") and UPLOADS_DIR.exists():
        for p in sorted(UPLOADS_DIR.glob("*.*")):
            if p.name.lower() != "current_jd.txt" and p.suffix.lower() in (".pdf", ".docx", ".txt", ".md"):
                resumes.append({
                    "name": p.name,
                    "type": "uploaded",
                    "size": p.stat().st_size,
                    "formatted_size": format_size(p.stat().st_size)
                })

    return jsonify({"resumes": resumes, "total": len(resumes)})


@app.route("/api/upload", methods=["POST"])
def upload_resumes():
    if "files" not in request.files:
        return jsonify({"status": "error", "message": "No files uploaded"}), 400

    uploaded_files = request.files.getlist("files")
    saved = []
    for file in uploaded_files:
        if file.filename:
            filename = secure_filename(file.filename)
            target = UPLOADS_DIR / filename
            file.save(target)
            saved.append(filename)

    # Return full current resume list
    all_resumes_res = list_resumes().get_json()
    return jsonify({
        "status": "success",
        "count": len(saved),
        "files": saved,
        "resumes": all_resumes_res.get("resumes", []),
        "total": all_resumes_res.get("total", 0)
    })


@app.route("/api/resumes/<filename>", methods=["DELETE"])
def delete_resume(filename):
    safe_name = secure_filename(filename)
    target = UPLOADS_DIR / safe_name
    if target.exists() and target.is_file() and safe_name.lower() != "current_jd.txt":
        try:
            target.unlink()
            all_resumes_res = list_resumes().get_json()
            return jsonify({
                "status": "success",
                "message": f"Deleted {safe_name}",
                "resumes": all_resumes_res.get("resumes", []),
                "total": all_resumes_res.get("total", 0)
            })
        except Exception as e:
            return jsonify({"status": "error", "message": str(e)}), 500
    return jsonify({"status": "error", "message": "Uploaded file not found"}), 404


@app.route("/api/screen", methods=["POST"])
def run_screening():
    data = request.get_json() or {}
    use_llm = data.get("use_llm", True)
    model = data.get("model", "gemini-3.6-flash")
    jd_text = data.get("jd_text", "").strip()
    source = data.get("source", "all")  # sample, uploaded, or all

    if not jd_text:
        custom_jd_file = UPLOADS_DIR / "current_jd.txt"
        if custom_jd_file.exists():
            jd_text = custom_jd_file.read_text(encoding="utf-8", errors="ignore")
        elif SAMPLE_JD_PATH.exists():
            jd_text = SAMPLE_JD_PATH.read_text(encoding="utf-8", errors="ignore")

    # Load candidates according to source selection
    candidates = []
    seen_files = set()

    # 1. Sample resumes
    if source in ("sample", "all") and SAMPLE_RESUMES_DIR.exists():
        sample_cands = agent.load_candidates(SAMPLE_RESUMES_DIR)
        for c in sample_cands:
            c.file_type = "sample"
            candidates.append(c)
            seen_files.add(c.file_name)

    # 2. Uploaded resumes
    if source in ("uploaded", "all") and UPLOADS_DIR.exists():
        uploaded_cands = agent.load_candidates(UPLOADS_DIR)
        for c in uploaded_cands:
            if c.file_name.lower() == "current_jd.txt":
                continue
            c.file_type = "uploaded"
            if c.file_name in seen_files:
                c.file_name = f"uploaded_{c.file_name}"
            candidates.append(c)

    if not candidates:
        return jsonify({"status": "error", "message": "No valid resumes found to score"}), 400

    # Score all candidates against active job description
    agent.score_candidates(jd_text, candidates)

    if use_llm:
        agent.add_llm_reasoning(jd_text, candidates, model=model)

    # Write output files (CSV and JSON) containing all ranked candidates
    agent.write_outputs(candidates, OUTPUT_DIR)

    # Format JSON response and compute counts
    ranked = sorted(candidates, key=lambda c: c.final_score, reverse=True)
    results = []
    strong_count = 0
    moderate_count = 0
    low_count = 0

    for idx, c in enumerate(ranked, 1):
        if c.final_score >= 0.35:
            strong_count += 1
        elif c.final_score >= 0.20:
            moderate_count += 1
        else:
            low_count += 1

        results.append({
            "rank": idx,
            "name": c.name,
            "file_name": c.file_name,
            "file_type": getattr(c, "file_type", "uploaded" if c.file_name.startswith("uploaded_") else "sample"),
            "final_score": c.final_score,
            "similarity_score": c.similarity_score,
            "skill_overlap_score": c.skill_overlap_score,
            "years_experience": c.years_experience,
            "skills": c.skills,
            "education": c.education,
            "reasoning": c.reasoning,
            "raw_text": c.raw_text[:2500]
        })

    return jsonify({
        "status": "success",
        "total": len(results),
        "strong_count": strong_count,
        "moderate_count": moderate_count,
        "low_count": low_count,
        "jd_skills": agent.extract_skills(jd_text),
        "candidates": results
    })


@app.route("/api/download/<filename>", methods=["GET"])
def download_output(filename):
    if filename in ("ranked_candidates.csv", "ranked_candidates.json"):
        return send_from_directory(OUTPUT_DIR, filename, as_attachment=True)
    return jsonify({"error": "File not found"}), 404


if __name__ == "__main__":
    app.run(host="127.0.0.1", port=5000, debug=True)
