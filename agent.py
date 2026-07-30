#!/usr/bin/env python3
"""
Resume Screening Agent
-----------------------
Takes a job description and a folder of resumes (PDF, DOCX, or TXT),
extracts structured info from each resume, scores each candidate's
relevance to the job description using NLP similarity, and outputs
a ranked shortlist (CSV + JSON) with a plain-English reason for each score.

Usage:
    python agent.py --jd sample_data/job_description.txt \
                     --resumes sample_data/resumes \
                     --out output

    # Optional: add LLM-written reasoning per candidate (needs an API key)
    python agent.py --jd sample_data/job_description.txt \
                     --resumes sample_data/resumes \
                     --out output --use-llm
"""

import argparse
import csv
import json
import os
import re
import sys
import time
import urllib.request
import urllib.error
from dataclasses import dataclass, field, asdict
from pathlib import Path



# ---------------------------------------------------------------------------
# Optional dependencies loaded lazily so the tool still runs (in TF-IDF-only
# mode) even if a user hasn't installed every extra package.
# ---------------------------------------------------------------------------
try:
    import pdfplumber
except ImportError:
    pdfplumber = None

try:
    import pypdf
except ImportError:
    pypdf = None

try:
    import docx  # python-docx
except ImportError:
    docx = None

from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity


# ---------------------------------------------------------------------------
# 1. CONFIG: skill/education keyword banks used for extraction.
#    Edit these lists to fit the roles you're screening for.
# ---------------------------------------------------------------------------
SKILL_KEYWORDS = [
    "python", "java", "javascript", "typescript", "c++", "c#", "sql", "nosql",
    "react", "node.js", "node", "django", "flask", "fastapi", "spring", "vue", "angular",
    "golang", "rust", "ruby", "rails", "php", "laravel", "swift", "kotlin", "flutter",
    "aws", "azure", "gcp", "docker", "kubernetes", "terraform", "ci/cd", "jenkins",
    "machine learning", "deep learning", "nlp", "computer vision", "pytorch",
    "tensorflow", "scikit-learn", "pandas", "numpy", "data analysis",
    "data engineering", "etl", "airflow", "spark", "hadoop", "kafka", "snowflake",
    "bigquery", "redshift", "databricks", "mongodb", "postgresql", "mysql", "redis",
    "excel", "powerpoint", "tableau", "power bi", "salesforce", "sap",
    "project management", "agile", "scrum", "communication", "leadership",
    "git", "rest api", "graphql", "html", "css", "linux", "bash", "devops",
    "recruiting", "hr", "payroll", "onboarding", "compliance",
    "marketing", "seo", "content writing", "copywriting", "social media",
]

EDUCATION_KEYWORDS = [
    "phd", "ph.d", "doctorate", "master", "m.s.", "msc", "mba",
    "bachelor", "b.s.", "bsc", "b.a.", "associate degree",
    "computer science", "engineering", "business administration",
    "data science", "information technology", "economics",
]

DEGREE_LEVEL_RANK = {
    "phd": 4, "ph.d": 4, "doctorate": 4,
    "master": 3, "m.s.": 3, "msc": 3, "mba": 3,
    "bachelor": 2, "b.s.": 2, "bsc": 2, "b.a.": 2,
    "associate degree": 1,
}

EXPERIENCE_PATTERN = re.compile(
    r"(\d+)\+?\s*(?:years|yrs)\s*(?:of)?\s*(?:experience|exp)?", re.IGNORECASE
)


@dataclass
class Candidate:
    file_name: str
    name: str
    raw_text: str = field(repr=False)
    skills: list = field(default_factory=list)
    education: list = field(default_factory=list)
    years_experience: float = 0.0
    similarity_score: float = 0.0
    skill_overlap_score: float = 0.0
    final_score: float = 0.0
    reasoning: str = ""


# ---------------------------------------------------------------------------
# 2. FILE PARSING
# ---------------------------------------------------------------------------
def extract_text(path: Path) -> str:
    """Extract raw text from a PDF, DOCX, or TXT resume."""
    suffix = path.suffix.lower()
    if suffix == ".pdf":
        if pdfplumber is not None:
            text = []
            with pdfplumber.open(path) as pdf:
                for page in pdf.pages:
                    text.append(page.extract_text() or "")
            return "\n".join(text)
        elif pypdf is not None:
            reader = pypdf.PdfReader(str(path))
            return "\n".join(page.extract_text() or "" for page in reader.pages)
        else:
            raise RuntimeError("Neither pdfplumber nor pypdf installed — run: pip install pdfplumber pypdf")
    elif suffix == ".docx":
        if docx is None:
            raise RuntimeError("python-docx not installed — run: pip install python-docx")
        d = docx.Document(str(path))
        return "\n".join(p.text for p in d.paragraphs)
    elif suffix in (".txt", ".md"):
        return path.read_text(encoding="utf-8", errors="ignore")
    else:
        raise ValueError(f"Unsupported file type: {suffix}")


def guess_name(text: str, file_name: str) -> str:

    """Best-effort candidate name guess: first non-empty line, else file name."""
    for line in text.strip().splitlines():
        line = line.strip()
        if line and len(line.split()) <= 5 and not any(ch.isdigit() for ch in line):
            return line
    return Path(file_name).stem.replace("_", " ").replace("-", " ").title()


# ---------------------------------------------------------------------------
# 3. EXTRACTION: skills, education, years of experience
# ---------------------------------------------------------------------------
def extract_skills(text: str) -> list:
    lower = text.lower()
    return sorted({kw for kw in SKILL_KEYWORDS if kw in lower})


def extract_education(text: str) -> list:
    lower = text.lower()
    return sorted({kw for kw in EDUCATION_KEYWORDS if kw in lower})


def extract_years_experience(text: str) -> float:
    matches = EXPERIENCE_PATTERN.findall(text)
    if matches:
        return max(float(m) for m in matches)
    return 0.0


# ---------------------------------------------------------------------------
# 4. SCORING
# ---------------------------------------------------------------------------
def compute_tfidf_similarity(jd_text: str, resume_texts: list) -> list:
    """Cosine similarity between the JD and each resume, via TF-IDF vectors."""
    corpus = [jd_text] + resume_texts
    vectorizer = TfidfVectorizer(stop_words="english", ngram_range=(1, 2))
    matrix = vectorizer.fit_transform(corpus)
    jd_vector = matrix[0:1]
    resume_vectors = matrix[1:]
    sims = cosine_similarity(jd_vector, resume_vectors)[0]
    return sims.tolist()


def compute_skill_overlap(jd_skills: list, candidate_skills: list) -> float:
    if not jd_skills:
        return 0.0
    overlap = set(jd_skills) & set(candidate_skills)
    return len(overlap) / len(jd_skills)


def score_candidates(jd_text: str, candidates: list) -> None:
    jd_skills = extract_skills(jd_text)
    resume_texts = [c.raw_text for c in candidates]
    similarities = compute_tfidf_similarity(jd_text, resume_texts)

    for cand, sim in zip(candidates, similarities):
        cand.similarity_score = round(float(sim), 4)
        cand.skill_overlap_score = round(compute_skill_overlap(jd_skills, cand.skills), 4)
        # Weighted final score: TF-IDF similarity (60%) + skill keyword overlap (40%)
        cand.final_score = round(0.6 * cand.similarity_score + 0.4 * cand.skill_overlap_score, 4)
        cand.reasoning = build_reasoning(jd_skills, cand)


def build_reasoning(jd_skills: list, cand: "Candidate") -> str:
    """Template-based, human-readable explanation of the score (no LLM needed)."""
    matched = sorted(set(jd_skills) & set(cand.skills))
    missing = sorted(set(jd_skills) - set(cand.skills))
    parts = []
    if matched:
        parts.append(f"Matches {len(matched)}/{len(jd_skills)} JD skills: {', '.join(matched)}.")
    else:
        parts.append("No direct keyword overlap with the listed JD skills.")
    if cand.years_experience:
        parts.append(f"States {cand.years_experience:.0f}+ years of experience.")
    if cand.education:
        parts.append(f"Education signals: {', '.join(cand.education)}.")
    if missing:
        parts.append(f"Missing: {', '.join(missing[:5])}{' ...' if len(missing) > 5 else ''}.")
    parts.append(f"Overall text similarity to JD: {cand.similarity_score:.2f}.")
    return " ".join(parts)


def load_env_file():
    """Load environment variables from .env if present."""
    env_path = Path(".env")
    if env_path.exists():
        for line in env_path.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                k, v = line.split("=", 1)
                os.environ.setdefault(k.strip(), v.strip().strip("'\""))


def call_gemini_llm(prompt: str, model: str, api_key: str, max_retries: int = 2) -> str:
    primary = model.replace("models/", "")
    models_to_try = [primary]
    fallbacks = ["gemini-3.1-flash-lite", "gemini-3.5-flash-lite", "gemma-4-26b-a4b-it", "gemini-3.6-flash"]
    for f in fallbacks:
        if f not in models_to_try:
            models_to_try.append(f)

    last_error = None
    for m in models_to_try:
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{m}:generateContent?key={api_key}"
        payload = {
            "contents": [{"parts": [{"text": prompt}]}],
            "generationConfig": {"maxOutputTokens": 150, "temperature": 0.2}
        }
        req = urllib.request.Request(
            url,
            data=json.dumps(payload).encode("utf-8"),
            headers={"Content-Type": "application/json"}
        )
        for attempt in range(max_retries):
            try:
                with urllib.request.urlopen(req, timeout=20) as res:
                    data = json.loads(res.read().decode("utf-8"))
                    text = data["candidates"][0]["content"]["parts"][-1]["text"].strip()
                    if "</thought>" in text:
                        text = text.split("</thought>")[-1].strip()
                    return text
            except urllib.error.HTTPError as e:
                last_error = e
                if e.code == 429:
                    if attempt < max_retries - 1:
                        time.sleep(1.0 * (attempt + 1))
                        continue
                    else:
                        break
                elif e.code == 404:
                    break
                else:
                    raise
            except Exception as e:
                last_error = e
                break

    if last_error:
        raise last_error
    raise RuntimeError("Failed to generate response from Gemini API")


import concurrent.futures

# In-memory resume parsing & reasoning cache
_RESUME_CACHE = {}
_REASONING_CACHE = {}


def get_parsed_resume_cached(path: Path) -> tuple:
    stat = path.stat()
    cache_key = (str(path.resolve()), stat.st_mtime)
    if cache_key in _RESUME_CACHE:
        return _RESUME_CACHE[cache_key]

    text = extract_text(path)
    name = guess_name(text, path.name)
    skills = extract_skills(text)
    education = extract_education(text)
    exp = extract_years_experience(text)

    res = (text, name, skills, education, exp)
    _RESUME_CACHE[cache_key] = res
    return res


# ---------------------------------------------------------------------------
# 5. OPTIONAL: LLM-written reasoning (only runs with --use-llm and an API key)
# ---------------------------------------------------------------------------
def add_llm_reasoning(jd_text: str, candidates: list, model: str = "gemini-3.6-flash") -> None:
    gemini_key = os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY")
    anthropic_key = os.environ.get("ANTHROPIC_API_KEY")

    if not gemini_key and not anthropic_key:
        print("Neither GEMINI_API_KEY nor ANTHROPIC_API_KEY set — skipping LLM reasoning (using template reasoning).")
        return

    use_gemini = bool(gemini_key) or "gemini" in model.lower()

    if use_gemini:
        if not gemini_key:
            print("GEMINI_API_KEY / GOOGLE_API_KEY not set — skipping LLM reasoning.")
            return

        # Separate candidates into cached vs needed
        needed_candidates = []
        for cand in candidates:
            ckey = (hash(jd_text[:1000]), hash(cand.raw_text[:1000]), model)
            if ckey in _REASONING_CACHE:
                cand.reasoning = _REASONING_CACHE[ckey]
            else:
                needed_candidates.append((cand, ckey))

        if not needed_candidates:
            return

        print(f"  Generating reasoning for {len(needed_candidates)} candidate(s) via Gemini ({model}) using parallel workers...")

        def _process_candidate(item):
            cand, ckey = item
            prompt = f"""You are an HR recruiting assistant. Compare this resume to the job description
and write a 2-3 sentence justification for the candidate's fit, focused on
concrete evidence from the resume text (skills, experience, education).
Be honest about gaps.

JOB DESCRIPTION:
{jd_text[:3000]}

RESUME ({cand.name}):
{cand.raw_text[:3000]}

Respond with plain text only, no markdown, 2-3 sentences."""
            try:
                llm_text = call_gemini_llm(prompt, model, gemini_key)
                if llm_text:
                    cand.reasoning = llm_text
                    _REASONING_CACHE[ckey] = llm_text
            except Exception as e:
                print(f"  Gemini call failed for {cand.name}: {e}. Keeping template reasoning.")

        max_workers = min(16, len(needed_candidates))
        with concurrent.futures.ThreadPoolExecutor(max_workers=max_workers) as executor:
            futures = [executor.submit(_process_candidate, item) for item in needed_candidates]
            concurrent.futures.wait(futures)


    else:
        try:
            import anthropic
        except ImportError:
            print("anthropic package not installed — run: pip install anthropic. Skipping LLM reasoning.")
            return

        client = anthropic.Anthropic(api_key=anthropic_key)
        print(f"  Using Anthropic LLM ({model}) ...")
        for cand in candidates:
            prompt = f"""You are an HR recruiting assistant. Compare this resume to the job description
and write a 2-3 sentence justification for the candidate's fit, focused on
concrete evidence from the resume text (skills, experience, education).
Be honest about gaps.

JOB DESCRIPTION:
{jd_text[:3000]}

RESUME ({cand.name}):
{cand.raw_text[:3000]}

Respond with plain text only, no markdown, 2-3 sentences."""
            try:
                response = client.messages.create(
                    model=model,
                    max_tokens=200,
                    messages=[{"role": "user", "content": prompt}],
                )
                llm_text = "".join(
                    block.text for block in response.content if getattr(block, "type", None) == "text"
                ).strip()
                if llm_text:
                    cand.reasoning = llm_text
            except Exception as e:
                print(f"  LLM call failed for {cand.name}: {e}. Keeping template reasoning.")


# ---------------------------------------------------------------------------
# 6. MAIN PIPELINE
# ---------------------------------------------------------------------------
def load_candidates(resume_dir: Path) -> list:
    candidates = []
    supported = (".pdf", ".docx", ".txt", ".md")
    files = sorted(p for p in resume_dir.iterdir() if p.suffix.lower() in supported)
    if not files:
        print(f"No supported resume files found in {resume_dir}")
        return candidates

    for path in files:
        if path.name.lower() == "current_jd.txt":
            continue
        try:
            text, name, skills, education, exp = get_parsed_resume_cached(path)
        except Exception as e:
            print(f"  Skipping {path.name}: {e}")
            continue
        if not text.strip():
            print(f"  Skipping {path.name}: no extractable text")
            continue
        cand = Candidate(
            file_name=path.name,
            name=name,
            raw_text=text,
            skills=skills,
            education=education,
            years_experience=exp
        )
        candidates.append(cand)
    return candidates


def write_outputs(candidates: list, out_dir: Path) -> None:
    out_dir.mkdir(parents=True, exist_ok=True)
    ranked = sorted(candidates, key=lambda c: c.final_score, reverse=True)

    # CSV
    csv_path = out_dir / "ranked_candidates.csv"
    with open(csv_path, "w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow([
            "rank", "name", "file_name", "final_score", "similarity_score",
            "skill_overlap_score", "years_experience", "skills", "education", "reasoning",
        ])
        for i, c in enumerate(ranked, 1):
            writer.writerow([
                i, c.name, c.file_name, c.final_score, c.similarity_score,
                c.skill_overlap_score, c.years_experience,
                "; ".join(c.skills), "; ".join(c.education), c.reasoning,
            ])

    # JSON
    json_path = out_dir / "ranked_candidates.json"
    with open(json_path, "w", encoding="utf-8") as f:
        data = []
        for i, c in enumerate(ranked, 1):
            d = asdict(c)
            d.pop("raw_text")  # don't dump full resume text into the JSON
            d["rank"] = i
            data.append(d)
        json.dump(data, f, indent=2)

    print(f"\nWrote {csv_path}")
    print(f"Wrote {json_path}")


def main():
    load_env_file()
    parser = argparse.ArgumentParser(description="Resume Screening Agent")
    parser.add_argument("--jd", required=True, help="Path to job description text file")
    parser.add_argument("--resumes", required=True, help="Folder of resumes (PDF/DOCX/TXT)")
    parser.add_argument("--out", default="output", help="Output folder for ranked results")
    parser.add_argument("--use-llm", action="store_true",
                         help="Use LLM (Gemini / Claude) to write per-candidate reasoning")
    parser.add_argument("--model", default="gemini-3.6-flash", help="Model name for --use-llm (default: gemini-3.6-flash)")
    args = parser.parse_args()


    jd_path = Path(args.jd)
    resume_dir = Path(args.resumes)
    out_dir = Path(args.out)

    if not jd_path.exists():
        sys.exit(f"Job description not found: {jd_path}")
    if not resume_dir.exists() or not resume_dir.is_dir():
        sys.exit(f"Resume folder not found: {resume_dir}")

    jd_text = jd_path.read_text(encoding="utf-8", errors="ignore")

    print(f"Loading resumes from {resume_dir} ...")
    candidates = load_candidates(resume_dir)
    if not candidates:
        sys.exit("No valid resumes parsed. Exiting.")

    print(f"\nScoring {len(candidates)} candidate(s) against the job description ...")
    score_candidates(jd_text, candidates)

    if args.use_llm:
        print("\nGenerating LLM reasoning (this calls the Anthropic API per candidate) ...")
        add_llm_reasoning(jd_text, candidates, model=args.model)

    write_outputs(candidates, out_dir)

    ranked = sorted(candidates, key=lambda c: c.final_score, reverse=True)
    print("\n=== SHORTLIST ===")
    for i, c in enumerate(ranked, 1):
        print(f"{i}. {c.name:30s} score={c.final_score:.3f}  ({c.file_name})")


if __name__ == "__main__":
    main()
