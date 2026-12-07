"""Phase 0 setup verification tests."""

import importlib
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def test_python_version():
    assert sys.version_info[:2] == (3, 11)


def test_project_structure_exists():
    for rel in [
        "app",
        "app/static",
        "scripts",
        "tests",
        "data/processed",
        "chroma_db",
        ".gitignore",
        ".env.example",
        "requirements.txt",
    ]:
        assert (ROOT / rel).exists(), f"Missing expected path: {rel}"


def test_gitignore_hides_env():
    gitignore_lines = (ROOT / ".gitignore").read_text(encoding="utf-8").splitlines()
    assert ".env" in [line.strip() for line in gitignore_lines]


def test_required_packages_importable():
    for pkg in ["fastapi", "uvicorn", "fastembed", "chromadb", "groq", "dotenv", "pydantic"]:
        importlib.import_module(pkg)


def test_heavy_packages_excluded():
    for heavy in ["torch", "sentence_transformers"]:
        try:
            importlib.import_module(heavy)
            raise AssertionError(f"{heavy} should not be installed")
        except ImportError:
            pass
