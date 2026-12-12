"""Create in-app notifications from business events.

The helper never commits on its own so callers can add the notification to the
same transaction as the event it describes.
"""

from sqlalchemy.orm import Session

from app.models.operations import Notification


def notify(
    db: Session,
    user_id: int | None,
    title: str,
    message: str,
    *,
    category: str = "system",
    link_view: str | None = None,
    employee_id: int | None = None,
) -> Notification | None:
    """Queue a notification for ``user_id`` (no-op when the user is unknown)."""
    if not user_id:
        return None
    notification = Notification(
        user_id=user_id,
        title=title[:200],
        message=message,
        category=category[:32],
        link_view=link_view[:64] if link_view else None,
        employee_id=employee_id,
    )
    db.add(notification)
    return notification
