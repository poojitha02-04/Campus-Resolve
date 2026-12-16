"""Non-destructive database migration for lifecycle and real-time statistics columns."""

from app.database import engine, ensure_schema_migrations


def main():
    result = ensure_schema_migrations(engine)
    added = result["added_columns"]
    if added:
        print(f"Added columns to complaints: {', '.join(added)}")
    else:
        print("Schema already up to date; backfill checks completed.")


if __name__ == "__main__":
    main()
