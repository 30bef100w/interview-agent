"""Pace visible text on the transport without delaying model work or completion events."""
from collections.abc import Iterator
from time import monotonic

# Keep successive characters on different paint frames on a typical display.
DISPLAY_SECONDS_PER_CHARACTER = 0.027


def split_visible_text(text: str) -> Iterator[str]:
    yield from text


def question_display_events(text: str) -> Iterator[tuple[str, str]]:
    for chunk in split_visible_text(text):
        yield "token", chunk
    yield "question_ready", text


class QuestionTextPacer:
    """Let the first token through immediately and do not sleep after the last."""

    def __init__(self) -> None:
        self._next_text_at = 0.0

    def delay_before(self, text: str) -> float:
        now = monotonic()
        emit_at = max(now, self._next_text_at)
        self._next_text_at = emit_at + len(text) * DISPLAY_SECONDS_PER_CHARACTER
        return emit_at - now
