#!/usr/bin/env python3
"""
OUCH Logger for ABIDES simulation.
Logs OUCH-style order messages to a dedicated log file.
"""

import os

class OUCHLogger:
    def __init__(self, log_directory, file_name="ouch_messages.log"):
        self.log_file = None
        self.message_count = 0
        
        if not os.path.exists(log_directory):
            os.makedirs(log_directory)
        
        self.log_file_path = os.path.join(log_directory, file_name)
        self.log_file = open(self.log_file_path, 'w')
        self.log_file.write("# OUCH-style Order Messages Log (TCP)\n")
        self.log_file.write("# Format: Timestamp | Sender | Recipient | MessageType | Order Details\n")
        self.log_file.write("# " + "="*80 + "\n")
        print(f"OUCH message logging to: {self.log_file_path}")
    
    def log_message(self, timestamp, sender_id, recipient_id, msg_body, sender_name="AGENT", recipient_name="EXCHANGE"):
        self.message_count += 1
        msg_type = msg_body.get('msg', 'UNKNOWN')
        ts_str = str(timestamp)
        
        log_entry = f"{ts_str} | {sender_name}({sender_id}) -> {recipient_name}({recipient_id}) | {msg_type}"
        
        # Add order-specific details
        details = []
        order = msg_body.get('order')
        if order:
            details.append(f"SYMBOL={getattr(order, 'symbol', 'N/A')}")
            details.append(f"SIDE={'BUY' if getattr(order, 'is_buy_order', None) else 'SELL' if getattr(order, 'is_buy_order', None) is False else 'N/A'}")
            details.append(f"QTY={getattr(order, 'quantity', 'N/A')}")
            details.append(f"PRICE={getattr(order, 'limit_price', 'N/A')}")
            details.append(f"ORDER_ID={getattr(order, 'order_id', 'N/A')}")
        
        if details:
            log_entry += f" | {' | '.join(details)}"
        
        self.log_file.write(f"{log_entry}\n")
        self.log_file.flush()
    
    def close(self):
        self.log_file.write(f"\n# Total OUCH messages logged: {self.message_count}\n")
        self.log_file.close()
        print(f"OUCH message log saved to: {self.log_file_path}")
        print(f"Total OUCH messages logged: {self.message_count}")


