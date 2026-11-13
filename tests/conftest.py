"""Tests never read or modify the real shared API ledger."""
import pytest
from companion.budget import Ledger


@pytest.fixture(autouse=True)
def isolated_budget(tmp_path, monkeypatch):
    path = tmp_path / 'test-budget.sqlite3'
    monkeypatch.setenv('COMPANION_BUDGET_DB', str(path))
    monkeypatch.setenv('COMPANION_LAUNCH_BUDGET_USD', '10')
    Ledger(path).initialize('0')
