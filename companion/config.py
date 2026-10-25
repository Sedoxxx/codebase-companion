"""Settings shared by the agent, the baselines and the evaluation."""

from dataclasses import asdict, dataclass, field
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT / "data"
SNAPSHOT_DIR = DATA_DIR / "snapshots"
TASK_DIR = DATA_DIR / "tasks"
RESULTS_DIR = ROOT / "results"

# USD per 1M tokens (input, cached input, output), standard tier.
# Source: https://developers.openai.com/api/docs/pricing (checked 2026-10-25)
PRICES = {
    "gpt-6-luna": (0.10, 0.01, 0.50),
    "gpt-6-sol": (2.00, 0.20, 10.00),
    "gpt-6.1-sol": (2.00, 0.10, 10.00),
    "gpt-5.6-luna": (0.20, 0.02, 1.20),
}


@dataclass
class Settings:
    model: str = "gpt-6-luna"
    reasoning_effort: str = "low"
    judge_model: str = "gpt-6.1-sol"

    # Budgets per investigation (M1, section 2). Repo text is counted in
    # characters and converted with a rough 4 chars/token estimate.
    max_tool_calls: int = 20
    max_model_calls: int = 24
    max_repo_tokens: int = 12_000
    max_wall_seconds: int = 600
    no_progress_limit: int = 3
    max_read_lines: int = 200
    max_search_hits: int = 30
    search_timeout_s: float = 5.0
    max_gate_repairs: int = 1

    # API retries for rate limits / timeouts / 5xx
    api_retries: int = 3
    api_timeout_s: float = 120.0

    extra: dict = field(default_factory=dict)

    @property
    def max_repo_chars(self) -> int:
        return self.max_repo_tokens * 4

    def to_dict(self) -> dict:
        return asdict(self)


def cost_usd(model: str, input_tokens: int, cached_tokens: int, output_tokens: int) -> float:
    if model not in PRICES:
        return 0.0
    p_in, p_cached, p_out = PRICES[model]
    uncached = max(input_tokens - cached_tokens, 0)
    return (uncached * p_in + cached_tokens * p_cached + output_tokens * p_out) / 1_000_000
