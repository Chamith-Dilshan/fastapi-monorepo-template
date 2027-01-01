import ast
from pathlib import Path

from alembic.config import Config
from alembic.script import ScriptDirectory


def test_every_migration_has_upgrade_and_downgrade_functions():
    backend_dir = Path(__file__).resolve().parents[1]
    config = Config(str(backend_dir / "alembic.ini"))
    revisions = ScriptDirectory.from_config(config).walk_revisions()

    migrations = list(revisions)
    assert migrations
    for migration in migrations:
        source = ast.parse(Path(migration.path).read_text(encoding="utf-8"))
        functions = {
            node.name: node for node in source.body if isinstance(node, ast.FunctionDef)
        }
        for direction in ("upgrade", "downgrade"):
            function = functions.get(direction)
            assert function is not None, (
                f"{migration.revision} is missing {direction}()"
            )
            body = function.body
            if (
                body
                and isinstance(body[0], ast.Expr)
                and isinstance(body[0].value, ast.Constant)
                and isinstance(body[0].value.value, str)
            ):
                body = body[1:]
            assert body and any(
                not isinstance(statement, ast.Pass) for statement in body
            ), f"{migration.revision} has an empty {direction}()"
