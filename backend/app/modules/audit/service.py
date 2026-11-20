from sqlalchemy.orm import Session

from .models import AuditLog


def log_event(
    db: Session, actor_id: int | None, action: str, target_type: str, target_id: int | None,
    **detail,
) -> None:
    db.add(AuditLog(
        actor_id=actor_id, action=action, target_type=target_type, target_id=target_id,
        detail=detail,
    ))
