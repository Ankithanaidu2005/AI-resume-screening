"""
Automated Test Suite for AI Resume Screening Project.

These tests verify:
1. Project files availability (app.py, agent.py, requirements.txt, etc.).
2. Safe import of core application modules (agent, app).
3. Basic resume parsing and scoring logic without external APIs.
4. Flask web application routes using Flask's test client.

Run tests using command:
    pytest
"""

import sys
from pathlib import Path
import pytest

# Ensure the root directory of the project is in Python's search path
ROOT_DIR = Path(__file__).parent.parent.resolve()
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))


# ---------------------------------------------------------------------------
# 1. Project Files Verification
# ---------------------------------------------------------------------------
def test_project_files_exist():
    """Verify that essential project files and folders are present."""
    required_files = [
        "app.py",
        "agent.py",
        "requirements.txt",
        "README.md",
        "templates/index.html",
        "sample_data/job_description.txt",
    ]
    for rel_path in required_files:
        path = ROOT_DIR / rel_path
        assert path.exists(), f"Required project file missing: {rel_path}"


# ---------------------------------------------------------------------------
# 2. Core Application Import Verification
# ---------------------------------------------------------------------------
def test_agent_import_safely():
    """Safely verify that agent module imports without throwing errors."""
    try:
        import agent
        assert hasattr(agent, "extract_skills"), "agent module missing extract_skills function"
        assert hasattr(agent, "score_candidates"), "agent module missing score_candidates function"
    except Exception as err:
        pytest.fail(f"Failed to import agent module safely: {err}")


def test_flask_app_import_safely():
    """Safely verify that app module imports without throwing errors."""
    try:
        import app
        assert hasattr(app, "app"), "app module missing Flask application object 'app'"
    except Exception as err:
        pytest.fail(f"Failed to import app module safely: {err}")


# ---------------------------------------------------------------------------
# 3. Basic Business Logic Verification (Offline, No External APIs)
# ---------------------------------------------------------------------------
def test_extract_skills():
    """Verify skill keyword extraction from text."""
    import agent
    sample_text = "Experienced software engineer proficient in Python, Flask, SQL, and Docker."
    extracted = agent.extract_skills(sample_text)
    assert "python" in extracted
    assert "flask" in extracted
    assert "sql" in extracted
    assert "docker" in extracted


def test_extract_education():
    """Verify education degree keyword extraction from text."""
    import agent
    sample_text = "Graduated with a Bachelor degree in Computer Science."
    extracted = agent.extract_education(sample_text)
    assert "bachelor" in extracted
    assert "computer science" in extracted


def test_extract_years_experience():
    """Verify regex pattern extraction for years of experience."""
    import agent
    sample_text = "5+ years of experience building web applications."
    years = agent.extract_years_experience(sample_text)
    assert years == 5.0


def test_candidate_scoring_offline():
    """Verify offline TF-IDF scoring and ranking without external API calls."""
    import agent
    jd_text = "Looking for a Python software developer with SQL database experience."
    
    cand1 = agent.Candidate(
        file_name="alice_resume.txt",
        name="Alice",
        raw_text="Experienced Python software developer working with SQL databases and Flask.",
        skills=["python", "sql", "flask"]
    )
    cand2 = agent.Candidate(
        file_name="bob_resume.txt",
        name="Bob",
        raw_text="Graphic designer skilled in Adobe Photoshop and Illustrator.",
        skills=["photoshop"]
    )
    
    candidates = [cand1, cand2]
    agent.score_candidates(jd_text, candidates)
    
    # Alice matches the job description better than Bob
    assert cand1.final_score > cand2.final_score
    assert cand1.similarity_score > 0.0
    assert cand1.reasoning != ""


def test_build_reasoning_template():
    """Verify template-based plain English reasoning generator."""
    import agent
    jd_skills = ["python", "sql"]
    cand = agent.Candidate(
        file_name="candidate.txt",
        name="Charlie",
        raw_text="Python developer",
        skills=["python"],
        years_experience=3.0,
        similarity_score=0.85
    )
    reasoning = agent.build_reasoning(jd_skills, cand)
    assert "Matches 1/2 JD skills" in reasoning
    assert "python" in reasoning
    assert "3+ years of experience" in reasoning


# ---------------------------------------------------------------------------
# 4. Flask Web Application Route Tests
# ---------------------------------------------------------------------------
@pytest.fixture
def client():
    """Fixture to provide a Flask test client in testing mode."""
    import app
    app.app.config["TESTING"] = True
    with app.app.test_client() as test_client:
        yield test_client


def test_index_route(client):
    """Test that the home page (/) responds with status code 200."""
    response = client.get("/")
    assert response.status_code == 200


def test_api_config_route(client):
    """Test that /api/config returns expected JSON settings."""
    response = client.get("/api/config")
    assert response.status_code == 200
    data = response.get_json()
    assert "has_llm_key" in data
    assert "default_model" in data


def test_api_jd_route(client):
    """Test that /api/jd returns the current job description and extracted skills."""
    response = client.get("/api/jd")
    assert response.status_code == 200
    data = response.get_json()
    assert "text" in data
    assert "extracted_skills" in data


def test_api_resumes_route(client):
    """Test that /api/resumes returns candidate list structure."""
    response = client.get("/api/resumes")
    assert response.status_code == 200
    data = response.get_json()
    assert "resumes" in data
    assert "total" in data
