import asyncio


def main() -> None:
    from .agent.agent import main as run_agent

    asyncio.run(run_agent())
