"""Step 2 - basic profile of every CSV: shape, columns, dtypes, nulls, duplicates, uniques."""
import sys
from pathlib import Path
import pandas as pd

pd.set_option("display.width", 250)
pd.set_option("display.max_columns", 50)
pd.set_option("display.max_colwidth", 60)

DATA = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).resolve().parents[1] / "data" / "student_pack"

for f in sorted(DATA.glob("*.csv")):
    df = pd.read_csv(f, encoding="utf-8")
    print("=" * 100)
    print(f"{f.name}: {df.shape[0]} rows x {df.shape[1]} cols")
    print("full-row duplicates:", df.duplicated().sum())
    info = pd.DataFrame({
        "dtype": df.dtypes.astype(str),
        "nulls": df.isna().sum(),
        "nunique": df.nunique(),
        "example": df.iloc[0] if len(df) else None,
    })
    print(info)
    for c in df.columns:
        if df[c].dtype == object and df[c].nunique() <= 15:
            print(f"  values[{c}]:", dict(df[c].value_counts(dropna=False)))
    if len(df) <= 20:
        print(df.to_string())
