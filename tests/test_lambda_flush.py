import importlib
from unittest.mock import patch


def test_flush_handler_runs_one_flush_and_returns_count():
    """handler() runs a single flush tick and returns {'flushed': <int>}."""
    lambda_flush = importlib.import_module("app.lambda_flush")

    async def fake_flush_once():
        return 7

    with patch.object(lambda_flush, "_flush_once", fake_flush_once):
        result = lambda_flush.handler({}, None)

    assert result == {"flushed": 7}


def test_migrate_invokes_alembic_upgrade_head():
    """migrate() shells out to `alembic upgrade head` exactly once."""
    lambda_flush = importlib.import_module("app.lambda_flush")

    with patch.object(lambda_flush.subprocess, "run") as run:
        run.return_value.returncode = 0
        result = lambda_flush.migrate({}, None)

    run.assert_called_once()
    args = run.call_args[0][0]
    assert args[:3] == ["alembic", "upgrade", "head"]
    assert result == {"migrated": True}
