from app.core.database import Base, engine

# Import models so SQLAlchemy registers them.
from app.models import EvidencePassage, Medication, MedicationMention  # noqa: F401

if engine is None:
    raise SystemExit(
        "DATABASE_URL is not configured. The API uses the offline demo fixture; "
        "table creation requires a PostgreSQL connection."
    )

Base.metadata.create_all(bind=engine)
print("Database tables created successfully!")
