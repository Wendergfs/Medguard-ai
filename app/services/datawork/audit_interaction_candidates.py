"""CLI entry point: audit_interaction_candidates."""

if __package__:
    from .audit_cli import main
else:
    from audit_cli import main

if __name__ == "__main__":
    main("audit_interaction_candidates")
