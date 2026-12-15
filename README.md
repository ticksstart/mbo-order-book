# Rebuild a CME futures order book from MBO data (NQ, ES) in Python

Market-by-order (MBO, also called Level 3 or L3) data has one row per order event: every order added, modified,
cancelled or filled, each with its own exchange order ID. From it you can rebuild the full order book at any
nanosecond, see the queue at each price, and backtest limit orders with realistic fills.

This repo is a small, dependency-light order book builder (`book.py`, under 100 lines) and a runnable example on
**5 minutes of real NQ data**: the open of 7 April 2025, the tariff-shock Monday (`data/`, 7 MB, 508,383 events).

```
pip install polars
python example.py
```

```
2025-04-07 13:34:00.000015 UTC   traded so far: 19,733 contracts
 bid size orders        bid | ask        orders  ask size
        2      1   16913.00 | 16914.75        2         2
        2      2   16912.75 | 16915.00        1         2
        4      2   16911.75 | 16915.25        2         3
        2      2   16911.50 | 16915.50        1         2
        1      1   16911.25 | 16915.75        2         3
queue at the best bid 16913.00: 1 orders, first in line 2 lot(s), last 2 lot(s)
```

(That morning NQ moved hundreds of points a minute and the book was unusually thin: one or two lots per level.)

## Use it in your own code

```python
import polars as pl
from book import Book, F_LAST

book = Book()
for r in pl.read_parquet("data/nq-mbo-2025-04-07-0930-0935.parquet").iter_rows(named=True):
    book.apply(r["action"], r["side"], r["price"], r["size"], r["order_id"])
    if r["flags"] & F_LAST:          # the exchange event is complete: the book is consistent here
        best = book.top(1)
```

`book.top(n)` gives the n best levels per side as (price, size, number of orders).
`book.queue("B", 16913.00)` gives the orders resting at a price, first in line first.
For files with several contracts (outright months and calendar spreads), use `Market`, which keeps one book per symbol.

## The data format

Each row is one order event, as sent by the exchange on the CME Globex MDP 3.0 feed:

| column | meaning |
|---|---|
| `ts_event` | exchange time, nanoseconds since 1970, UTC |
| `ts_recv` | capture time, nanoseconds, UTC |
| `action` | A add, M modify, C cancel, T trade, F fill, R clear book |
| `side` | B bid, A ask, N none |
| `price` | integer in 1e-9 units: divide by 1,000,000,000 |
| `size` | contracts |
| `order_id` | the exchange's own order ID |
| `flags` | 128 = last record of an event, 32 = snapshot record |
| `sequence`, `channel_id`, `instrument_id`, `ts_in_delta` | feed details |
| `symbol` | the contract, for example NQM5 |

How executions appear: a T row for the aggressor, an F row for each resting order it hits, then a C (or M) that
removes the filled size from the book. `book.py` changes the book only on A, M, C and R, so nothing is counted twice.

**About the sample file:** it starts at 9:30:00 New York time with a book snapshot (an R record, then the 2,460 orders
resting at that moment, flag 32), which we computed by replaying the full week file from its Sunday open. Everything
after that is the original event stream for NQM5, unchanged.

## Full weeks and full history

- **A full week free:** the same NQ week (Sunday open to Friday close, overnight included, about 194 million events,
  2.4 GB) and one week for 13 other markets (ES, MNQ, MES, YM, MYM, gold, oil, the dollar, the 10-year note, SPXW and
  Nasdaq-100 options, NVDA): [ticksstart.com/free-week/](https://ticksstart.com/free-week/?utm_source=github&utm_medium=repo&utm_campaign=mbo-order-book)
- **Full history** as weekly Parquet: NQ, MNQ, ES, MES, YM, MYM, gold, oil, bonds, options and 62 US stocks,
  one-time purchase: [ticksstart.com/pricing/](https://ticksstart.com/pricing/?utm_source=github&utm_medium=repo&utm_campaign=mbo-order-book)
- **Buyer questions** (is it unmodified MDP 3.0? how big is NQ? which hours?):
  [ticksstart.com/answers/](https://ticksstart.com/answers/?utm_source=github&utm_medium=repo&utm_campaign=mbo-order-book)

The weekly files have exactly the columns above, so `python example.py your-week.parquet NQM5` works on them as is
(a full week is close to 200 million rows, so in pure Python expect it to take a while: filter one contract and
one session first).

## License

Code: MIT. The sample file in `data/` is shared for testing this code.
