"""Two promises of the privacy page that the forum, whose tables these are, does not keep by itself: what appears at the bell
goes after 30 days, and the form a post had before it was corrected is shown to the team only if the post was reported (forum/history.html, in the look).
(Where the forum comes to do either, its part here can go.)"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any

from nest_forum.models import Notice, Report
from sqlalchemy import delete, select

BELL = timedelta(days=30)


def tidy(db: Any, now: datetime | None = None) -> int:
    """The forum's notices older than that, read or not. How many went."""
    until = (now or datetime.now(UTC).replace(tzinfo=None)) - BELL
    with db.session() as s, s.begin():
        return s.execute(delete(Notice).where(Notice.created_at <= until)).rowcount


def reported(db: Any, post_id: int) -> bool:
    """Whether somebody reported this post, judged since or not."""
    with db.session() as s:
        return s.scalar(select(Report.id).where(Report.post_id == post_id).limit(1)) is not None
