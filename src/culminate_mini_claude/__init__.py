import asyncio


def main() -> None:
    """Start the interactive application through the installed console command."""
    from main import main as run_application

    try:
        asyncio.run(run_application())
    except (KeyboardInterrupt, EOFError):
        pass
