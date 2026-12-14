"""Lightweight TF-IDF cosine-similarity duplicate complaint detection."""

import re
from typing import Dict, List, Optional, Set

from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity
from sqlalchemy.orm import Session, joinedload

from app.config import settings
from app.models import Complaint, ComplaintStatusHistory, User
from app.nlp import is_meaningful_text, preprocess_text


def _get_rejected_candidate_ids(db: Session, complaint_db_id: int) -> Set[str]:
    rows = (
        db.query(ComplaintStatusHistory)
        .filter(
            ComplaintStatusHistory.complaint_id == complaint_db_id,
            ComplaintStatusHistory.event == "Duplicate Rejected",
        )
        .all()
    )
    rejected: Set[str] = set()
    for r in rows:
        if r.remarks:
            m = re.search(r"Rejected duplicate suggestion:\s*(\S+)", r.remarks)
            if m:
                rejected.add(m.group(1))
    return rejected


def find_duplicate_suggestions(
    db: Session,
    complaint: Complaint,
    threshold: Optional[float] = None,
    viewer: Optional[User] = None,
    can_access_fn=None,
) -> List[Dict]:
    """Return similar existing non-merged complaints above cosine-similarity threshold."""
    if complaint.merged_into_id is not None:
        return []

    thresh = settings.DUPLICATE_SIMILARITY_THRESHOLD if threshold is None else threshold
    query_text = preprocess_text(f"{complaint.title} {complaint.description}")
    if not is_meaningful_text(query_text):
        return []

    rejected_ids = _get_rejected_candidate_ids(db, complaint.id)

    candidates = (
        db.query(Complaint)
        .options(joinedload(Complaint.student_rel))
        .filter(
            Complaint.id != complaint.id,
            Complaint.merged_into_id == None,
            (Complaint.category == complaint.category)
            | (Complaint.department_id == complaint.department_id),
        )
        .order_by(Complaint.created_at.desc())
        .limit(200)
        .all()
    )

    filtered_candidates: List[Complaint] = []
    candidate_texts: List[str] = []
    for cand in candidates:
        if cand.complaint_id in rejected_ids:
            continue
        if viewer is not None and can_access_fn is not None and not can_access_fn(viewer, cand):
            continue
        ctext = preprocess_text(f"{cand.title} {cand.description}")
        if is_meaningful_text(ctext):
            filtered_candidates.append(cand)
            candidate_texts.append(ctext)

    if not filtered_candidates:
        return []

    vectorizer = TfidfVectorizer(ngram_range=(1, 2), sublinear_tf=True, stop_words="english")
    try:
        tfidf_matrix = vectorizer.fit_transform([query_text] + candidate_texts)
    except ValueError:
        return []

    sims = cosine_similarity(tfidf_matrix[0:1], tfidf_matrix[1:])[0]
    suggestions: List[Dict] = []
    for cand, score in zip(filtered_candidates, sims):
        score_val = round(float(score), 4)
        if score_val >= thresh:
            if cand.is_anonymous:
                s_name = "Anonymous Student"
                s_admn = "ANONYMOUS"
            else:
                s_name = cand.student_rel.name if cand.student_rel else "Unknown Student"
                s_admn = (cand.student_rel.admission_number or "") if cand.student_rel else ""
            suggestions.append(
                {
                    "complaint_id": cand.complaint_id,
                    "title": cand.title,
                    "category": cand.category,
                    "status": cand.status,
                    "similarity_score": score_val,
                    "student_name": s_name,
                    "admission_number": s_admn,
                    "created_at": cand.created_at,
                }
            )

    suggestions.sort(key=lambda x: x["similarity_score"], reverse=True)
    return suggestions[:10]


def count_duplicate_suggestions_batch(
    db: Session,
    complaints: List[Complaint],
    viewer: User,
    can_access_fn,
    threshold: Optional[float] = None,
) -> Dict[str, int]:
    """Compute potential duplicate counts for a list of complaints using one pass."""
    counts: Dict[str, int] = {}
    if not complaints or viewer.role == "student":
        return counts
    for c in complaints:
        if c.merged_into_id is not None:
            counts[c.complaint_id] = 0
        else:
            counts[c.complaint_id] = len(
                find_duplicate_suggestions(
                    db, c, threshold=threshold, viewer=viewer, can_access_fn=can_access_fn
                )
            )
    return counts
