
from pathlib import Path
import pandas as pd
from sqlalchemy import create_engine, text

CSV_FILE = Path("data/processed/rent_2bed_flat.csv")

# Connect to the local PostgreSQL database
engine = create_engine(
    "postgresql+psycopg:///urban_atlas"
)

# Read processed rental data
df = pd.read_csv(CSV_FILE)

# Validate the data before loading
keys = ["rental_area", "property_type", "bedrooms", "quarter"]

assert not df.empty, "Rental dataset is empty"
assert df.duplicated(subset=keys).sum() == 0, "Duplicate keys found"
assert df["quarter"].nunique() == 20, "Unexpected quarter count"

# Convert quarter strings to dates
df["quarter"] = pd.to_datetime(df["quarter"]).dt.date

# Replace the staging table with the validated dataset
df.to_sql(
    "stg_rent_2bed_flat",
    con=engine,
    if_exists="replace",
    index=False
)

# Verify the number of loaded rows
with engine.connect() as connection:
    result = connection.execute(
        text("SELECT COUNT(*) FROM stg_rent_2bed_flat")
    )
    print("Rows loaded into PostgreSQL:", result.scalar())

print("Rental data load completed!")

