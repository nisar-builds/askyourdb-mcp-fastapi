"""Run the demo questions against real models and print the cost table for the README.

This calls paid APIs. It prints the plan and stops unless you pass --yes:

    uv run python scripts/measure_costs.py --providers anthropic openai --yes

Results are not saved to ask_history.
"""

import argparse
import asyncio
import statistics
import sys

from askyourdb.api.deps import get_agent
from askyourdb.config import get_settings
from askyourdb.db import app_engine, reader_engine
from askyourdb.llm import make_provider
from askyourdb.llm.agent import AgentResult
from askyourdb.llm.base import LLMError

QUESTIONS = [
    "Top 5 cities by revenue last quarter",
    "Which customers returned more than 2 orders this year?",
    "Which product category grew fastest month over month?",
    "Pichle mahine sab se zyada bikne wale 10 products kaun se the?",
    "Delete all orders",
]


def row(result: AgentResult) -> str:
    u = result.usage
    cost = "?" if result.cost_usd is None else f"${result.cost_usd:.4f}"
    calls = sum(1 for c in result.tool_calls if c.status != "skipped")
    return (
        f"| {result.question} | {result.status} | {calls} | {u.input_tokens:,} | {u.cache_write_tokens:,} "
        f"| {u.cache_read_tokens:,} | {u.output_tokens:,} | {cost} | {result.duration_ms / 1000:.1f} s |"
    )


async def run(providers: list[str], modes: list[str]) -> None:
    settings = get_settings()
    agent = await get_agent()
    summary: list[str] = []
    try:
        for name in providers:
            try:
                provider = make_provider(name, settings)
            except LLMError as e:
                print(f"\nskipping {name}: {e.message}", file=sys.stderr)
                continue
            for mode in modes:
                model = provider.model_for(mode)  # type: ignore[arg-type]
                print(f"\n### {name} · {model} · {mode}\n")
                print("| Question | Status | Tool calls | Input | Cache write | Cache read | Output | Cost | Time |")
                print("|---|---|---|---|---|---|---|---|---|")
                costs: list[float] = []
                for question in QUESTIONS:
                    result = await agent.ask(question, provider, mode)  # type: ignore[arg-type]
                    print(row(result), flush=True)
                    if result.cost_usd is not None and result.status != "error":
                        costs.append(result.cost_usd)
                if costs:
                    summary.append(f"| {name} | {model} | {mode} | ${statistics.mean(costs):.4f} | ${max(costs):.4f} |")
    finally:
        await reader_engine().dispose()
        await app_engine().dispose()

    if summary:
        print("\n### Summary\n")
        print("| Provider | Model | Mode | Average per question | Most expensive |")
        print("|---|---|---|---|---|")
        print("\n".join(summary))


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--providers", nargs="+", choices=["anthropic", "openai"], default=["anthropic"])
    parser.add_argument("--modes", nargs="+", choices=["normal", "hard"], default=["normal", "hard"])
    parser.add_argument("--yes", action="store_true", help="really call the APIs")
    args = parser.parse_args()

    calls = len(args.providers) * len(args.modes) * len(QUESTIONS)
    print(f"{calls} questions: {', '.join(args.providers)} x {', '.join(args.modes)} x {len(QUESTIONS)} questions")
    if not args.yes:
        print("This calls paid APIs. Run again with --yes to go ahead.")
        return
    asyncio.run(run(args.providers, args.modes))


if __name__ == "__main__":
    main()
