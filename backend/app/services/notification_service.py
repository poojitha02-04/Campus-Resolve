from sqlalchemy.orm import Session

from app.models import Complaint, User


def notify_complaint_event(db: Session, complaint: Complaint, event_type: str, triggered_by: User = None):
    """
    Placeholder hook preserved for compatibility.
    Notifications are derived directly from ComplaintStatusHistory in the 4-table schema.
    """
    return None
