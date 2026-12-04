"""Shared capture progress state for the panel and the render operator."""

STATE = {
    "active": False,
    "current": 0,
    "total": 0,
}


def begin(total):
    """Start a capture batch and reset the counters."""
    STATE["active"] = True
    STATE["current"] = 0
    STATE["total"] = max(0, int(total))


def update(current):
    """Set how many views have already been rendered."""
    STATE["current"] = max(0, int(current))


def end():
    """Mark the batch as finished (completed, cancelled or failed)."""
    STATE["active"] = False
