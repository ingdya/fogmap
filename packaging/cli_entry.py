"""PyInstaller entry point for the Windows console executable."""

from fogmap.cli import main


if __name__ == "__main__":
    raise SystemExit(main())
