"""Tests for the WPAgent command-line lifecycle selection."""

from datetime import datetime, timedelta

import pytest

import main
from agent.records.conversation_records import append_user_message
from app.common.conversation import ConversationManager
from app.common.project import ProjectManager
from app.common.state import StateManager


@pytest.fixture(autouse=True)
def isolated_projects_root(tmp_path):
    """Keep CLI lifecycle tests outside the real projects directory."""
    previous = StateManager._projects_root
    StateManager._projects_root = tmp_path / "projects"
    yield
    StateManager._projects_root = previous


def _create_conversation(project_id: str, conversation_id: str, title: str):
    """Create one Project and Conversation for CLI selection tests."""
    ProjectManager.create_project(project_id, name=project_id)
    return ConversationManager.create_conversation(
        project_id,
        conversation_id,
        title=title,
    )


def test_resume_without_ids_selects_most_recent_message():
    """Bare --resume selects the globally most recently used conversation."""
    older = _create_conversation("project_a", "conversation_a", "Older")
    newer = _create_conversation("project_b", "conversation_b", "Newer")
    older.updated_at = (datetime.now() - timedelta(days=2)).isoformat()
    newer.updated_at = (datetime.now() - timedelta(days=1)).isoformat()
    StateManager.save_json(
        older.to_dict(),
        "project_a",
        "conversations",
        "conversation_a",
        "conversation.json",
    )
    StateManager.save_json(
        newer.to_dict(),
        "project_b",
        "conversations",
        "conversation_b",
        "conversation.json",
    )
    append_user_message("project_a", "conversation_a", "latest activity")

    target = main._resolve_resume_target(main._build_parser(), None, None)

    assert target == ("project_a", "conversation_a")


def test_resume_with_project_selects_its_latest_conversation():
    """Project-scoped resume chooses the latest conversation in that project."""
    _create_conversation("project_a", "conversation_a", "Older")
    _create_conversation("project_a", "conversation_b", "Newer")
    append_user_message("project_a", "conversation_b", "latest activity")

    target = main._resolve_resume_target(
        main._build_parser(),
        "project_a",
        None,
    )

    assert target == ("project_a", "conversation_b")


def test_resume_with_both_ids_selects_exact_conversation():
    """Explicit Project and Conversation IDs select an exact conversation."""
    _create_conversation("project_a", "conversation_a", "Exact")

    target = main._resolve_resume_target(
        main._build_parser(),
        "project_a",
        "conversation_a",
    )

    assert target == ("project_a", "conversation_a")


def test_list_prints_all_projects_and_conversations(capsys):
    """--list output includes each Project and each nested Conversation."""
    _create_conversation("project_a", "conversation_a", "First")
    _create_conversation("project_b", "conversation_b", "Second")

    main._print_lifecycle_list()
    output = capsys.readouterr().out

    assert "[Project] project_a" in output
    assert "[Conversation] conversation_a" in output
    assert "[Project] project_b" in output
    assert "[Conversation] conversation_b" in output


def test_conversation_id_requires_project_id():
    """A Conversation ID cannot be resolved without its parent Project ID."""
    parser = main._build_parser()
    args = parser.parse_args(["--resume", "--conversation-id", "conversation_a"])

    with pytest.raises(SystemExit):
        main._validate_cli_args(parser, args)
