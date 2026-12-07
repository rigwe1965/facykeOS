"""A readable name for an auto-saved deliverable.

The name appears in the client report, so it is taken only from the deliverable itself (an email's subject, a
heading), never from the instruction given to the agent. Without one it is the agent's name and the date.
"""
from __future__ import annotations

import re
from datetime import datetime, timezone

MAX_TITLE = 90
_LOOK_AT = 15          # a subject or heading further down names a part of the text, not the whole

_SUBJECT = re.compile(r"^[*_\s]*subject(?: line)?\s*[*_]*\s*:\s*[*_]*\s*(.+)$", re.IGNORECASE)
_HEADING = re.compile(r"^#{1,6}\s+(.+)$")
_BOLD_LINE = re.compile(r"^\*\*(.+?)\*\*$")


def _clean(text: str) -> str:
    text = " ".join(re.sub(r"[*_`#]+", " ", text).split()).strip(" :-|")
    if len(text) < 4 or "[" in text:          # too short to mean anything, or a placeholder such as [Name]
        return ""
    return text if len(text) <= MAX_TITLE else text[:MAX_TITLE - 1].rsplit(" ", 1)[0] + "…"


def deliverable_title(content: str, agent_name: str, when: datetime | None = None) -> str:
    lines = [ln.strip() for ln in content.splitlines() if ln.strip()][:_LOOK_AT]
    for pattern in (_SUBJECT, _HEADING, _BOLD_LINE):
        for line in lines:
            found = pattern.match(line)
            title = _clean(found.group(1)) if found else ""
            if title:
                return title
    when = when or datetime.now(timezone.utc)
    return f"{agent_name.replace('-', ' ').capitalize()}, {when.day} {when:%B %Y}"
