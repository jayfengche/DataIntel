"""Generate demo sales dataset."""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd

REGIONS = ["East", "West", "North", "South"]
MONTHS = [f"2026-{m:02d}" for m in range(1, 13)]


def main() -> None:
    rng = np.random.default_rng(42)
    rows = []
    for i in range(100):
        region = REGIONS[i % len(REGIONS)]
        month = MONTHS[i % len(MONTHS)]
        base = 8000 + (REGIONS.index(region) + 1) * 1500
        sales = float(base + rng.integers(-2000, 3000))
        if month == "2026-03" and region == "South":
            sales *= 0.72
        profit = round(sales * rng.uniform(0.12, 0.25), 2)
        rows.append({"region": region, "month": month, "sales": round(sales, 2), "profit": profit})

    df = pd.DataFrame(rows)
    out_dir = Path(__file__).resolve().parent
    out_dir.mkdir(parents=True, exist_ok=True)
    df.to_csv(out_dir / "demo_sales_100.csv", index=False)
    df.to_excel(out_dir / "demo_sales_100.xlsx", index=False)
    print(f"Wrote {len(df)} rows to {out_dir}")


if __name__ == "__main__":
    main()
