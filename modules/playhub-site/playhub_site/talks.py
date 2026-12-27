"""What PlayHub says of the private messages (Nest's ``messages``, conversations of two): which two members play a game
together, who may not begin a conversation, and one block for all: who is blocked in the rooms is blocked here, and
the other way round. What is written there is read by nothing of PlayHub's."""

from __future__ import annotations

from datetime import UTC
from typing import Any
from zoneinfo import ZoneInfo

from nest_chat import service as chat
from nest_messages import service as messages

from .levels import Levels, Text

HERE = ZoneInfo("Europe/Bucharest")


def setup(host: Any, db: Any, levels: Levels) -> None:
    def may_start(user_id: int) -> Text | None:
        """One whom a moderator keeps from writing everywhere begins none until then; who wrote to them has an answer."""
        until = levels.held(int(user_id), "", {})
        if until is None:
            return None
        when = until.replace(tzinfo=UTC).astimezone(HERE).strftime("%d.%m, %H:%M")
        return {
            "ro": f"Un moderator te-a oprit din scris până la {when}. Până atunci poți doar să răspunzi celor care ți-au scris.",
            "en": f"A moderator has kept you from writing until {when}. Until then you can only answer those who wrote to you.",
        }

    def blocked_there(what: dict[str, Any]) -> None:
        """Blocked in the messages: in the rooms too, on the open pages as well."""
        told = {"user_id": what["user_id"], "speaker": f"u{what['other_id']}", "on": what["on"]}
        chat.block(db, told["user_id"], told["speaker"], told["on"])
        host.gather("chat.blocked", told)

    def blocked_in_the_rooms(what: dict[str, Any]) -> None:
        speaker = str(what["speaker"])
        if speaker[:1] == "u" and speaker[1:].isdigit():
            messages.block(db, what["user_id"], int(speaker[1:]), what["on"])

    # whom one blocked, for whoever shows people's words (the forum, the meetings, the bell)
    host.answer("people.blocked", lambda user_id: chat.accounts_blocked(db, int(user_id)))
    host.answer("messages.circle", lambda ask: levels.shares(host, ask["user"], ask["other"]))
    host.answer("messages.may_start", may_start)
    host.answer("messages.blocked", blocked_there)
    host.answer("chat.blocked", blocked_in_the_rooms)
