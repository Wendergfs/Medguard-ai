"""CLI entry point: inspect_missing_identity."""

if __package__:
    from .audit_cli import main
else:
    from audit_cli import main

if __name__ == "__main__":
    main("inspect_missing_identity")
