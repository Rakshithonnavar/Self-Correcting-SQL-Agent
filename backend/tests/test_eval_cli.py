"""
Tests for Step 7 (Phase 2)'s app/eval/cli.py.

Monkeypatches the module's get_engine/get_llm_client/get_settings (the
same three factories app/main.py wires up for real) so these tests run
the real argument-parsing and control-flow of main() end to end, without
ever touching a real database file or spending real Gemini quota.
"""

import json

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.pool import StaticPool

from app.config import Settings
from app.core.llm_client import FakeLLMClient
from app.eval import cli


@pytest.fixture
def engine():
    eng = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    with eng.begin() as conn:
        conn.execute(text("CREATE TABLE assets (id INTEGER PRIMARY KEY, name TEXT NOT NULL)"))
        conn.execute(text("INSERT INTO assets (id, name) VALUES (1, 'payments-api')"))
        conn.execute(text("INSERT INTO assets (id, name) VALUES (2, 'auth-service')"))
    return eng


@pytest.fixture
def patch_dependencies(monkeypatch, engine):
    """Patches the CLI's three factory calls so it runs against our
    in-memory engine and a scripted LLM instead of real infrastructure.
    Returns a function the test calls with the LLM it wants to use."""

    def _patch(llm, gemini_api_key: str = "test-key"):
        monkeypatch.setattr(cli, "get_engine", lambda: engine)
        monkeypatch.setattr(cli, "get_llm_client", lambda: llm)
        monkeypatch.setattr(cli, "get_settings", lambda: Settings(gemini_api_key=gemini_api_key))

    return _patch


_ONLY_CASE = ["--cases", "count_total_assets"]  # a cheap, single-case run


def test_main_returns_0_when_accuracy_meets_the_threshold(patch_dependencies, capsys):
    llm = FakeLLMClient(response="SELECT COUNT(*) FROM assets")
    patch_dependencies(llm)

    exit_code = cli.main([*_ONLY_CASE, "--min-accuracy", "1.0"])

    assert exit_code == 0
    assert "Passed: 1/1" in capsys.readouterr().out


def test_main_returns_1_when_accuracy_falls_below_the_threshold(patch_dependencies, capsys):
    # Valid SQL, but the wrong answer - the reference expects COUNT(*) = 2.
    llm = FakeLLMClient(response="SELECT 0")
    patch_dependencies(llm)

    exit_code = cli.main([*_ONLY_CASE, "--min-accuracy", "1.0"])

    captured = capsys.readouterr()
    assert exit_code == 1
    assert "FAIL" in captured.err


def test_main_returns_2_for_an_unknown_case_id(patch_dependencies, capsys):
    llm = FakeLLMClient(response="SELECT 1")
    patch_dependencies(llm)

    exit_code = cli.main(["--cases", "not_a_real_case_id"])

    assert exit_code == 2
    assert "Unknown eval case id" in capsys.readouterr().err


def test_main_returns_2_when_the_api_key_is_missing(patch_dependencies, capsys):
    llm = FakeLLMClient(response="SELECT 1")
    patch_dependencies(llm, gemini_api_key="")

    exit_code = cli.main(_ONLY_CASE)

    assert exit_code == 2
    assert "GEMINI_API_KEY" in capsys.readouterr().err


def test_main_writes_the_full_json_report_when_requested(patch_dependencies, tmp_path):
    llm = FakeLLMClient(response="SELECT COUNT(*) FROM assets")
    patch_dependencies(llm)
    out_path = tmp_path / "eval_report.json"

    exit_code = cli.main([*_ONLY_CASE, "--min-accuracy", "1.0", "--json-out", str(out_path)])

    assert exit_code == 0
    payload = json.loads(out_path.read_text(encoding="utf-8"))
    assert payload["report"]["total"] == 1
    assert payload["report"]["passed"] == 1
    assert len(payload["outcomes"]) == 1
    assert payload["outcomes"][0]["case_id"] == "count_total_assets"


def test_main_accepts_multiple_comma_separated_case_ids(patch_dependencies, capsys):
    llm = FakeLLMClient(response="SELECT COUNT(*) FROM assets")
    patch_dependencies(llm)

    exit_code = cli.main(
        ["--cases", "count_total_assets, count_total_assets", "--min-accuracy", "0.0"]
    )

    assert exit_code == 0
    assert "Total cases: 2" in capsys.readouterr().out
