"""Allow running the APEX CLI with python -m apex.cli."""

from apex.cli.main import main

if __name__ == "__main__":
    raise SystemExit(main())
