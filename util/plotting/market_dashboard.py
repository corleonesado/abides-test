#!/usr/bin/env python3
"""
Market dashboard plotting with USER order overlays.

Inputs:
- itch_messages.log: parsed for best bid/ask (top-of-book), spread, midprice
- all_orders.log: parsed for USER(108) orders (BUY/SELL), overlaid on midprice

Output:
- A PNG with multiple panels: midprice (+ USER markers), spread, size imbalance,
  USER order flow by time.
"""

from __future__ import annotations

import argparse
import re
from dataclasses import dataclass
from typing import List, Optional

import matplotlib.pyplot as plt
import matplotlib.dates as mdates
import pandas as pd


@dataclass
class TopOfBook:
    timestamp: pd.Timestamp
    best_bid_price_cents: int
    best_bid_size: int
    best_ask_price_cents: int
    best_ask_size: int


def parse_itch_market_data(itch_log_path: str) -> pd.DataFrame:
    """Parse top-of-book from itch_messages.log MARKET_DATA lines.

    Expected snippet examples in lines:
    2019-06-28 10:01:38.868905629 | ... | MARKET_DATA | SYMBOL=JPM | bids=[(100946, 272), ...], asks=[(100970, 270), ...], last_transaction=100970, ...
    """
    # Regex to capture timestamp, first bid tuple, first ask tuple
    # Flexible to whitespace and possible extra fields
    ts_re = r"^(?P<ts>\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}\.\d{6,9})"
    # Pattern A: bids=[(price,size)...], asks=[(price,size)...]
    bid_re_a = r"bids=\[\((?P<bbp>\d+),\s*(?P<bbs>\d+)\)"
    ask_re_a = r"asks=\[\((?P<bap>\d+),\s*(?P<bas>\d+)\)"
    pat_a = re.compile(ts_re + r".*MARKET_DATA.*" + bid_re_a + r".*" + ask_re_a)
    # Pattern B: BID=price@size | ASK=price@size
    bid_re_b = r"BID=(?P<bbp2>\d+)@(?P<bbs2>\d+)"
    ask_re_b = r"ASK=(?P<bap2>\d+)@(?P<bas2>\d+)"
    pat_b = re.compile(ts_re + r".*MARKET_DATA.*" + bid_re_b + r".*" + ask_re_b)

    records: List[TopOfBook] = []
    with open(itch_log_path, 'r') as f:
        for line in f:
            if 'MARKET_DATA' not in line:
                continue
            m = pat_a.search(line)
            m2 = pat_b.search(line) if not m else None
            if not m and not m2:
                continue
            try:
                if m:
                    ts = pd.to_datetime(m.group('ts'))
                    bbp = int(m.group('bbp'))
                    bbs = int(m.group('bbs'))
                    bap = int(m.group('bap'))
                    bas = int(m.group('bas'))
                else:
                    ts = pd.to_datetime(m2.group('ts'))
                    bbp = int(m2.group('bbp2'))
                    bbs = int(m2.group('bbs2'))
                    bap = int(m2.group('bap2'))
                    bas = int(m2.group('bas2'))
                records.append(TopOfBook(ts, bbp, bbs, bap, bas))
            except Exception:
                continue

    if not records:
        return pd.DataFrame(columns=['timestamp', 'midprice', 'spread', 'imbalance', 'bbp', 'bap', 'bbs', 'bas'])

    df = pd.DataFrame([
        {
            'timestamp': r.timestamp,
            'bbp': r.best_bid_price_cents,
            'bbs': r.best_bid_size,
            'bap': r.best_ask_price_cents,
            'bas': r.best_ask_size,
        }
        for r in records
    ])
    # Derived metrics
    df['midprice'] = (df['bbp'] + df['bap']) / 2.0 / 100.0
    df['spread'] = (df['bap'] - df['bbp']) / 100.0
    denom = (df['bas'] + df['bbs']).replace(0, pd.NA)
    df['imbalance'] = (df['bas'] / denom).astype(float)  # ask size fraction
    return df.sort_values('timestamp').reset_index(drop=True)


def parse_user_orders(all_orders_path: str) -> pd.DataFrame:
    """Parse USER orders from all_orders.log.

    Lines look like:
    2019-06-28 ... | USER(108) | LIMIT_ORDER | SYMBOL=JPM | SIDE=BUY | QTY=100 | PRICE=102000
    """
    rows = []
    with open(all_orders_path, 'r') as f:
        for line in f:
            if 'USER(108)' not in line:
                continue
            if 'LIMIT_ORDER' not in line and 'MARKET_ORDER' not in line:
                continue
            parts = [p.strip() for p in line.strip().split(' | ')]
            if len(parts) < 7:
                continue
            try:
                ts = pd.to_datetime(parts[0])
                side = parts[4].split('=')[1]
                qty = int(parts[5].split('=')[1])
                price_cents = int(parts[6].split('=')[1])
                rows.append({'timestamp': ts, 'side': side, 'qty': qty, 'price': price_cents / 100.0})
            except Exception:
                continue
    return pd.DataFrame(rows).sort_values('timestamp') if rows else pd.DataFrame(columns=['timestamp','side','qty','price'])


def plot_dashboard(mkt: pd.DataFrame, user: pd.DataFrame, out_png: str, title: Optional[str] = None) -> None:
    fig, axes = plt.subplots(5, 1, figsize=(14, 18), sharex=True,
                             gridspec_kw={'height_ratios': [3, 1.2, 1.2, 0.6, 1.5]})

    # Panel 1: Midprice with USER orders overlaid
    axes[0].plot(mkt['timestamp'], mkt['midprice'], color='black', linewidth=0.9, label='Mid price')
    # Overlay user orders
    if not user.empty:
        buys = user[user['side'] == 'BUY']
        sells = user[user['side'] == 'SELL']
        if not buys.empty:
            axes[0].scatter(buys['timestamp'], buys['price'], s=30, c='green', marker='^', label='USER BUY')
        if not sells.empty:
            axes[0].scatter(sells['timestamp'], sells['price'], s=30, c='red', marker='v', label='USER SELL')
    axes[0].set_ylabel('Mid-price ($)')
    axes[0].legend(loc='upper left')
    axes[0].grid(alpha=0.2)
    if title:
        axes[0].set_title(title)

    # Panel 2: Spread
    axes[1].bar(mkt['timestamp'], mkt['spread'], width=0.0003, color='black')
    axes[1].set_ylabel('Spread ($)')
    axes[1].grid(axis='y', alpha=0.2)

    # Panel 3: Size imbalance (ask size fraction)
    axes[2].plot(mkt['timestamp'], mkt['imbalance'], color='black', linewidth=0.6)
    axes[2].set_ylabel('Ask size fraction')
    axes[2].set_ylim(0, 1)
    axes[2].grid(alpha=0.2)

    # Panel 4: Empty panel reserved for liquidity events (placeholder)
    axes[3].legend(['No events'], loc='upper right')
    axes[3].get_yaxis().set_visible(False)

    # Panel 5: USER order flow (quantity bars signed by side)
    if not user.empty:
        qty_signed = user.assign(qty_signed=user.apply(lambda r: r['qty'] if r['side']=='BUY' else -r['qty'], axis=1))
        axes[4].bar(qty_signed['timestamp'], qty_signed['qty_signed'], width=0.0005,
                    color=qty_signed['qty_signed'].apply(lambda x: 'green' if x>0 else 'red'))
    axes[4].set_ylabel('USER flow (qty)')
    axes[4].set_xlabel('Time')
    axes[4].grid(axis='y', alpha=0.2)

    # X axis formatting
    for ax in axes:
        ax.xaxis.set_major_formatter(mdates.DateFormatter('%H:%M'))
        ax.xaxis.set_major_locator(mdates.HourLocator(interval=1))
    plt.setp(axes[-1].xaxis.get_majorticklabels(), rotation=45)

    plt.tight_layout()
    plt.savefig(out_png, dpi=200, bbox_inches='tight')
    print(f"Dashboard saved to: {out_png}")


def main() -> None:
    p = argparse.ArgumentParser(description='Market dashboard with USER order overlays')
    p.add_argument('--itch-log', required=True, help='Path to itch_messages.log')
    p.add_argument('--orders-log', required=True, help='Path to all_orders.log')
    p.add_argument('-o', '--output', default='market_dashboard.png', help='Output PNG file')
    p.add_argument('-t', '--title', default='ABIDES Market Dashboard')
    args = p.parse_args()

    mkt = parse_itch_market_data(args.itch_log)
    if mkt.empty:
        raise SystemExit('No MARKET_DATA found in itch log; cannot build dashboard.')
    user = parse_user_orders(args.orders_log)

    plot_dashboard(mkt, user, args.output, args.title)


if __name__ == '__main__':
    main()


