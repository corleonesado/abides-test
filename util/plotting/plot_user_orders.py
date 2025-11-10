#!/usr/bin/env python3
"""
Simple plotting script for USER orders in ABIDES simulation.
Creates charts showing USER order activity and market impact.
"""

import pandas as pd
import matplotlib.pyplot as plt
import matplotlib.dates as mdates
from datetime import datetime
import re
import argparse
import sys

def parse_order_log(log_file):
    """Parse the all_orders.log file and extract USER orders."""
    user_orders = []
    
    with open(log_file, 'r') as f:
        for line in f:
            if 'USER(108)' in line and 'LIMIT_ORDER' in line:
                # Parse the log line
                # Format: timestamp | USER(108) | LIMIT_ORDER | SYMBOL=JPM | SIDE=BUY/SELL | QTY=X | PRICE=Y
                parts = line.strip().split(' | ')
                if len(parts) >= 7:
                    timestamp_str = parts[0]
                    side = parts[4].split('=')[1] if 'SIDE=' in parts[4] else 'UNKNOWN'
                    qty = int(parts[5].split('=')[1]) if 'QTY=' in parts[5] else 0
                    price = int(parts[6].split('=')[1]) if 'PRICE=' in parts[6] else 0
                    
                    # Convert timestamp
                    try:
                        timestamp = pd.to_datetime(timestamp_str)
                        user_orders.append({
                            'timestamp': timestamp,
                            'side': side,
                            'quantity': qty,
                            'price': price / 100.0,  # Convert from cents to dollars
                            'value': (qty * price) / 100.0  # Total value in dollars
                        })
                    except:
                        continue
    
    return pd.DataFrame(user_orders)

def create_user_orders_chart(df, output_file):
    """Create a comprehensive chart showing USER order activity."""
    
    if df.empty:
        print("No USER orders found in the log file.")
        return
    
    # Create figure with subplots
    fig, axes = plt.subplots(3, 1, figsize=(15, 12))
    fig.suptitle('USER Order Activity Analysis', fontsize=16, fontweight='bold')
    
    # Plot 1: Order Timeline
    ax1 = axes[0]
    buy_orders = df[df['side'] == 'BUY']
    sell_orders = df[df['side'] == 'SELL']
    
    if not buy_orders.empty:
        ax1.scatter(buy_orders['timestamp'], buy_orders['price'], 
                   color='green', alpha=0.7, s=50, label='BUY Orders')
    
    if not sell_orders.empty:
        ax1.scatter(sell_orders['timestamp'], sell_orders['price'], 
                   color='red', alpha=0.7, s=50, label='SELL Orders')
    
    ax1.set_ylabel('Price ($)', fontsize=12)
    ax1.set_title('USER Order Prices Over Time', fontsize=14)
    ax1.legend()
    ax1.grid(True, alpha=0.3)
    
    # Plot 2: Order Quantities
    ax2 = axes[1]
    if not buy_orders.empty:
        ax2.scatter(buy_orders['timestamp'], buy_orders['quantity'], 
                   color='green', alpha=0.7, s=50, label='BUY Orders')
    
    if not sell_orders.empty:
        ax2.scatter(sell_orders['timestamp'], sell_orders['quantity'], 
                   color='red', alpha=0.7, s=50, label='SELL Orders')
    
    ax2.set_ylabel('Quantity', fontsize=12)
    ax2.set_title('USER Order Quantities Over Time', fontsize=14)
    ax2.legend()
    ax2.grid(True, alpha=0.3)
    
    # Plot 3: Order Values
    ax3 = axes[2]
    if not buy_orders.empty:
        ax3.scatter(buy_orders['timestamp'], buy_orders['value'], 
                   color='green', alpha=0.7, s=50, label='BUY Orders')
    
    if not sell_orders.empty:
        ax3.scatter(sell_orders['timestamp'], sell_orders['value'], 
                   color='red', alpha=0.7, s=50, label='SELL Orders')
    
    ax3.set_ylabel('Order Value ($)', fontsize=12)
    ax3.set_xlabel('Time', fontsize=12)
    ax3.set_title('USER Order Values Over Time', fontsize=14)
    ax3.legend()
    ax3.grid(True, alpha=0.3)
    
    # Format x-axis for all subplots
    for ax in axes:
        ax.xaxis.set_major_formatter(mdates.DateFormatter('%H:%M'))
        ax.xaxis.set_major_locator(mdates.HourLocator(interval=1))
        plt.setp(ax.xaxis.get_majorticklabels(), rotation=45)
    
    plt.tight_layout()
    plt.savefig(output_file, dpi=300, bbox_inches='tight')
    print(f"Chart saved to: {output_file}")
    
    # Print summary statistics
    print("\n" + "="*50)
    print("USER ORDER SUMMARY")
    print("="*50)
    print(f"Total Orders: {len(df)}")
    print(f"BUY Orders: {len(buy_orders)}")
    print(f"SELL Orders: {len(sell_orders)}")
    print(f"Total Quantity: {df['quantity'].sum():,}")
    print(f"Total Value: ${df['value'].sum():,.2f}")
    print(f"Average Order Size: {df['quantity'].mean():.0f}")
    print(f"Average Order Value: ${df['value'].mean():,.2f}")
    print(f"Price Range: ${df['price'].min():.2f} - ${df['price'].max():.2f}")

def main():
    parser = argparse.ArgumentParser(description='Plot USER orders from ABIDES simulation')
    parser.add_argument('log_file', help='Path to all_orders.log file')
    parser.add_argument('-o', '--output', default='user_orders_chart.png', 
                       help='Output chart file (default: user_orders_chart.png)')
    
    args = parser.parse_args()
    
    print(f"Parsing USER orders from: {args.log_file}")
    df = parse_order_log(args.log_file)
    
    if not df.empty:
        create_user_orders_chart(df, args.output)
    else:
        print("No USER orders found in the log file.")

if __name__ == "__main__":
    main()

