import importlib
from unittest.mock import MagicMock, patch

import app.db.database as database_module


def test_database_engine_configuration():
    """Verify Supabase transaction-pooler connect_args and pool settings without connecting."""
    mock_engine = MagicMock()
    with patch("sqlalchemy.create_engine", return_value=mock_engine) as mock_create_engine:
        importlib.reload(database_module)

    mock_create_engine.assert_called_once()
    args, kwargs = mock_create_engine.call_args
    assert args[0].startswith("postgresql+psycopg://")
    assert kwargs["connect_args"] == {
        "prepare_threshold": None,
        "sslmode": "require",
    }
    assert kwargs["pool_pre_ping"] is True
    assert kwargs["pool_size"] == 5
    assert kwargs["max_overflow"] == 5
    assert kwargs["pool_recycle"] == 300
