"""Rebuild a CME futures order book from market-by-order (MBO) rows.

Works with the weekly Parquet files from ticksstart.com (and any MBO data with the same columns):
ts_event, action, side, price, size, order_id, flags, symbol.

    action  A add · M modify · C cancel · T trade · F fill · R clear book
    side    B bid · A ask · N none
    price   integer, 1e-9 units (divide by 1e9 for the real price)
    flags   128 = last message of an exchange event: read the book only on these rows
"""
from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field

PRICE_SCALE = 1_000_000_000
F_LAST = 128       # last record of an event: the book is consistent after it
F_SNAPSHOT = 32    # record comes from a book snapshot (start of a session / file)


@dataclass
class Order:
    side: str
    price: int
    size: int


@dataclass
class Book:
    """One instrument. Orders keyed by exchange order ID; price levels keep their orders in queue order."""
    orders: dict[int, Order] = field(default_factory=dict)
    levels: dict[str, dict[int, dict[int, None]]] = field(default_factory=lambda: {"B": defaultdict(dict), "A": defaultdict(dict)})

    def clear(self) -> None:
        self.orders.clear()
        self.levels = {"B": defaultdict(dict), "A": defaultdict(dict)}

    def _remove(self, oid: int) -> Order | None:
        o = self.orders.pop(oid, None)
        if o is not None:
            lvl = self.levels[o.side][o.price]
            lvl.pop(oid, None)
            if not lvl:
                del self.levels[o.side][o.price]
        return o

    def apply(self, action: str, side: str, price: int, size: int, oid: int) -> None:
        if action == "R":
            self.clear()
        elif action == "A":
            if side in ("B", "A"):
                self.orders[oid] = Order(side, price, size)
                self.levels[side][price][oid] = None          # joins the back of the queue
        elif action == "C":
            o = self.orders.get(oid)
            if o is not None:
                o.size -= size
                if o.size <= 0:
                    self._remove(oid)
        elif action == "M":
            o = self.orders.get(oid)
            if o is None:                                        # modify of an order we never saw: treat as add
                self.apply("A", side, price, size, oid)
            elif o.price != price or size > o.size:              # new price or bigger size: back of the queue
                self._remove(oid)
                self.apply("A", side, price, size, oid)
            else:                                                # smaller size at the same price keeps its place
                o.size = size
        # T (trade) and F (fill) only report executions: the book itself changes with the C / M that follow.

    def top(self, n: int = 1) -> dict[str, list[tuple[float, int, int]]]:
        """n best levels per side as (price, total size, number of orders)."""
        out = {}
        for s, rev in (("B", True), ("A", False)):
            px = sorted(self.levels[s], reverse=rev)[:n]
            out[s] = [(p / PRICE_SCALE, sum(self.orders[i].size for i in self.levels[s][p]), len(self.levels[s][p])) for p in px]
        return out

    def queue(self, side: str, price: float) -> list[tuple[int, int]]:
        """Orders resting at one price, first in line first: (order_id, size)."""
        p = round(price * PRICE_SCALE)
        return [(i, self.orders[i].size) for i in self.levels[side].get(p, {})]


class Market:
    """Books for every symbol in a file (outright months and calendar spreads)."""

    def __init__(self) -> None:
        self.books: dict[str, Book] = defaultdict(Book)

    def apply_row(self, r: dict) -> Book:
        b = self.books[r["symbol"]]
        b.apply(r["action"], r["side"], r["price"], r["size"], r["order_id"])
        return b
