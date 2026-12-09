from pathlib import Path

from alembic.config import Config
from alembic.script import ScriptDirectory


STAFF_API_ROOT = Path(__file__).resolve().parents[1]


def test_alembic_config_uses_staff_migration_directory_without_assuming_a_baseline():
    config = Config(str(STAFF_API_ROOT / "alembic.ini"))
    script_directory = ScriptDirectory.from_config(config)

    assert Path(script_directory.dir).resolve() == (
        STAFF_API_ROOT / "migrations" / "alembic"
    ).resolve()
    assert script_directory.get_heads() == []
