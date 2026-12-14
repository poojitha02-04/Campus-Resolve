"""Training, algorithm comparison, evaluation, and persistence for GrievEase ML models."""

from collections import Counter
import json
import os
from typing import Any, Dict, List, Tuple

import joblib
import numpy as np
import sklearn
from sklearn.calibration import CalibratedClassifierCV
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import (
    accuracy_score,
    classification_report,
    confusion_matrix,
    precision_recall_fscore_support,
)
from sklearn.model_selection import StratifiedGroupKFold
from sklearn.naive_bayes import MultinomialNB
from sklearn.svm import LinearSVC

from app.ml.datasets import (
    TARGET_CATEGORIES,
    TARGET_PRIORITIES,
    load_category_dataset,
    load_priority_dataset,
)
from app.nlp import (
    CATEGORY_MODEL_PATH,
    CATEGORY_VECTORIZER_PATH,
    ML_DIR,
    PRIORITY_MODEL_PATH,
    PRIORITY_VECTORIZER_PATH,
    load_models,
    preprocess_text,
)

BACKEND_DIR = os.path.abspath(os.path.join(ML_DIR, "..", ".."))
ROOT_DIR = os.path.abspath(os.path.join(BACKEND_DIR, ".."))
CSV_PATH = os.path.join(ROOT_DIR, "database", "sample_data.csv")
REPORT_PATH = os.path.join(ML_DIR, "evaluation_report.json")


def _build_candidates() -> Dict[str, Any]:
    return {
        "LogisticRegression": LogisticRegression(
            max_iter=1000, C=2.0, class_weight="balanced", random_state=42
        ),
        "MultinomialNB": MultinomialNB(alpha=0.5),
        "CalibratedLinearSVC": CalibratedClassifierCV(
            LinearSVC(C=1.0, class_weight="balanced", random_state=42), cv=3
        ),
    }


def _group_stratified_split(
    texts: List[str], labels: List[str], groups: List[str], n_splits: int = 5
) -> Tuple[List[int], List[int]]:
    sgkf = StratifiedGroupKFold(n_splits=n_splits, shuffle=True, random_state=42)
    train_idx, test_idx = next(sgkf.split(texts, labels, groups))
    return list(train_idx), list(test_idx)


def train_and_evaluate_task(
    task_name: str,
    texts: List[str],
    labels: List[str],
    groups: List[str],
    class_order: List[str],
) -> Dict[str, Any]:
    """Train candidate models on leakage-free grouped split, evaluate, and select best."""
    cleaned_texts = [preprocess_text(t) for t in texts]
    class_counts = Counter(labels)

    if len(class_counts) < 2 or len(cleaned_texts) < 12 or min(class_counts.values()) < 5:
        return {
            "task": task_name,
            "status": "insufficient_data",
            "total_samples": len(cleaned_texts),
            "class_distribution": dict(class_counts),
            "selected_algorithm": None,
        }

    n_splits = min(5, min(class_counts.values()))
    train_idx, test_idx = _group_stratified_split(cleaned_texts, labels, groups, n_splits=n_splits)

    X_train_raw = [cleaned_texts[i] for i in train_idx]
    y_train = [labels[i] for i in train_idx]
    X_test_raw = [cleaned_texts[i] for i in test_idx]
    y_test = [labels[i] for i in test_idx]

    # Verify zero group overlap between train and test
    train_groups = {groups[i] for i in train_idx}
    test_groups = {groups[i] for i in test_idx}
    assert not (train_groups & test_groups), "Template/group leakage detected!"

    vectorizer = TfidfVectorizer(
        ngram_range=(1, 2),
        sublinear_tf=True,
        min_df=1,
        max_features=5000,
        stop_words="english",
    )
    X_train = vectorizer.fit_transform(X_train_raw)
    X_test = vectorizer.transform(X_test_raw)

    candidates = _build_candidates()
    results = {}
    best_name = None
    best_score = (-1.0, -1.0)
    best_model = None

    for name, clf in candidates.items():
        clf.fit(X_train, y_train)
        y_pred = clf.predict(X_test)
        acc = float(accuracy_score(y_test, y_pred))
        p_macro, r_macro, f1_macro, _ = precision_recall_fscore_support(
            y_test, y_pred, average="macro", zero_division=0
        )
        p_weighted, r_weighted, f1_weighted, _ = precision_recall_fscore_support(
            y_test, y_pred, average="weighted", zero_division=0
        )
        cm = confusion_matrix(y_test, y_pred, labels=class_order).tolist()
        cls_report = classification_report(
            y_test, y_pred, labels=class_order, output_dict=True, zero_division=0
        )
        results[name] = {
            "accuracy": round(acc, 4),
            "precision_macro": round(float(p_macro), 4),
            "recall_macro": round(float(r_macro), 4),
            "f1_macro": round(float(f1_macro), 4),
            "precision_weighted": round(float(p_weighted), 4),
            "recall_weighted": round(float(r_weighted), 4),
            "f1_weighted": round(float(f1_weighted), 4),
            "confusion_matrix_labels": class_order,
            "confusion_matrix": cm,
            "per_class": {
                k: {
                    "precision": round(v["precision"], 4),
                    "recall": round(v["recall"], 4),
                    "f1": round(v["f1-score"], 4),
                    "support": int(v["support"]),
                }
                for k, v in cls_report.items()
                if k in class_order
            },
        }
        score_key = (round(float(f1_macro), 4), round(acc, 4))
        if score_key > best_score:
            best_score = score_key
            best_name = name
            best_model = clf

    return {
        "task": task_name,
        "status": "trained",
        "total_samples": len(cleaned_texts),
        "train_samples": len(X_train_raw),
        "test_samples": len(X_test_raw),
        "unique_train_groups": len(train_groups),
        "unique_test_groups": len(test_groups),
        "class_distribution": {k: class_counts.get(k, 0) for k in class_order},
        "train_distribution": {k: Counter(y_train).get(k, 0) for k in class_order},
        "test_distribution": {k: Counter(y_test).get(k, 0) for k in class_order},
        "vocabulary_size": len(vectorizer.vocabulary_),
        "selected_algorithm": best_name,
        "selected_metrics": results[best_name],
        "candidate_comparison": results,
        "_model": best_model,
        "_vectorizer": vectorizer,
    }


def run_training() -> Dict[str, Any]:
    os.makedirs(ML_DIR, exist_ok=True)

    cat_texts, cat_labels, cat_groups = load_category_dataset(CSV_PATH)
    cat_res = train_and_evaluate_task(
        "category_classification", cat_texts, cat_labels, cat_groups, TARGET_CATEGORIES
    )

    pri_texts, pri_labels, pri_groups = load_priority_dataset()
    pri_res = train_and_evaluate_task(
        "priority_prediction", pri_texts, pri_labels, pri_groups, TARGET_PRIORITIES
    )

    if cat_res["status"] == "trained":
        joblib.dump(cat_res.pop("_model"), CATEGORY_MODEL_PATH)
        joblib.dump(cat_res.pop("_vectorizer"), CATEGORY_VECTORIZER_PATH)

    if pri_res["status"] == "trained":
        joblib.dump(pri_res.pop("_model"), PRIORITY_MODEL_PATH)
        joblib.dump(pri_res.pop("_vectorizer"), PRIORITY_VECTORIZER_PATH)

    report = {
        "sklearn_version": sklearn.__version__,
        "numpy_version": np.__version__,
        "category_classification": cat_res,
        "priority_prediction": pri_res,
    }
    with open(REPORT_PATH, "w", encoding="utf-8") as f:
        json.dump(report, f, indent=2)

    load_models()
    return report


if __name__ == "__main__":
    rep = run_training()
    for task_key in ("category_classification", "priority_prediction"):
        t = rep[task_key]
        print(f"\n=== {task_key} ===")
        print("Status:", t["status"], "| Total samples:", t["total_samples"], "| Train/Test:", t.get("train_samples"), "/", t.get("test_samples"))
        print("Class distribution:", t["class_distribution"])
        print("Selected model:", t["selected_algorithm"])
        for alg, m in t.get("candidate_comparison", {}).items():
            print(
                f"  {alg:22s} acc={m['accuracy']:.4f}  prec_m={m['precision_macro']:.4f}  rec_m={m['recall_macro']:.4f}  f1_m={m['f1_macro']:.4f}  f1_w={m['f1_weighted']:.4f}"
            )
        if "selected_metrics" in t:
            print("Confusion Matrix labels:", t["selected_metrics"]["confusion_matrix_labels"])
            for row in t["selected_metrics"]["confusion_matrix"]:
                print(" ", row)
