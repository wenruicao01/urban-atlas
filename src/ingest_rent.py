
from pathlib import Path
import pandas as pd

# 1. File paths
RAW_FILE = Path("data/raw/rental_jun_2026.xlsx")
OUTPUT_FILE = Path("data/processed/rent_2bed_flat.csv")

# 2. Read Excel
df = pd.read_excel(
    RAW_FILE,
    sheet_name="2 bedroom flat",
    header=None
)

print("Original shape:", df.shape)

# 3. Identify quarterly Count / Median columns
quarters = []

for col in range(2, df.shape[1] - 1, 2):
    count_label = str(df.iloc[2, col]).strip()
    median_label = str(df.iloc[2, col + 1]).strip()

    if count_label != "Count" or median_label != "Median":
        continue

    quarter = pd.to_datetime(
        df.iloc[1, col],
        format="%b %Y",
        errors="coerce"
    )

    if pd.notna(quarter):
        quarters.append((quarter, col))

# Keep the most recent 20 quarters
quarters = sorted(quarters, key=lambda x: x[0])[-20:]

if len(quarters) != 20:
    raise ValueError(
        f"Expected 20 quarters, found {len(quarters)}"
    )

print("Quarters selected:", len(quarters))

# 4. Convert wide data into long records
records = []

for quarter, col in quarters:
   for row in range(3, len(df)):
        area = df.iloc[row, 1]

        if pd.isna(area):
            continue

        area = str(area).strip()

        # Exclude aggregate rows from suburb-level analysis
        if area.casefold() == "group total":
            continue

        records.append({
            "rental_area": str(area).strip(),
            "property_type": "flat",
            "bedrooms": 2,
            "quarter": quarter.strftime("%Y-%m-%d"),
            "lease_count": df.iloc[row, col],
            "median_rent": df.iloc[row, col + 1]
        })

result = pd.DataFrame(records)

# 5. Convert numeric columns
result["lease_count"] = pd.to_numeric(
    result["lease_count"],
    errors="coerce"
)

result["median_rent"] = pd.to_numeric(
    result["median_rent"],
    errors="coerce"
)

# 6. Save processed data
OUTPUT_FILE.parent.mkdir(parents=True, exist_ok=True)
result.to_csv(OUTPUT_FILE, index=False)

print("Processed shape:", result.shape)
print(result.head(5).to_string(index=False))
print("Saved to:", OUTPUT_FILE)


