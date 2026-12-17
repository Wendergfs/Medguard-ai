"""Generate private local credentials without committing them."""

import secrets
from pathlib import Path

template = Path(".env.example")
target = Path(".env")

if target.exists():
    raise SystemExit(".env already exists; existing credentials were retained.")

text = template.read_text(encoding="utf-8")
text = text.replace(
    "MEDGUARD_API_KEY=\n", f"MEDGUARD_API_KEY={secrets.token_hex(32)}\n"
)
text = text.replace("NEO4J_PASSWORD=\n", f"NEO4J_PASSWORD={secrets.token_hex(24)}\n")
with target.open("x", encoding="utf-8") as file:
    file.write(text)
try:
    target.chmod(0o600)
except OSError:
    pass
print("Created private .env. It is ignored by Git. Never publish its contents.")
