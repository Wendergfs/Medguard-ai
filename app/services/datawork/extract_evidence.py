"""CLI entry point: extract_evidence."""

from typing import TYPE_CHECKING

if TYPE_CHECKING or __package__:
    from .audit_cli import main
else:
    from audit_cli import main

if __name__ == "__main__":
    main("extract_evidence")
