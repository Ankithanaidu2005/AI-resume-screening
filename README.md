# Resume Screening Agent

A command-line agent that ranks a folder of resumes against a job description.
It parses PDF/DOCX/TXT resumes, extracts skills/education/experience, scores
each candidate with NLP similarity, and outputs a ranked shortlist (CSV + JSON)
with a plain-English reason for each score.

**One-sentence job:** *takes a job description + a folder of resumes, and
produces a ranked, scored shortlist with reasoning.*

---

## 1. Install

Requires Python 3.9+.

```bash
git clone <your-repo-url>
cd resume-screener
python3 -m venv venv
source venv/bin/activate        # Windows: venv\Scripts\activate
pip install -r requirements.txt
```

## 2. Configure your API key (optional)

The agent works out of the box with **no API key**, using TF-IDF text
similarity + keyword extraction. If you want an LLM to also write the
per-candidate reasoning (instead of the built-in template), set your
Anthropic API key:

```bash
cp .env.example .env
# edit .env and paste your key, then:
export ANTHROPIC_API_KEY=your-api-key-here
```

## 3. Run it

```bash
# Basic run (no API key needed)
python agent.py --jd sample_data/job_description.txt \
                 --resumes sample_data/resumes \
                 --out output

# With LLM-written reasoning per candidate (needs ANTHROPIC_API_KEY)
python agent.py --jd sample_data/job_description.txt \
                 --resumes sample_data/resumes \
                 --out output --use-llm
```

This ships with a sample job description (`sample_data/job_description.txt`,
a Backend Software Engineer role) and 11 sample resumes
(`sample_data/resumes/`) with a realistic spread of fit — strong backend
matches, adjacent roles (data science, DevOps), and clearly unrelated roles
(marketing, HR, project management) — so you can see the ranking work
end to end immediately.

### Use your own data

```bash
python agent.py --jd path/to/your_jd.txt --resumes path/to/your_resumes_folder --out output
```

Resumes can be `.pdf`, `.docx`, or `.txt`. The job description must be a
plain text file.

## 4. Output

Running the agent creates two files in `output/`:

- `ranked_candidates.csv` — rank, name, scores, extracted skills/education,
  years of experience, and reasoning, one row per candidate
- `ranked_candidates.json` — same data as structured JSON

It also prints a shortlist straight to the terminal.

---

## How it works (pipeline)

```
JD + resume folder
   -> extract_text()        parse PDF/DOCX/TXT into raw text
   -> extract_skills() / extract_education() / extract_years_experience()
   -> compute_tfidf_similarity()   TF-IDF cosine similarity, JD vs each resume
   -> compute_skill_overlap()      % of JD skill keywords found in resume
   -> final_score = 0.6 * similarity + 0.4 * skill_overlap
   -> build_reasoning()            template explanation (or --use-llm for
                                    an LLM-written explanation)
   -> write_outputs()              ranked_candidates.csv / .json
```

See `SCORING_METHOD.md` for the reasoning behind this approach and its
tradeoffs.

## Design choices & limitations

- **NLP similarity method:** TF-IDF + cosine similarity, not embeddings.
  This keeps the agent dependency-light and runnable fully offline/free —
  no model download, no API call required for the core scoring. The
  tradeoff is it's a bag-of-words method: it won't catch synonyms it
  hasn't seen (e.g. "k8s" vs "Kubernetes") unless they're both present in
  the text, and it doesn't understand semantic meaning the way a proper
  embedding model would.
- **Skill/education extraction is keyword-based**, matched against an
  editable list in `agent.py` (`SKILL_KEYWORDS`, `EDUCATION_KEYWORDS`).
  This is simple, transparent, and fast, but it means skills not on the
  list won't be picked up. Fix: this list should be tailored per role,
  or replaced with an LLM-based extractor for higher recall.
- **Years of experience** is extracted via a regex looking for patterns
  like "5 years of experience." Resumes that state experience differently
  (e.g. just listing job date ranges without a summary line) may return 0.
  With more time, this should be computed by parsing each job's start/end
  dates and summing durations.
- **LLM reasoning is optional** (`--use-llm`), not required for scoring —
  the ranking itself is deterministic and reproducible without any API
  key. The LLM is only used to make the explanation read more naturally.
- **PDF text extraction** (`pdfplumber`) works well for text-based PDFs but
  not for scanned/image-only resumes; those would need OCR, which is out
  of scope here.
- Tested with 11 sample resumes; the pipeline has no hard cap on resume
  count beyond what your machine's memory can hold in one TF-IDF matrix.

## What I'd improve with more time

- Swap/augment TF-IDF with sentence-embedding similarity (e.g. a small
  sentence-transformers model) for better semantic matching.
- Parse structured date ranges to compute real years-of-experience per
  candidate instead of regex-matching a stated number.
- Add a small synonym map (e.g. "JS" -> "javascript", "k8s" -> "kubernetes")
  to reduce keyword-matching misses.
- Add unit tests for the extraction and scoring functions.
- Add a minimal web UI (e.g. Streamlit) as an optional front end.
