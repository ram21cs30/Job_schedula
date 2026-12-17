import pytest
from fastapi.testclient import TestClient

from app.database.session import get_engine, init_db, make_engine
from app.main import app


@pytest.fixture
def client():
    """API wired to a temporary in-memory database. Your real data/app.db is not used."""
    engine = make_engine("sqlite://")
    init_db(engine)
    app.dependency_overrides[get_engine] = lambda: engine
    yield TestClient(app)  # no 'with', so startup (real DB) does not run
    app.dependency_overrides.clear()


BODY = {"company": "Acme", "title": "React Developer", "location": "Pune", "skills": "React, CSS"}


def test_create_and_get(client):
    created = client.post("/api/jobs", json=BODY)
    assert created.status_code == 201
    job = created.json()["job"]
    assert job["skills"] == ["React", "CSS"] and job["source"] == "Manual"
    fetched = client.get(f"/api/jobs/{job['id']}")
    assert fetched.status_code == 200 and fetched.json()["company"] == "Acme"


def test_create_rejects_bad_input_with_422(client):
    assert client.post("/api/jobs", json={"company": "Acme"}).status_code == 422
    assert client.post("/api/jobs", json={**BODY, "application_link": "nope"}).status_code == 422


def test_duplicate_is_reported(client):
    client.post("/api/jobs", json=BODY)
    second = client.post("/api/jobs", json=BODY).json()
    assert len(second["possible_duplicates"]) == 1


def test_list_and_filter(client):
    client.post("/api/jobs", json=BODY)
    client.post("/api/jobs", json={"company": "Beta", "title": "Java Developer", "location": "Delhi"})
    assert len(client.get("/api/jobs").json()) == 2
    assert len(client.get("/api/jobs", params={"company": "beta"}).json()) == 1
    assert len(client.get("/api/jobs", params={"location": "pune"}).json()) == 1
    assert client.get("/api/jobs", params={"status": "banana"}).status_code == 422


def test_get_missing_job_is_404(client):
    assert client.get("/api/jobs/999").status_code == 404


def test_edit(client):
    job_id = client.post("/api/jobs", json=BODY).json()["job"]["id"]
    response = client.patch(f"/api/jobs/{job_id}", json={"location": "Delhi", "salary": "12 LPA"})
    assert response.status_code == 200
    assert response.json()["location"] == "Delhi" and response.json()["title"] == "React Developer"


def test_edit_bad_value_is_422_and_unchanged(client):
    job_id = client.post("/api/jobs", json=BODY).json()["job"]["id"]
    assert client.patch(f"/api/jobs/{job_id}", json={"recruiter_email": "bad"}).status_code == 422
    assert client.get(f"/api/jobs/{job_id}").json()["recruiter_email"] is None


def test_edit_missing_job_is_404(client):
    assert client.patch("/api/jobs/999", json={"title": "X"}).status_code == 404


def test_status_change(client):
    job_id = client.post("/api/jobs", json=BODY).json()["job"]["id"]
    ok = client.patch(f"/api/jobs/{job_id}/status", json={"status": "reviewed"})
    assert ok.json()["status"] == "reviewed"
    assert client.patch(f"/api/jobs/{job_id}/status", json={"status": "banana"}).status_code == 422


def test_delete_flow(client):
    job_id = client.post("/api/jobs", json=BODY).json()["job"]["id"]
    assert client.delete(f"/api/jobs/{job_id}").status_code == 400  # no confirm
    assert client.get(f"/api/jobs/{job_id}").status_code == 200
    assert client.delete(f"/api/jobs/{job_id}", params={"confirm": "true"}).status_code == 200
    assert client.get(f"/api/jobs/{job_id}").status_code == 404


def test_posted_job_cannot_be_deleted(client):
    job_id = client.post("/api/jobs", json=BODY).json()["job"]["id"]
    client.patch(f"/api/jobs/{job_id}/status", json={"status": "posted"})
    assert client.delete(f"/api/jobs/{job_id}", params={"confirm": "true"}).status_code == 409


def test_csv_upload(client):
    csv_bytes = b"company,title\nAcme,Dev\nBeta,QA\n,Bad\n"
    response = client.post("/api/jobs/import-csv", files={"file": ("jobs.csv", csv_bytes, "text/csv")})
    body = response.json()
    assert response.status_code == 200
    assert body["created"] == 2 and len(body["errors"]) == 1


def test_csv_upload_wrong_columns(client):
    response = client.post("/api/jobs/import-csv", files={"file": ("x.csv", b"a,b\n1,2\n", "text/csv")})
    assert response.status_code == 422
