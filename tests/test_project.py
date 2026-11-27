"""Project-level rules: no hand-written SQL, every page exists, nothing imports the old `app` package."""
import ast
import re
from pathlib import Path

from ai_data_assistant.config import PAGES

ROOT = Path(__file__).resolve().parents[1]
SOURCES = sorted((ROOT / "ai_data_assistant").rglob("*.py")) + [ROOT / "streamlit_app.py"]
SQL_STATEMENT = re.compile(r"SELECT\b.+\bFROM\b|INSERT\s+INTO|CREATE\s+TABLE|DROP\s+TABLE|ALTER\s+TABLE|"
                           r"DELETE\s+FROM|UPDATE\s+\S+\s+SET", re.IGNORECASE | re.DOTALL)


def _docstrings(tree):
    """Ids of the string nodes that are docstrings (they may talk about SQL; they are not code)."""
    found = set()
    for node in ast.walk(tree):
        if isinstance(node, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
            first = node.body[0] if node.body else None
            if isinstance(first, ast.Expr) and isinstance(first.value, ast.Constant):
                found.add(id(first.value))
    return found


def test_no_hand_written_sql_anywhere():
    """The project does its work with Python libraries. No string in the code may look like a SQL statement."""
    offenders = []
    for path in SOURCES:
        tree = ast.parse(path.read_text())
        skip = _docstrings(tree)
        for node in ast.walk(tree):
            if (isinstance(node, ast.Constant) and isinstance(node.value, str) and id(node) not in skip
                    and SQL_STATEMENT.search(node.value)):
                offenders.append(f"{path.name}: {node.value[:40]!r}")
    assert not offenders, offenders


def test_no_sql_libraries_are_required():
    text = (ROOT / "requirements.txt").read_text().lower()
    assert "duckdb" not in text and "sqlglot" not in text


def test_every_page_has_a_module_with_render():
    for key, _label, _icon in PAGES:
        path = ROOT / "ai_data_assistant" / "ui" / "pages" / f"{key}.py"
        assert path.exists(), key
        names = {n.name for n in ast.parse(path.read_text()).body if isinstance(n, ast.FunctionDef)}
        assert "render" in names, key


def test_entry_point_lists_pages_in_config_order():
    text = (ROOT / "streamlit_app.py").read_text()
    order = re.search(r"PAGE_MODULES = \[(.*?)\]", text).group(1).replace(" ", "").split(",")
    assert order == [key for key, _l, _i in PAGES]


def test_nothing_imports_the_old_app_package():
    for path in SOURCES + sorted((ROOT / "tests").glob("*.py")):
        assert not re.search(r"^\s*(from|import) app\b", path.read_text(), re.MULTILINE), path.name
