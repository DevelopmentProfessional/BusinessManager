import ast
from pathlib import Path


STAFF_API_ROOT = Path(__file__).resolve().parents[1]
REPOSITORY_ROOT = STAFF_API_ROOT.parent
API_ROOTS = (STAFF_API_ROOT, REPOSITORY_ROOT / "client-api")


def _import_roots(source_path: Path) -> set[str]:
    tree = ast.parse(source_path.read_text(encoding="utf-8"), filename=str(source_path))
    roots = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            roots.update(alias.name.split(".", 1)[0] for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            roots.add(node.module.split(".", 1)[0])
    return roots


def _layer_violations(layer: str, forbidden_roots: set[str]) -> list[str]:
    violations = []
    for api_root in API_ROOTS:
        layer_root = api_root / layer
        for source_path in sorted(layer_root.rglob("*.py")):
            forbidden = sorted(_import_roots(source_path) & forbidden_roots)
            if forbidden:
                relative_path = source_path.relative_to(REPOSITORY_ROOT)
                violations.append(f"{relative_path}: {', '.join(forbidden)}")
    return violations


def test_domain_does_not_depend_on_application_or_outer_layers():
    forbidden = {
        "application",
        "api",
        "database",
        "fastapi",
        "infrastructure",
        "models",
        "routers",
        "sqlalchemy",
        "sqlmodel",
    }

    assert _layer_violations("domain", forbidden) == []


def test_application_does_not_depend_on_transport_or_concrete_adapters():
    forbidden = {
        "api",
        "database",
        "fastapi",
        "infrastructure",
        "main",
        "models",
        "routers",
        "sqlalchemy",
        "sqlmodel",
    }

    assert _layer_violations("application", forbidden) == []


def test_infrastructure_does_not_depend_on_api_or_composition_layers():
    forbidden = {"api", "main", "routers"}

    assert _layer_violations("infrastructure", forbidden) == []
