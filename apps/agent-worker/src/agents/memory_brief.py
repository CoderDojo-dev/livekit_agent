"""Turn the cross-call memory payload into an instruction block. Pure - no I/O, no SDK.

WHAT THIS IS FOR
----------------
A returning caller should not have to explain, again, that their fibre box has been down since
Tuesday. The rows saying so have existed since 0003; nothing read them at session start, so every
call began from zero.

WHAT IT REFUSES TO DO
---------------------
Three rules, all of them about not making the agent worse:

1. **Never greet with the memory.** An assistant that opens with "I see you called twice about
   your invoice" is unsettling, and it also pre-empts a caller who is ringing about something
   else entirely. The brief is context for when it becomes relevant, not an opening line.

2. **Never present remembered facts as fresh.** An open ticket in the brief was open when the
   brief was built. The agent is told to re-read it with `get_ticket_state` before quoting a
   status, because "your ticket is still open" is a claim about now.

3. **Say nothing when there is nothing.** A first-time caller and a caller who switched memory
   off both produce an empty block, and an empty block adds no tokens and no behaviour. The
   difference between them matters to the customer but not to the greeting.
"""
from __future__ import annotations

# Mirrors conversation.call_sessions.final_disposition, in words an agent can reason with.
_DISPOSITION = {
    "resolved": "it ended resolved",
    "escalated": "it was escalated to a human",
    "dropped": "it ended without a clear resolution",
    "abandoned": "the caller hung up early",
}

_ITEM_LABEL = {
    "ticket": "an open technical request",
    "dispute": "an open billing claim",
    "payment_plan": "an active payment plan",
    "callback": "a scheduled callback",
}

_HEADER = "RETURNING CALLER - CONTEXT FROM PREVIOUS CONTACTS"

_RULES = (
    "Do NOT mention any of this in your greeting, and do NOT recite it. Use it only when it "
    "becomes relevant to what the caller actually asks. Treat every item as possibly stale: "
    "re-read it with the matching tool before you state a status out loud. If the caller raises "
    "something unrelated, ignore this block entirely."
)


def format_memory_brief(memory: dict | None) -> str:
    """Render the instruction block for a returning caller; '' when there is nothing to say."""
    if not memory or not memory.get("enabled") or not memory.get("available"):
        return ""

    lines: list[str] = []

    calls = int(memory.get("previous_calls") or 0)
    if calls:
        sentence = f"This caller has contacted us {calls} time(s) before"
        disposition = _DISPOSITION.get(memory.get("last_disposition") or "")
        if disposition:
            sentence += f"; on the last call {disposition}"
        lines.append(sentence + ".")

    for item in memory.get("open_items") or []:
        label = _ITEM_LABEL.get(item.get("kind", ""), "an open item")
        summary = (item.get("summary") or "").strip()
        reference = (item.get("reference") or "").strip()
        detail = f"{label}: {summary}" if summary else label
        if reference:
            detail += f" (reference {reference})"
        lines.append(detail + ".")

    actions = memory.get("recent_actions") or []
    if actions:
        readable = ", ".join(action.lower().replace("_", " ") for action in actions)
        lines.append(f"Recently completed for this caller: {readable}.")

    if not lines:
        return ""

    body = "\n".join(f"- {line}" for line in lines)
    return f"\n\n{_HEADER}\n{body}\n{_RULES}\n"
