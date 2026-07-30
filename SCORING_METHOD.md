# Scoring Method & Tradeoffs

## How the score is computed

Each resume gets a `final_score` between 0 and 1:

```
final_score = 0.6 * similarity_score + 0.4 * skill_overlap_score
```

- **`similarity_score`** — cosine similarity between the TF-IDF vector of
  the full job description and the TF-IDF vector of the full resume text
  (using unigrams + bigrams, English stopwords removed). This captures
  overall textual/topical closeness between the resume and the JD, not
  just keyword hits.
- **`skill_overlap_score`** — the fraction of skill keywords found in the
  job description (from a fixed keyword bank, e.g. "python", "aws",
  "docker") that are also found in the resume text. This is a more
  precise, interpretable signal than raw similarity, since it's an
  explicit checklist.

The two are blended so a resume can't score high purely by generic
similarity (e.g. reusing a lot of the JD's phrasing) without actually
containing relevant skills, and can't score high purely on keyword
stuffing without also being topically relevant.

## Why TF-IDF instead of embeddings / an LLM call

- **No API key or model download required** to run the core ranking —
  it works fully offline, which makes setup foolproof for reviewers.
- **Deterministic and reproducible** — the same inputs always produce the
  same ranking, which matters for something as consequential as resume
  screening.
- **Fast** — scores 11 resumes in well under a second; scales to
  hundreds of resumes without needing batched API calls.
- **Tradeoff:** TF-IDF is a bag-of-words method. It won't recognize that
  "led a team of 5 engineers" and "management experience" are related
  ideas unless the words overlap. An embedding-based approach (e.g.
  sentence-transformers or an LLM-based scorer) would catch more of that
  semantic similarity, at the cost of needing a model download or an API
  key/cost per resume, and losing full determinism if the LLM path is
  used.

## Why keyword-based skill extraction

The skill/education keyword lists in `agent.py` are simple, fast, and
fully transparent — a reviewer can see exactly why a candidate did or
didn't get credit for a skill. The obvious limitation is recall: a skill
phrased in a way that's not in the list won't be picked up (e.g. "AWS
Lambda" is not literally in the list, only "aws" is, so it'd still match
"aws" but not get separate credit for the specific service). This is a
reasonable v1 given the 24-hour scope; an LLM-based extractor would
generalize better but adds cost, latency, and (if not carefully
prompted) some nondeterminism to a step that's currently free and stable.

## Why the LLM reasoning step is optional

The ranking/scoring is fully deterministic and doesn't depend on any
LLM call — this was a deliberate choice so the "working end-to-end"
core of the agent doesn't have a hard dependency on an API key. The
`--use-llm` flag layers a nicer, more natural-language explanation of
each score on top, using the Anthropic API, for teams that want that
polish and are fine with the added cost/latency and the fact that LLM
output is not perfectly reproducible run to run.

## What I'd improve with more time

- Replace/augment TF-IDF with a small embedding model for semantic
  similarity.
- Extract years of experience from actual date ranges in the resume
  rather than a regex on stated "X years" phrases.
- Add a synonym/alias map for skill matching (e.g. "k8s" -> kubernetes).
- Weight recent experience more heavily than older experience.
- Add automated tests around the extraction and scoring functions.
