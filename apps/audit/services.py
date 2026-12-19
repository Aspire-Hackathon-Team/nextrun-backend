from .models import ActivityLog


def record(business, actor, action, message, *, appointment=None, reason="", **metadata):
    """Write one activity entry. `actor=None` means the system did it."""
    return ActivityLog.objects.create(
        business=business,
        actor=actor,
        actor_name=actor.full_name if actor else "System",
        action=action,
        appointment=appointment,
        message=message[:250],
        reason=reason[:200],
        metadata=metadata,
    )
