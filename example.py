"""Rebuild the NQ order book from the 5-minute file in data/ and print it every minute.

    pip install polars
    python example.py                      # uses data/nq-mbo-2025-04-07-0930-0935.parquet
    python example.py path/to/week.parquet NQM5
"""
import sys
from datetime import datetime, timezone

import polars as pl

from book import Book, F_LAST, PRICE_SCALE

path = sys.argv[1] if len(sys.argv) > 1 else "data/nq-mbo-2025-04-07-0930-0935.parquet"
symbol = sys.argv[2] if len(sys.argv) > 2 else "NQM5"

df = pl.read_parquet(path).filter(pl.col("symbol") == symbol)
print(f"{df.height:,} order events for {symbol}")
print(df.group_by("action").len().sort("len", descending=True))

book, next_print, spreads, volume = Book(), None, [], 0
for r in df.iter_rows(named=True):
    book.apply(r["action"], r["side"], r["price"], r["size"], r["order_id"])
    if r["action"] == "T":
        volume += r["size"]
    if not r["flags"] & F_LAST or not book.levels["B"] or not book.levels["A"]:
        continue                      # read the book only once an exchange event is complete
    spreads.append((min(book.levels["A"]) - max(book.levels["B"])) / PRICE_SCALE)
    ts = r["ts_event"]
    if next_print is None or ts >= next_print:
        t = datetime.fromtimestamp(ts / 1e9, tz=timezone.utc)
        top = book.top(5)
        print(f"\n{t:%Y-%m-%d %H:%M:%S.%f} UTC   traded so far: {volume:,} contracts")
        print(f"{'bid size':>9} {'orders':>6} {'bid':>10} | {'ask':<10} {'orders':>6} {'ask size':>9}")
        for (bp, bs, bn), (ap, as_, an) in zip(top["B"], top["A"]):
            print(f"{bs:>9} {bn:>6} {bp:>10.2f} | {ap:<10.2f} {an:>6} {as_:>9}")
        best_bid = top["B"][0][0]
        q = book.queue("B", best_bid)
        print(f"queue at the best bid {best_bid:.2f}: {len(q)} orders, first in line {q[0][1]} lot(s), last {q[-1][1]} lot(s)")
        next_print = (ts // 60_000_000_000 + 1) * 60_000_000_000

spreads.sort()
print(f"\nmedian spread {spreads[len(spreads) // 2]:.2f} points over {len(spreads):,} book updates, traded {volume:,} contracts")
