from Kernel import Kernel
from agent.ExchangeAgent import ExchangeAgent
from agent.ZeroIntelligenceAgent import ZeroIntelligenceAgent
from agent.market_makers.MarketMakerAgent import MarketMakerAgent
from agent.HeuristicBeliefLearningAgent import HeuristicBeliefLearningAgent
from agent.examples.MomentumAgent import MomentumAgent
from model.LatencyModel import LatencyModel
from util.order.LimitOrder import LimitOrder
from util.oracle.SparseMeanRevertingOracle import SparseMeanRevertingOracle
from util import util
from util.pcap_exporter import PCAPExporter
from message.Message import Message

import numpy as np
import pandas as pd
import sys
import os

# Same argument parser as sparse_zi_100
import argparse

parser = argparse.ArgumentParser(description='Detailed options for enhanced sparse_zi config.')
parser.add_argument('-b', '--book_freq', default=None,
                    help='Frequency at which to archive order book for visualization')
parser.add_argument('-c', '--config', required=True,
                    help='Name of config file to execute')
parser.add_argument('-l', '--log_dir', default=None,
                    help='Log directory name (default: unix timestamp at program start)')
parser.add_argument('-n', '--obs_noise', type=float, default=1000000,
                    help='Observation noise variance for zero intelligence agents (sigma^2_n)')
parser.add_argument('-o', '--log_orders', action='store_true',
                    help='Log every order-related action by every agent.')
parser.add_argument('-s', '--seed', type=int, default=None,
                    help='numpy.random.seed() for simulation')
parser.add_argument('-v', '--verbose', action='store_true',
                    help='Maximum verbosity!')
parser.add_argument('--config_help', action='store_true',
                    help='Print argument options for this config file')

args, remaining_args = parser.parse_known_args()

if args.config_help:
  parser.print_help()
  sys.exit()

historical_date = pd.to_datetime('2019-06-28')
midnight = historical_date

log_dir = "log/enhanced_zi"
book_freq = args.book_freq
sigma_n = args.obs_noise
log_orders = args.log_orders

# Create log directory if it doesn't exist
if not os.path.exists(log_dir):
    os.makedirs(log_dir)
    print(f"Created log directory: {log_dir}")
else:
    print(f"Using log directory: {log_dir}")
    print(f"⚠️  WARNING: Previous log files in this directory will be OVERWRITTEN!")
    print(f"   All files (all_orders.log, itch_messages.log, ouch_messages.log, market_data.pcap)")
    print(f"   will be reset and written from scratch for this simulation run.\n")

seed = args.seed
if not seed: 
    # Use timestamp-based seed for uniqueness
    seed = int(pd.Timestamp.now().timestamp() * 1000000) % (2**32 - 1)
np.random.seed(seed)
print(f"Random seed: {seed} (use -s <seed> to reproduce exact results)")

util.silent_mode = not args.verbose
LimitOrder.silent_mode = not args.verbose

print("Enhanced sparse_zi configuration with additional agent types")
print("Configuration seed: {}\n".format(seed))

# Market timing
mkt_open = midnight + pd.to_timedelta('09:30:00')
mkt_close = midnight + pd.to_timedelta('16:00:00')
kernelStartTime = mkt_open
kernelStopTime = mkt_close
# defaultComputationDelay = 1000000000
defaultComputationDelay = 0

# Same symbols setup as sparse_zi_100
symbols = {
    'JPM': {
        'r_bar': 1e5, 
        'kappa': 1.67e-12, 
        'agent_kappa': 1.67e-15, 
        'sigma_s': 0, 
        'fund_vol': 1e-8, 
        'megashock_lambda_a': 2.77778e-13, 
        'megashock_mean': 1e3, 
        'megashock_var': 5e4, 
        'random_state': np.random.RandomState(seed=np.random.randint(low=0, high=2**32, dtype='uint64'))
    }
}

oracle = SparseMeanRevertingOracle(mkt_open, mkt_close, symbols)
kernel = Kernel("Enhanced Base Kernel", random_state=np.random.RandomState(seed=np.random.randint(low=0, high=2**32, dtype='uint64')))

# Agent setup
agent_count = 0
agents = []
agent_types = []
starting_cash = 10000000
symbol = 'JPM'
s = symbols[symbol]

# 1) Exchange Agent (same as sparse_zi_100)
num_exchanges = 1
agents.extend([
    ExchangeAgent(
        j, "Exchange Agent {}".format(j), "ExchangeAgent", 
        mkt_open, mkt_close, [s for s in symbols], 
        log_orders=log_orders, book_freq=book_freq, 
        pipeline_delay=0, computation_delay=0, stream_history=10,
        random_state=np.random.RandomState(seed=np.random.randint(low=0, high=2**32, dtype='uint64'))
    ) for j in range(agent_count, agent_count + num_exchanges)
])
agent_types.extend(["ExchangeAgent" for j in range(num_exchanges)])
agent_count += num_exchanges

# 2) Zero Intelligence Agents (keep original 100 agents exactly as sparse_zi_100)
zi = [(15, 0, 250, 1), (15, 0, 500, 1), (14, 0, 1000, 0.8), (14, 0, 1000, 1), (14, 0, 2000, 0.8), (14, 250, 500, 0.8), (14, 250, 500, 1)]

for i, x in enumerate(zi):
    strat_name = "Type {} [{} <= R <= {}, eta={}]".format(i+1, x[1], x[2], x[3])
    agents.extend([
        ZeroIntelligenceAgent(
            j, "ZI Agent {} {}".format(j, strat_name), "ZeroIntelligenceAgent {}".format(strat_name),
            symbol=symbol, starting_cash=starting_cash,
            sigma_n=sigma_n, r_bar=s['r_bar'], kappa=s['agent_kappa'], sigma_s=s['fund_vol'], 
            q_max=10, sigma_pv=5e6, R_min=x[1], R_max=x[2], eta=x[3], lambda_a=1e-12,
            log_orders=log_orders,
            random_state=np.random.RandomState(seed=np.random.randint(low=0, high=2**32, dtype='uint64'))
        ) for j in range(agent_count, agent_count + x[0])
    ])
    agent_types.extend(["ZeroIntelligenceAgent {}".format(strat_name) for j in range(x[0])])
    agent_count += x[0]

# 3) Add just 2 Market Maker Agents
num_mm = 2
agents.extend([
    MarketMakerAgent(
        j, "Market Maker Agent {}".format(j), "MarketMakerAgent",
        symbol=symbol, starting_cash=starting_cash,
        min_size=500, max_size=1000, subscribe=True, log_orders=log_orders,
        random_state=np.random.RandomState(seed=np.random.randint(low=0, high=2**32, dtype='uint64'))
    ) for j in range(agent_count, agent_count + num_mm)
])
agent_types.extend(["MarketMakerAgent" for j in range(num_mm)])
agent_count += num_mm

# 4) Add just 3 HBL Agents
num_hbl = 3
agents.extend([
    HeuristicBeliefLearningAgent(
        j, "HBL Agent {}".format(j), "HeuristicBeliefLearningAgent",
        symbol=symbol, starting_cash=starting_cash,
        sigma_n=sigma_n, sigma_s=s['fund_vol'], kappa=s['agent_kappa'], r_bar=s['r_bar'],
        q_max=10, sigma_pv=5e4, R_min=0, R_max=100, eta=1, lambda_a=1e-12, L=2,
        log_orders=log_orders,
        random_state=np.random.RandomState(seed=np.random.randint(low=0, high=2**32, dtype='uint64'))
    ) for j in range(agent_count, agent_count + num_hbl)
])
agent_types.extend(["HeuristicBeliefLearningAgent" for j in range(num_hbl)])
agent_count += num_hbl

# 5) Add just 2 Momentum Agents
num_momentum = 2
agents.extend([
    MomentumAgent(
        j, "Momentum Agent {}".format(j), "MomentumAgent",
        symbol=symbol, starting_cash=starting_cash,
        min_size=1, max_size=10, subscribe=True, log_orders=log_orders,
        random_state=np.random.RandomState(seed=np.random.randint(low=0, high=2**32, dtype='uint64'))
    ) for j in range(agent_count, agent_count + num_momentum)
])
agent_types.extend(["MomentumAgent" for j in range(num_momentum)])
agent_count += num_momentum

print("Total agents: {}".format(agent_count))
print("100 ZI agents + 2 MM + 3 HBL + 2 Momentum = {} total".format(agent_count))

########################################################################################################################
# ITCH MESSAGE LOGGER
########################################################################################################################

class ITCHMessageLogger:
    def __init__(self, log_directory, file_name="itch_messages.log"):
        self.log_file = None
        self.message_count = 0
        
        # Use the exact directory path provided
        if not os.path.exists(log_directory):
            os.makedirs(log_directory)
        
        self.log_file_path = os.path.join(log_directory, file_name)
        # Open in 'w' mode to TRUNCATE and overwrite existing file
        self.log_file = open(self.log_file_path, 'w')
        self.log_file.truncate(0)  # Explicitly truncate to ensure file is empty
        self.log_file.write("# ITCH-style Market Data Messages Log\n")
        self.log_file.write("# Format: Timestamp | Sender | Recipient | MessageType | Details\n")
        self.log_file.write("# " + "="*80 + "\n")
        self.log_file.flush()  # Ensure header is written immediately
        print(f"ITCH message logging to: {self.log_file_path} (OVERWRITE mode - previous data will be lost)")
    
    def log_message(self, timestamp, sender_id, recipient_id, msg_body, sender_name="EXCHANGE", recipient_name=None):
        # Always log - no check for self.log_file needed since we always create it
        self.message_count += 1
        msg_type = msg_body.get('msg', 'UNKNOWN')
        ts_str = str(timestamp)
        
        if recipient_name is None:
            recipient_name = f"Agent_{recipient_id}"
        
        log_entry = f"{ts_str} | {sender_name}({sender_id}) -> {recipient_name}({recipient_id}) | {msg_type}"
        
        # Add message-specific details
        details = []
        
        if msg_type == 'ORDER_ACCEPTED':
            order = msg_body.get('order')
            if order:
                details.append(f"ORDER_ID={getattr(order, 'order_id', 'N/A')}")
                details.append(f"SYMBOL={getattr(order, 'symbol', 'N/A')}")
                details.append(f"SIDE={'BUY' if getattr(order, 'is_buy_order', None) else 'SELL' if getattr(order, 'is_buy_order', None) is False else 'N/A'}")
                details.append(f"QTY={getattr(order, 'quantity', 'N/A')}")
                details.append(f"PRICE={getattr(order, 'limit_price', 'N/A')}")

        elif msg_type in ['DELETE', 'ORDER_EXECUTED']:
            order = msg_body.get('order')
            if order:
                details.append(f"ORDER_ID={getattr(order, 'order_id', 'N/A')}")
                details.append(f"SYMBOL={getattr(order, 'symbol', 'N/A')}")
                details.append(f"EXEC_QTY={getattr(order, 'quantity', 'N/A')}")
                details.append(f"EXEC_PRICE={getattr(order, 'fill_price', getattr(order, 'limit_price', 'N/A'))}")
        
        elif msg_type == 'ORDER_CANCELLED':
            order = msg_body.get('order')
            if order:
                details.append(f"ORDER_ID={getattr(order, 'order_id', 'N/A')}")
                details.append(f"SYMBOL={getattr(order, 'symbol', 'N/A')}")
                details.append(f"CANCELLED_QTY={getattr(order, 'quantity', 'N/A')}")
        
        elif msg_type == 'MARKET_DATA':
            symbol = msg_body.get('symbol', 'N/A')
            bids = msg_body.get('bids', [])
            asks = msg_body.get('asks', [])
            last_trade = msg_body.get('last_transaction', None)
            
            details.append(f"SYMBOL={symbol}")
            if bids and len(bids) > 0:
                details.append(f"BID={bids[0][0]}@{bids[0][1]}")
            if asks and len(asks) > 0:
                details.append(f"ASK={asks[0][0]}@{asks[0][1]}")
            if last_trade:
                details.append(f"LAST_TRADE={last_trade}")
        
        if details:
            log_entry += f" | {' | '.join(details)}"
        
        self.log_file.write(f"{log_entry}\n")
        self.log_file.flush()
    
    def close(self):
        # Always close since we always create the file
        self.log_file.write(f"\n# Total messages logged: {self.message_count}\n")
        self.log_file.flush()  # Ensure summary is written before closing
        self.log_file.close()
        print(f"ITCH message log saved to: {self.log_file_path}")
        print(f"Total messages logged: {self.message_count}")

# Create additional loggers for different message types
class OrderLogger:
    def __init__(self, log_directory):
        if not os.path.exists(log_directory):
            os.makedirs(log_directory)
        
        self.order_file_path = os.path.join(log_directory, "all_orders.log")
        # Open in 'w' mode to TRUNCATE and overwrite existing file
        self.order_file = open(self.order_file_path, 'w')
        self.order_file.truncate(0)  # Explicitly truncate to ensure file is empty
        self.order_file.write("# All Order Activity Log\n")
        self.order_file.write("# Timestamp | Agent | Action | Order Details\n")
        self.order_file.write("# " + "="*80 + "\n")
        self.order_file.flush()  # Ensure header is written immediately
        self.order_count = 0
        print(f"Order logging to: {self.order_file_path} (OVERWRITE mode - previous data will be lost)")
    
    def log_order(self, timestamp, agent_id, agent_name, action, order):
        self.order_count += 1
        ts_str = str(timestamp)
        
        order_details = f"ORDER_ID={getattr(order, 'order_id', 'N/A')} | "
        order_details += f"SYMBOL={getattr(order, 'symbol', 'N/A')} | "
        order_details += f"SIDE={'BUY' if getattr(order, 'is_buy_order', None) else 'SELL' if getattr(order, 'is_buy_order', None) is False else 'N/A'} | "
        order_details += f"QTY={getattr(order, 'quantity', 'N/A')} | "
        order_details += f"PRICE={getattr(order, 'limit_price', 'N/A')}"
        
        log_entry = f"{ts_str} | {agent_name}({agent_id}) | {action} | {order_details}"
        self.order_file.write(f"{log_entry}\n")
        self.order_file.flush()
    
    def close(self):
        self.order_file.write(f"\n# Total orders logged: {self.order_count}\n")
        self.order_file.flush()  # Ensure summary is written before closing
        self.order_file.close()
        print(f"Order log saved to: {self.order_file_path}")
        print(f"Total orders logged: {self.order_count}")

# OUCH Message Logger for TCP-style messages
class OUCHMessageLogger:
    def __init__(self, log_directory, file_name="ouch_messages.log"):
        self.log_file = None
        self.message_count = 0
        
        if not os.path.exists(log_directory):
            os.makedirs(log_directory)
        
        self.log_file_path = os.path.join(log_directory, file_name)
        # Open in 'w' mode to TRUNCATE and overwrite existing file
        self.log_file = open(self.log_file_path, 'w')
        self.log_file.truncate(0)  # Explicitly truncate to ensure file is empty
        self.log_file.write("# OUCH-style Order Messages Log (TCP)\n")
        self.log_file.write("# Format: Timestamp | Sender | Recipient | MessageType | Order Details\n")
        self.log_file.write("# " + "="*80 + "\n")
        self.log_file.flush()  # Ensure header is written immediately
        print(f"OUCH message logging to: {self.log_file_path} (OVERWRITE mode - previous data will be lost)")
    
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
        self.log_file.flush()  # Ensure summary is written before closing
        self.log_file.close()
        print(f"OUCH message log saved to: {self.log_file_path}")
        print(f"Total OUCH messages logged: {self.message_count}")

# Live Order Manager for interactive order input
class LiveOrderManager:
    def __init__(self, kernel, agents, order_logger, ouch_logger, pcap_exporter):
        self.kernel = kernel
        self.agents = agents
        self.order_logger = order_logger
        self.ouch_logger = ouch_logger
        self.pcap_exporter = pcap_exporter
        self.user_agent_id = 108  # Updated to match user_agent ID
        self.order_counter = 1000000  # Start user order IDs from 1M
        
        print("Live Order Manager initialized!")
        print("Commands:")
        print("  BUY <symbol> <quantity> <price>  - Place buy order")
        print("  SELL <symbol> <quantity> <price>  - Place sell order")
        print("  CANCEL <order_id>                - Cancel order")
        print("  STATUS                           - Show current market status")
        print("  QUIT                             - Exit simulation")
        print("Type commands during simulation...")
    
    def process_command(self, command):
        """Process user command and create order if valid."""
        try:
            parts = command.strip().upper().split()
            if not parts:
                return False
                
            cmd = parts[0]
            
            if cmd == "QUIT":
                return True  # Signal to exit
            elif cmd == "STATUS":
                self._show_status()
            elif cmd == "BUY" and len(parts) == 4:
                symbol, quantity, price = parts[1], int(parts[2]), float(parts[3])
                self._place_order(symbol, quantity, price, True)
            elif cmd == "SELL" and len(parts) == 4:
                symbol, quantity, price = parts[1], int(parts[2]), float(parts[3])
                self._place_order(symbol, quantity, price, False)
            elif cmd == "CANCEL" and len(parts) == 2:
                order_id = int(parts[1])
                self._cancel_order(order_id)
            else:
                print(f"Invalid command: {command}")
                print("Use: BUY/SELL <symbol> <quantity> <price> or CANCEL <order_id>")
                
        except (ValueError, IndexError) as e:
            print(f"Command error: {e}")
            print("Use: BUY/SELL <symbol> <quantity> <price> or CANCEL <order_id>")
        
        return False
    
    def _place_order(self, symbol, quantity, price, is_buy):
        """Place a live order during simulation."""
        
        # Check current market prices
        if len(self.agents) > 0 and hasattr(self.agents[0], 'order_books') and symbol in self.agents[0].order_books:
            order_book = self.agents[0].order_books[symbol]
            best_bid = order_book.getInsideBids(1)
            best_ask = order_book.getInsideAsks(1)
            
            if best_bid and best_ask:
                best_bid_price = best_bid[0][0] / 100.0  # Convert from cents
                best_ask_price = best_ask[0][0] / 100.0  # Convert from cents
                
                print(f"Current market: Bid={best_bid_price:.2f}, Ask={best_ask_price:.2f}")
                print(f"Your order: {'BUY' if is_buy else 'SELL'} {quantity} {symbol} @ {price}")
                
                # Check if order is reasonable
                if is_buy and price < best_ask_price:
                    print(f"⚠️  WARNING: Your BUY price ({price}) is below current ASK ({best_ask_price:.2f})")
                    print("   This order will likely execute immediately!")
                elif not is_buy and price > best_bid_price:
                    print(f"⚠️  WARNING: Your SELL price ({price}) is above current BID ({best_bid_price:.2f})")
                    print("   This order will likely execute immediately!")
        
        # Create order
        order = LimitOrder(
            agent_id=self.user_agent_id,
            time_placed=self.kernel.currentTime,
            symbol=symbol,
            quantity=quantity,
            is_buy_order=is_buy,
            limit_price=int(price * 100),  # Convert to cents
            order_id=self.order_counter
        )
        
        # Create message
        msg_body = {
            'msg': 'LIMIT_ORDER',
            'order': order
        }
        
        # Send to exchange (agent 0)
        exchange_id = 0
        
        # Note: Logging is handled by itch_message_interceptor when message is sent
        # No need to log here to avoid duplicates
        
        # Send message to exchange (interceptor will log it)
        self.kernel.sendMessage(
            sender_id=self.user_agent_id,
            recipient_id=exchange_id,
            msg=Message(msg_body)
        )
        
        print(f"Placed {'BUY' if is_buy else 'SELL'} order: {quantity} {symbol} @ {price} (ID: {self.order_counter})")
        self.order_counter += 1
    
    def _cancel_order(self, order_id):
        """Cancel a live order."""
        # Create cancel message
        msg_body = {
            'msg': 'CANCEL_ORDER',
            'order_id': order_id
        }
        
        # Send to exchange
        exchange_id = 0
        
        # Log the cancellation
        print(f"Cancelled order ID: {order_id}")
        
        # Send message to exchange
        self.kernel.sendMessage(
            sender_id=self.user_agent_id,
            recipient_id=exchange_id,
            msg=Message(msg_body)
        )
    
    def _show_status(self):
        """Show current market status."""
        if hasattr(self.kernel, 'currentTime') and self.kernel.currentTime:
            print(f"Current time: {self.kernel.currentTime}")
            
            # Show order book if available
            if len(self.agents) > 0 and hasattr(self.agents[0], 'order_books'):
                for symbol, book in self.agents[0].order_books.items():
                    bids = book.getInsideBids(3)
                    asks = book.getInsideAsks(3)
                    print(f"{symbol} - Bids: {bids[:3]}, Asks: {asks[:3]}")
        else:
            print("Simulation not started yet")

# Initialize loggers - they will always create files
itch_logger = ITCHMessageLogger(log_dir)
order_logger = OrderLogger(log_dir)
ouch_logger = OUCHMessageLogger(log_dir)
# Initialize PCAP exporter
pcap_exporter = PCAPExporter(log_dir)
kernel.pcap_exporter = pcap_exporter

# Create USER agent for live orders
from agent.TradingAgent import TradingAgent
from agent.LiveOrderManager import LiveOrderManager as UserLiveOrderManager

user_agent = TradingAgent(
    id=108,  # Use next available ID after existing agents
    name="USER",
    type="USER",
    random_state=np.random.RandomState(seed=9999),
    starting_cash=starting_cash
)

# Add USER agent to agents list so Exchange recognizes it
agents.append(user_agent)
agent_types.append("USER")
agent_count += 1  # Update agent count

print("Total agents: {}".format(agent_count))
print("100 ZI agents + 2 MM + 3 HBL + 2 Momentum + 1 USER = {} total".format(agent_count))

# Initialize Live Order Manager
user_agent_id = agent_count  # Use next available ID
live_order_manager = UserLiveOrderManager(
    kernel=kernel,
    agent_id=108,
    name="USER",
    type="USER",
    random_state=np.random.RandomState(seed=kernel.random_state.randint(low=0, high=2**32)),
    log_dir=log_dir,
    ouch_logger=ouch_logger,
    pcap_exporter=pcap_exporter
)
agents.append(live_order_manager)
agent_types.append("LiveOrderManager")
agent_count += 1
kernel.live_order_manager = live_order_manager

# Ensure the live order manager has an id consistent with its index
if not hasattr(live_order_manager, 'id'):
    live_order_manager.id = len(agents) - 1

# Send an initialization PCAP packet
# Map symbol to order book ID - JPM uses 70796 (can be configured per symbol)
# In a real system, each symbol would have a unique order book ID
init_message = {
    'msg': 'ORDER_BOOK_DIRECTORY',
    'order_book_dir': {
        'order_book_id': 70796,  # Order book ID for JPM symbol
        'instrument': symbol,  # Use the actual symbol being traded (JPM)
        'long_name': f'{symbol} Stock',  # Long name for the symbol
        'isin': f'US{symbol}XXXX',  # Placeholder ISIN (should be real ISIN)
        'financial_product': 1,  # 1 = Equity (not 5 which is for derivatives)
        'trading_currency': 'USD',  # Currency for JPM (USD, not TRY)
        'price_decimals': 2,  # Price decimals (2 for cents, 3 for milli-units)
        'nominal_decimals': 0
    }
}
pcap_exporter.log_message(
    timestamp=kernelStartTime,
    sender_id=0,  # Exchange
    recipient_id=999,  # Broadcast to all
    message=init_message
)

# Force flush the buffer to write the packet immediately
print("Flushing PCAP buffer...")
pcap_exporter.flush()

# Store original kernel sendMessage function
original_sendMessage = kernel.sendMessage

def itch_message_interceptor(*args, **kwargs):
    # Merge positional defaults with keyword overrides
    sender_id = args[0] if len(args) > 0 else None
    recipient_id = args[1] if len(args) > 1 else None
    msg = args[2] if len(args) > 2 else None
    delay = args[3] if len(args) > 3 else 0

    if 'sender' in kwargs:
        sender_id = kwargs['sender']
    if 'sender_id' in kwargs:
        sender_id = kwargs['sender_id']
    if 'recipient' in kwargs:
        recipient_id = kwargs['recipient']
    if 'recipient_id' in kwargs:
        recipient_id = kwargs['recipient_id']
    if 'msg' in kwargs:
        msg = kwargs['msg']
    if 'delay' in kwargs:
        delay = kwargs['delay']

    # If message is None, just forward without logging
    if msg is None:
        return original_sendMessage(sender=sender_id, recipient=recipient_id, msg=msg, delay=delay)
        # Log messages from Exchange (ID 0) to agents
    if sender_id == 0:  # Exchange Agent
        sender_name = "EXCHANGE_AGENT"
        recipient_name = agents[recipient_id].name if recipient_id < len(agents) else f"Agent_{recipient_id}"
        # Log all exchange messages including ORDER_ACCEPTED, ORDER_EXECUTED, ORDER_CANCELLED
        if msg.body.get('msg') in ['ORDER_ACCEPTED', 'ORDER_EXECUTED', 'ORDER_CANCELLED', 'MARKET_DATA']:
            itch_logger.log_message(
                timestamp=kernel.currentTime,
                sender_id=sender_id,
                recipient_id=recipient_id,
                msg_body=msg.body,
                sender_name=sender_name,
                recipient_name=recipient_name
            )
        # Export to PCAP as UDP packet (ITCH messages)
        # Send ALL Exchange messages to PCAP (it will filter internally)
        # This includes: ORDER_ACCEPTED, ORDER_EXECUTED, ORDER_CANCELLED, ORDER_BOOK_DIRECTORY
        pcap_exporter.log_message(
            timestamp=kernel.currentTime,
            sender_id=sender_id,
            recipient_id=recipient_id,
            message=msg.body
        )
    # Also log order-related messages from agents to exchange
    elif recipient_id == 0 and msg.body.get('msg') in ['LIMIT_ORDER', 'MARKET_ORDER', 'CANCEL_ORDER']:
        sender_name = agents[sender_id].name if sender_id < len(agents) else f"Agent_{sender_id}"
        order = msg.body.get('order')
        if order:
            # Log to all_orders.log
            order_logger.log_order(
                timestamp=kernel.currentTime,
                agent_id=sender_id,
                agent_name=sender_name,
                action=msg.body.get('msg'),
                order=order
            )
            # Log to ouch_messages.log ONLY for USER orders (sender_id == 108)
            if sender_id == 108:  # USER orders only
                ouch_logger.log_message(
                    timestamp=kernel.currentTime,
                    sender_id=sender_id,
                    recipient_id=recipient_id,
                    msg_body=msg.body,
                    sender_name="USER",
                    recipient_name="EXCHANGE"
                )
                # Export to PCAP as TCP packet (OUCH messages)
                pcap_exporter.log_message(
                    timestamp=kernel.currentTime,
                    sender_id=sender_id,
                    recipient_id=recipient_id,
                    message=msg.body
                )
    # Call original function with keyword args to match original signature
    original_sendMessage(sender=sender_id, recipient=recipient_id, msg=msg, delay=delay)

# Replace kernel's sendMessage with our interceptor
kernel.sendMessage = itch_message_interceptor

# Same latency setup as sparse_zi_100
latency_rstate = np.random.RandomState(seed=np.random.randint(low=0, high=2**32))

# Use the same latency model as sparse_zi_100
latency = np.random.uniform(low=21000, high=13000000, size=(len(agent_types), len(agent_types)))

for i, t1 in zip(range(latency.shape[0]), agent_types):
    for j, t2 in zip(range(latency.shape[1]), agent_types):
        if j > i:
            if (t1.startswith("ZeroIntelligenceAgent") and t2.startswith("ZeroIntelligenceAgent")):
                latency[i,j] = 1000000000 * 60 * 60 * 24  # 24 hours
        elif i > j:
            latency[i,j] = latency[j,i]
        else:
            latency[i,j] = 0

noise = [0.25, 0.25, 0.20, 0.15, 0.10, 0.05]

# Run the simulation
try:
    kernel.runner(
        agents=agents,
        startTime=kernelStartTime,
        stopTime=kernelStopTime,
        agentLatency=latency,
        latencyNoise=noise,
        defaultComputationDelay=defaultComputationDelay,
        oracle=oracle,
        log_dir=log_dir
    )
finally:
    # Ensure all loggers are closed and flushed
    print("\n" + "="*80)
    print("Closing all loggers and finalizing files...")
    print("="*80)
    itch_logger.close()
    order_logger.close()
    ouch_logger.close()
    pcap_exporter.close()
    print("="*80)
    print("All loggers closed successfully!\n")

print("Simulation complete with full logging!")
print(f"Log files saved in: {log_dir}")
print("Files created:")
print(f"  - {log_dir}/itch_messages.log (Exchange->Agent ITCH messages)")
print(f"  - {log_dir}/ouch_messages.log (Agent->Exchange OUCH messages)")
print(f"  - {log_dir}/all_orders.log (All order activities)")
print(f"  - {log_dir}/market_data.pcap (ITCH UDP + OUCH TCP packets)")
print(f"  - Plus standard ABIDES logs if -l parameter was used")


