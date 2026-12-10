"""Step 2 - deep checks on transactions_hourly_train.csv vs banks.csv (launch dates, gaps, dupes, nulls, outliers)."""
import sys
from pathlib import Path
import pandas as pd
import numpy as np

pd.set_option("display.width", 250)
pd.set_option("display.max_columns", 50)
DATA = Path(sys.argv[1])

tx = pd.read_csv(DATA / "transactions_hourly_train.csv")
banks = pd.read_csv(DATA / "banks.csv")

print("== timestamp formats")
print(tx.timestamp_hour.str.len().value_counts())
print("non +01:00 offsets:", (~tx.timestamp_hour.str.endswith("+01:00")).sum())
bad_minutes = ~tx.timestamp_hour.str.slice(13, 19).eq(":00:00")
print("timestamps not on the hour:", bad_minutes.sum())
tx["ts"] = pd.to_datetime(tx.timestamp_hour, format="ISO8601")
print("min", tx.ts.min(), "max", tx.ts.max(), "distinct hours", tx.ts.nunique())
full = pd.date_range(tx.ts.min(), tx.ts.max(), freq="h")
print("expected hours", len(full), "missing hours globally", len(full.difference(tx.ts.unique())))

print("\n== duplicates")
key = ["timestamp_hour", "bank_id", "channel"]
print("full-row dupes", tx.duplicated().sum(), "| key dupes", tx.duplicated(key).sum())
kd = tx[tx.duplicated(key, keep=False)].sort_values(key)
print("key-dupes that differ in values:", (kd.groupby(key).nunique(dropna=False).max(axis=1) > 1).sum())
print(kd.head(6).to_string())
print("dupes by bank/channel:\n", tx[tx.duplicated(key)].groupby(["bank_id", "channel"]).size())

tx = tx.drop_duplicates(key)

print("\n== rows per bank x channel (after dedupe) and first/last timestamps")
g = tx.groupby(["bank_id", "channel"]).agg(rows=("ts", "size"), first=("ts", "min"), last=("ts", "max"),
                                          zeros=("tx_count", lambda s: (s == 0).sum()),
                                          nulls=("tx_count", lambda s: s.isna().sum()),
                                          mean=("tx_count", "mean"), maxv=("tx_count", "max"))
print(g.to_string())
print("total combos:", len(g), "| expected full rows per combo:", len(full))

print("\n== launch dates vs data")
for _, b in banks.iterrows():
    for ch in ["TPE", "GAB", "ECOMMERCE", "MOBILE", "GUICHET"]:
        launch = pd.Timestamp(b[f"launch_{ch}"])
        sub = tx[(tx.bank_id == b.bank_id) & (tx.channel == ch)]
        before = sub[sub.ts < launch]
        nz_before = before[before.tx_count.fillna(0) > 0]
        if launch > tx.ts.min() or len(before):
            print(f"{b.bank_id} {ch}: launch {launch} | rows before launch {len(before)} | nonzero before {len(nz_before)} | first nonzero {sub[sub.tx_count>0].ts.min()}")

print("\n== null rows pattern")
nul = tx[tx.tx_count.isna()]
print("null rows by bank/channel:\n", nul.groupby(["bank_id", "channel"]).size())
nul_sorted = nul.sort_values(["bank_id", "channel", "ts"])
runs = (nul_sorted.groupby(["bank_id", "channel"]).ts.diff() != pd.Timedelta("1h")).cumsum()
rl = nul_sorted.groupby(runs).agg(bank=("bank_id", "first"), ch=("channel", "first"), start=("ts", "min"), n=("ts", "size"))
print("null runs: count", len(rl), "length distribution:\n", rl.n.describe())
print(rl.sort_values("n", ascending=False).head(5).to_string())

print("\n== missing (bank,channel,hour) rows after launch")
for (bk, ch), sub in tx.groupby(["bank_id", "channel"]):
    launch = pd.Timestamp(banks.set_index("bank_id").loc[bk, f"launch_{ch}"])
    exp = full[full >= launch]
    miss = exp.difference(sub.ts)
    if len(miss):
        print(bk, ch, "missing hours:", len(miss), "e.g.", list(miss[:3]))

print("\n== consistency checks")
ok = tx.dropna(subset=["tx_count"])
print("tx != approved+declined:", (ok.tx_count != ok.approved_count + ok.declined_count).sum())
print("negative values:", (ok[["tx_count", "approved_count", "declined_count", "amount_dzd"]] < 0).sum().to_dict())
print("non-integer tx_count:", (ok.tx_count % 1 != 0).sum())
print("amount>0 when approved==0:", ((ok.approved_count == 0) & (ok.amount_dzd > 0)).sum())
ok = ok.assign(decl_rate=ok.declined_count / ok.tx_count.replace(0, np.nan),
               avg_ticket=ok.amount_dzd / ok.approved_count.replace(0, np.nan))
print("decline rate by channel:\n", ok.groupby("channel").decl_rate.describe()[["mean", "min", "max"]])
print("avg ticket DZD by channel:\n", ok.groupby("channel").avg_ticket.median())

print("\n== outliers: robust z vs same bank/channel/hour-of-week median")
ok = ok.assign(how=ok.ts.dt.dayofweek * 24 + ok.ts.dt.hour)
med = ok.groupby(["bank_id", "channel", "how"]).tx_count.transform("median")
ratio = ok.tx_count / med.replace(0, np.nan)
print("ratio quantiles:", ratio.quantile([0.001, 0.01, 0.5, 0.99, 0.999]).round(2).to_dict())
print("ratio > 5:", (ratio > 5).sum(), "| ratio < 0.2 (non-night):", ((ratio < 0.2) & (med > 50)).sum())
print(ok[ratio > 5].sort_values("tx_count", ascending=False).head(8)[["timestamp_hour", "bank_id", "channel", "tx_count"]].to_string())

print("\n== aggregate patterns (all banks)")
tot = ok.groupby("ts").tx_count.sum()
print("total per hour: mean", round(tot.mean()), "max", tot.max(), "at", tot.idxmax())
print("mean by hour of day:\n", tot.groupby(tot.index.hour).mean().round(0).to_dict())
print("mean by weekday (0=Mon):\n", tot.groupby(tot.index.dayofweek).mean().round(0).to_dict())
monthly = tot.resample("MS").mean().round(0)
print("monthly mean/hour:\n", monthly.to_string())
print("day of month mean:\n", tot.groupby(tot.index.day).mean().round(0).to_dict())

print("\n== peak hour per bank vs capacity (sum of channels)")
bh = ok.groupby(["bank_id", "ts"]).tx_count.sum()
cap = banks.set_index("bank_id").capacity_tx_per_hour
mx = bh.groupby(level=0).max()
p99 = bh.groupby(level=0).quantile(0.99)
print(pd.DataFrame({"max": mx, "p99": p99, "capacity": cap, "max/cap": (mx / cap).round(2),
                    "hours>=80%cap": bh.groupby(level=0).apply(lambda s: (s >= 0.8 * cap[s.name]).sum()),
                    "hours>cap": bh.groupby(level=0).apply(lambda s: (s > cap[s.name]).sum())}).to_string())
