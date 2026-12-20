"""Pure task state-machine transition matrix (Step 09)."""

from __future__ import annotations

import pytest

from app.errors import TaskStateError, TaskTerminalError
from app.tasks import (
    ACTIVE_WORKER_STATUSES,
    STATE_TRANSITIONS,
    TASK_STATUSES,
    TERMINAL_STATUSES,
    can_transition,
    target_status,
)

LEGAL = [
    ("queued", "start", "in_progress"),
    ("queued", "request_material", "waiting_material"),
    ("queued", "cancel", "canceled"),
    ("queued", "pause", "paused"),
    ("in_progress", "progress", "in_progress"),
    ("in_progress", "request_material", "waiting_material"),
    ("in_progress", "submit", "pending_review"),
    ("in_progress", "cancel", "canceled"),
    ("in_progress", "pause", "paused"),
    ("waiting_material", "supplement", "in_progress"),
    ("waiting_material", "cancel", "canceled"),
    ("waiting_material", "pause", "paused"),
    ("pending_review", "review_accept", "completed"),
    ("pending_review", "review_return", "returned"),
    ("pending_review", "review_reject", "rejected"),
    ("pending_review", "cancel", "canceled"),
    ("returned", "resume", "in_progress"),
    ("returned", "cancel", "canceled"),
    ("paused", "unpause", "queued"),
    ("paused", "cancel", "canceled"),
]

ILLEGAL = [
    ("queued", "submit"),
    ("queued", "review_accept"),
    ("in_progress", "review_accept"),
    ("in_progress", "start"),
    ("pending_review", "submit"),
    ("pending_review", "resume"),
    ("returned", "submit"),
    ("paused", "start"),
    ("completed", "start"),
    ("completed", "review_return"),
    ("rejected", "resume"),
    ("canceled", "unpause"),
    ("completed", "cancel"),
    ("queued", "unknown"),
]


def test_every_legal_transition_maps_to_expected_target():
    for status, action, expected in LEGAL:
        assert can_transition(status, action) is True
        assert target_status(status, action) == expected


def test_every_illegal_transition_is_rejected_and_terminal_states_never_reopen():
    for status, action in ILLEGAL:
        assert can_transition(status, action) is False
        if status in TERMINAL_STATUSES:
            with pytest.raises(TaskTerminalError):
                target_status(status, action)
        else:
            with pytest.raises(TaskStateError):
                target_status(status, action)
    for status in TERMINAL_STATUSES:
        for action in [*list(STATE_TRANSITIONS), "remind"]:
            assert can_transition(status, action) is False
            with pytest.raises(TaskTerminalError):
                target_status(status, action)


def test_remind_is_status_preserving_only_for_nonterminal_tasks():
    for status in TASK_STATUSES:
        if status in TERMINAL_STATUSES:
            assert can_transition(status, "remind") is False
        else:
            assert can_transition(status, "remind") is True
            assert target_status(status, "remind") == status
    assert {"queued", "in_progress", "waiting_material"} == ACTIVE_WORKER_STATUSES
    assert {"completed", "rejected", "canceled"} == TERMINAL_STATUSES
