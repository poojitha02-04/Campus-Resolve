"""ML inference module for 6-category complaint classification and 3-class priority prediction."""

import os
import re
from typing import Any, Dict, List, Optional

import joblib

ML_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "ml")
CATEGORY_MODEL_PATH = os.path.join(ML_DIR, "category_model.pkl")
CATEGORY_VECTORIZER_PATH = os.path.join(ML_DIR, "category_vectorizer.pkl")
PRIORITY_MODEL_PATH = os.path.join(ML_DIR, "priority_model.pkl")
PRIORITY_VECTORIZER_PATH = os.path.join(ML_DIR, "priority_vectorizer.pkl")

CATEGORY_FALLBACK = "Other"
PRIORITY_FALLBACK = "Medium"
CATEGORY_CONFIDENCE_THRESHOLD = 0.35
PRIORITY_CONFIDENCE_THRESHOLD = 0.42

category_model = None
category_vectorizer = None
priority_model = None
priority_vectorizer = None
MODEL_LOADED = False
PRIORITY_MODEL_LOADED = False


def preprocess_text(text: Optional[str]) -> str:
    """Clean and normalize complaint text consistently for training and inference."""
    if not isinstance(text, str):
        return ""
    cleaned = text.lower().strip()
    cleaned = re.sub(r"https?://\S+|www\.\S+", " ", cleaned)
    cleaned = re.sub(r"\b[\w\.-]+@[\w\.-]+\.\w+\b", " ", cleaned)
    cleaned = re.sub(r"[^a-z0-9\s\-']", " ", cleaned)
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    return cleaned


def is_meaningful_text(cleaned_text: str) -> bool:
    """Return True if text contains at least one alphabetic word of length >= 2."""
    if not cleaned_text or len(cleaned_text) < 3:
        return False
    alpha_words = re.findall(r"\b[a-z]{2,}\b", cleaned_text)
    return len(alpha_words) >= 1


def _extract_top_factors(model_obj: Any, vectorizer_obj: Any, X_vec: Any, class_idx: int, top_k: int = 4) -> List[str]:
    """Return top contributing TF-IDF terms for explainability when linear coefficients exist."""
    try:
        coefs = None
        if hasattr(model_obj, "coef_"):
            coefs = model_obj.coef_[class_idx]
        elif hasattr(model_obj, "calibrated_classifiers_") and model_obj.calibrated_classifiers_:
            ests = [getattr(cc, "estimator", None) for cc in model_obj.calibrated_classifiers_]
            ests = [e for e in ests if e is not None and hasattr(e, "coef_")]
            if ests:
                coefs = sum(e.coef_[class_idx] for e in ests) / len(ests)
        if coefs is None:
            return []

        feature_names = vectorizer_obj.get_feature_names_out()
        row = X_vec.toarray()[0]
        scored = []
        for idx in row.nonzero()[0]:
            score = float(row[idx] * coefs[idx])
            if score > 0:
                scored.append((score, str(feature_names[idx])))
        scored.sort(reverse=True)
        return [term for _, term in scored[:top_k]]
    except Exception:
        return []


def load_models() -> None:
    """Load persisted category and priority models from backend/app/ml/."""
    global category_model, category_vectorizer, priority_model, priority_vectorizer
    global MODEL_LOADED, PRIORITY_MODEL_LOADED

    if os.path.exists(CATEGORY_MODEL_PATH) and os.path.exists(CATEGORY_VECTORIZER_PATH):
        try:
            category_model = joblib.load(CATEGORY_MODEL_PATH)
            category_vectorizer = joblib.load(CATEGORY_VECTORIZER_PATH)
            MODEL_LOADED = True
        except Exception:
            MODEL_LOADED = False
    else:
        MODEL_LOADED = False

    if os.path.exists(PRIORITY_MODEL_PATH) and os.path.exists(PRIORITY_VECTORIZER_PATH):
        try:
            priority_model = joblib.load(PRIORITY_MODEL_PATH)
            priority_vectorizer = joblib.load(PRIORITY_VECTORIZER_PATH)
            PRIORITY_MODEL_LOADED = True
        except Exception:
            PRIORITY_MODEL_LOADED = False
    else:
        PRIORITY_MODEL_LOADED = False


def predict_category_details(text: Optional[str]) -> Dict[str, Any]:
    """Predict one of the 6 categories with confidence and safe low-confidence fallback."""
    cleaned = preprocess_text(text)
    if not is_meaningful_text(cleaned) or not (MODEL_LOADED and category_model and category_vectorizer):
        return {
            "predicted_category": CATEGORY_FALLBACK,
            "raw_prediction": None,
            "confidence": 0.0,
            "low_confidence": True,
            "used_fallback": True,
        }

    X = category_vectorizer.transform([cleaned])
    if X.nnz == 0:
        return {
            "predicted_category": CATEGORY_FALLBACK,
            "raw_prediction": None,
            "confidence": 0.0,
            "low_confidence": True,
            "used_fallback": True,
        }

    probs = category_model.predict_proba(X)[0]
    best_idx = int(probs.argmax())
    confidence = round(float(probs[best_idx]), 4)
    raw_label = str(category_model.classes_[best_idx])
    low_conf = confidence < CATEGORY_CONFIDENCE_THRESHOLD

    return {
        "predicted_category": CATEGORY_FALLBACK if low_conf else raw_label,
        "raw_prediction": raw_label,
        "confidence": confidence,
        "low_confidence": low_conf,
        "used_fallback": low_conf,
    }


def predict_priority_details(text: Optional[str]) -> Dict[str, Any]:
    """Predict Low/Medium/High priority using trained ML model with explainable factors."""
    cleaned = preprocess_text(text)
    if not is_meaningful_text(cleaned) or not (PRIORITY_MODEL_LOADED and priority_model and priority_vectorizer):
        return {
            "predicted_priority": PRIORITY_FALLBACK,
            "raw_prediction": None,
            "confidence": 0.0,
            "low_confidence": True,
            "used_fallback": True,
            "top_factors": [],
        }

    X = priority_vectorizer.transform([cleaned])
    if X.nnz == 0:
        return {
            "predicted_priority": PRIORITY_FALLBACK,
            "raw_prediction": None,
            "confidence": 0.0,
            "low_confidence": True,
            "used_fallback": True,
            "top_factors": [],
        }

    probs = priority_model.predict_proba(X)[0]
    best_idx = int(probs.argmax())
    confidence = round(float(probs[best_idx]), 4)
    raw_label = str(priority_model.classes_[best_idx])
    low_conf = confidence < PRIORITY_CONFIDENCE_THRESHOLD
    factors = _extract_top_factors(priority_model, priority_vectorizer, X, best_idx)

    return {
        "predicted_priority": PRIORITY_FALLBACK if low_conf else raw_label,
        "raw_prediction": raw_label,
        "confidence": confidence,
        "low_confidence": low_conf,
        "used_fallback": low_conf,
        "top_factors": factors,
    }


def predict_category(text: Optional[str]) -> str:
    return predict_category_details(text)["predicted_category"]


def predict_priority(text: Optional[str]) -> str:
    return predict_priority_details(text)["predicted_priority"]


# Backward-compatible aliases
model = category_model
vectorizer = category_vectorizer

load_models()
model = category_model
vectorizer = category_vectorizer
