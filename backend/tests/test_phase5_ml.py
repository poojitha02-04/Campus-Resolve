import json
import os
import warnings

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event
from sqlalchemy.orm import sessionmaker

from app.auth import get_password_hash
from app.database import Base, get_db
from app.main import app
from app.ml.datasets import TARGET_CATEGORIES, TARGET_PRIORITIES
from app.ml.train import REPORT_PATH, train_and_evaluate_task
from app.models import Department, User
from app.nlp import (
    CATEGORY_MODEL_PATH,
    CATEGORY_VECTORIZER_PATH,
    PRIORITY_MODEL_PATH,
    PRIORITY_VECTORIZER_PATH,
    load_models,
    predict_category_details,
    predict_priority_details,
    preprocess_text,
)


@pytest.fixture()
def ml_client(tmp_path):
    db_file = tmp_path / "test_phase5.db"
    engine = create_engine(f"sqlite:///{db_file}", connect_args={"check_same_thread": False})

    @event.listens_for(engine, "connect")
    def set_pragma(dbapi_conn, _):
        cur = dbapi_conn.cursor()
        cur.execute("PRAGMA foreign_keys=ON")
        cur.close()

    TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    Base.metadata.create_all(bind=engine)

    db = TestingSessionLocal()
    db.add_all([
        Department(id=1, name="Hostel Management", code="HSTL", handles_category="Hostel", deadline_hours=48),
        Department(id=2, name="Maintenance Team", code="MAINT", handles_category="Infrastructure", deadline_hours=168),
        Department(id=3, name="Academic Administration", code="ACAD", handles_category="Academics", deadline_hours=120),
        Department(id=4, name="Transport Management", code="TRANS", handles_category="Transport", deadline_hours=72),
        Department(id=5, name="Administration Office", code="ADMIN", handles_category="Other", deadline_hours=72),
    ])
    db.flush()
    db.add(
        User(
            id=1001, name="ML Student", email="mlstudent@uni.edu", admission_number="2024ML01",
            hashed_password=get_password_hash("Password1"), role="student", is_active=True,
        )
    )
    db.commit()
    db.close()

    def override_get_db():
        s = TestingSessionLocal()
        try:
            yield s
        finally:
            s.close()

    app.dependency_overrides[get_db] = override_get_db
    with TestClient(app) as client:
        yield client
    app.dependency_overrides.clear()
    engine.dispose()


def test_models_load_without_version_warning_and_predict_consistently():
    for path in (
        CATEGORY_MODEL_PATH,
        CATEGORY_VECTORIZER_PATH,
        PRIORITY_MODEL_PATH,
        PRIORITY_VECTORIZER_PATH,
        REPORT_PATH,
    ):
        assert os.path.exists(path)

    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        load_models()
        sklearn_warnings = [w for w in caught if "InconsistentVersionWarning" in str(w.category.__name__)]
        assert sklearn_warnings == []

    sample = "Hostel room water pipe leaking and ceiling fan sparking"
    first = predict_category_details(sample)
    load_models()
    second = predict_category_details(sample)
    assert first == second


def test_six_category_predictions():
    samples = {
        "Hostel": "No hot water supply and broken lock in boys hostel room 205",
        "Infrastructure": "Classroom projector broken and AC not cooling in seminar hall",
        "Academics": "Internal exam marks not updated and syllabus incomplete for semester",
        "Transport": "College bus route 4 arrives late and driver drives rashly",
        "Canteen": "Stale food with insects served in campus canteen and dirty water cooler",
        "Other": "Bonafide certificate delayed at admin office and duplicate fee receipt issue",
    }
    for expected_cat, text in samples.items():
        res = predict_category_details(text)
        assert res["predicted_category"] in TARGET_CATEGORIES
        assert res["predicted_category"] == expected_cat, f"Expected {expected_cat}, got {res} for '{text}'"
        assert 0.0 < res["confidence"] <= 1.0


def test_priority_predictions_and_explainability():
    high = predict_priority_details("Students hospitalized after spoiled food and electrical fire spark in hostel")
    med = predict_priority_details("College bus arrives thirty minutes late and classroom projector flickers")
    low = predict_priority_details("Suggestion to add herbal tea and plant shade trees near parking")

    assert high["predicted_priority"] == "High"
    assert med["predicted_priority"] == "Medium"
    assert low["predicted_priority"] == "Low"
    assert all(r["predicted_priority"] in TARGET_PRIORITIES for r in (high, med, low))
    assert isinstance(high["top_factors"], list)


def test_invalid_empty_and_low_confidence_fallbacks():
    for bad in (None, "", "   ", "123456789", "!!!???", "zxqjvkwp mnbvcxz"):
        cat_res = predict_category_details(bad)
        pri_res = predict_priority_details(bad)
        assert cat_res["predicted_category"] == "Other"
        assert cat_res["low_confidence"] is True
        assert cat_res["used_fallback"] is True
        assert pri_res["predicted_priority"] == "Medium"
        assert pri_res["used_fallback"] is True

    assert preprocess_text("Check https://evil.test user@uni.edu Room 101!!") == "check room 101"


def test_insufficient_training_data_handled_gracefully():
    res = train_and_evaluate_task(
        "tiny_task",
        ["hostel water issue", "bus late"],
        ["Hostel", "Transport"],
        ["g1", "g2"],
        TARGET_CATEGORIES,
    )
    assert res["status"] == "insufficient_data"
    assert res["selected_algorithm"] is None


def test_evaluation_report_integrity():
    with open(REPORT_PATH, encoding="utf-8") as f:
        report = json.load(f)
    for key in ("category_classification", "priority_prediction"):
        sec = report[key]
        assert sec["status"] == "trained"
        assert sec["selected_algorithm"] in sec["candidate_comparison"]
        m = sec["selected_metrics"]
        assert 0.0 <= m["accuracy"] <= 1.0
        assert 0.0 <= m["f1_macro"] <= 1.0
        assert len(m["confusion_matrix"]) == len(m["confusion_matrix_labels"])


def test_fastapi_ml_integration_and_human_override(ml_client):
    tok = ml_client.post(
        "/api/users/student/login",
        json={"email": "mlstudent@uni.edu", "password": "Password1"},
    ).json()["access_token"]

    # Predict endpoint with real text and unusual text
    r_pred = ml_client.get(
        "/api/complaints/predict-category",
        params={"text": "Canteen food hygiene issue and stale snacks at cafeteria"},
        headers={"Authorization": f"Bearer {tok}"},
    )
    assert r_pred.status_code == 200
    body = r_pred.json()
    assert body["predicted_category"] == "Canteen"
    assert body["predicted_priority"] in TARGET_PRIORITIES

    r_odd = ml_client.get(
        "/api/complaints/predict-category",
        params={"text": "???"},
        headers={"Authorization": f"Bearer {tok}"},
    )
    assert r_odd.status_code == 200
    assert r_odd.json()["predicted_category"] == "Other"
    assert r_odd.json()["category_low_confidence"] is True

    # Auto-categorized submission (category & priority omitted)
    r_auto = ml_client.post(
        "/api/complaints/json",
        headers={"Authorization": f"Bearer {tok}"},
        json={
            "title": "College bus route delay",
            "description": "Morning shuttle bus route 5 is delayed every day by 35 minutes.",
        },
    )
    assert r_auto.status_code == 200
    auto_data = r_auto.json()
    assert auto_data["predicted_category"] == "Transport"
    assert auto_data["category"] == "Transport"
    assert auto_data["predicted_priority"] in TARGET_PRIORITIES

    # Student manual override is respected even if description is ambiguous/low-confidence
    r_override = ml_client.post(
        "/api/complaints/json",
        headers={"Authorization": f"Bearer {tok}"},
        json={
            "title": "zxqjvkwp issue",
            "description": "zxqjvkwp mnbvcxz strange short note",
            "category": "Canteen",
            "priority": "High",
        },
    )
    assert r_override.status_code == 200
    ov_data = r_override.json()
    assert ov_data["category"] == "Canteen"
    assert ov_data["priority"] == "High"
    assert ov_data["predicted_category"] == "Other"  # fallback suggestion preserved
