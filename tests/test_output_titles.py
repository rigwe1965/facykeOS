from datetime import datetime, timezone

from outputs.titles import MAX_TITLE, deliverable_title

WHEN = datetime(2026, 12, 6, 23, 46, tzinfo=timezone.utc)


def title(content):
    return deliverable_title(content, "comms-agent", WHEN)


def test_email_subject_wins_over_a_heading():
    assert title("## Draft\n\n**Subject:** Approval needed for the laptop order\n\nHi Jordan,") == "Approval needed for the laptop order"


def test_plain_subject_line():
    assert title("Subject: Weekly update\n\nHello") == "Weekly update"


def test_heading_then_bold_line():
    assert title("# Setting up multi-factor sign-in\nText") == "Setting up multi-factor sign-in"
    assert title("**Status card: Acme Logistics Ltd**\n\nText") == "Status card: Acme Logistics Ltd"


def test_without_a_name_it_is_the_agent_and_the_date():
    assert title("Hi Jordan, can you approve the order?") == "Comms agent, 6 December 2026"


def test_placeholders_and_late_headings_are_not_used():
    assert title("Subject: Update for [Client]\n\nHi") == "Comms agent, 6 December 2026"
    assert title("\n".join(["text"] * 20 + ["# Appendix"])) == "Comms agent, 6 December 2026"


def test_long_names_are_cut_at_a_word():
    result = title("# " + "word " * 60)
    assert len(result) <= MAX_TITLE and result.endswith("…") and "wor…" not in result
