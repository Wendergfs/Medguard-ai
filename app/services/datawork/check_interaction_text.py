"""CLI entry point: check_interaction_text."""

if __package__:
    from .audit_cli import main
else:
    from audit_cli import main

if __name__ == "__main__":
    main("check_interaction_text")
