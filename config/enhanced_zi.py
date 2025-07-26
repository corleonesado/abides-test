from Kernel import Kernel
from agent.ExchangeAgent import ExchangeAgent
from agent.ZeroIntelligenceAgent import ZeroIntelligenceAgent
from agent.market_makers.MarketMakerAgent import MarketMakerAgent
from agent.HeuristicBeliefLearningAgent import HeuristicBeliefLearningAgent
from agent.examples.MomentumAgent import MomentumAgent
from model.LatencyModel import LatencyModel
from util.order import LimitOrder
from util.oracle.SparseMeanRevertingOracle import SparseMeanRevertingOracle
from util import util
from util.pcap_exporter import PCAPExporter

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

seed = args.seed
if not seed: 
    seed = int(pd.Timestamp.now().timestamp() * 1000000) % (2**32 - 1)
np.random.seed(seed)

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
        self.log_file = open(self.log_file_path, 'w')
        self.log_file.write("# ITCH-style Market Data Messages Log\n")
        self.log_file.write("# Format: Timestamp | Sender | Recipient | MessageType | Details\n")
        self.log_file.write("# " + "="*80 + "\n")
        print(f"ITCH message logging to: {self.log_file_path}")
    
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
                details.append(f"SYMBOL={getattr(order, 'symbol', 'N/A')}")
                details.append(f"SIDE={'BUY' if getattr(order, 'is_buy_order', None) else 'SELL' if getattr(order, 'is_buy_order', None) is False else 'N/A'}")
                details.append(f"QTY={getattr(order, 'quantity', 'N/A')}")
                details.append(f"PRICE={getattr(order, 'limit_price', 'N/A')}")

        elif msg_type == 'DELETE':
        
        # elif msg_type == 'ORDER_EXECUTED':
            order = msg_body.get('order')
            if order:
                details.append(f"SYMBOL={getattr(order, 'symbol', 'N/A')}")
                details.append(f"EXEC_QTY={getattr(order, 'quantity', 'N/A')}")
                details.append(f"EXEC_PRICE={getattr(order, 'fill_price', getattr(order, 'limit_price', 'N/A'))}")
        
        elif msg_type == 'ORDER_CANCELLED':
            order = msg_body.get('order')
            if order:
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
        self.log_file.close()
        print(f"ITCH message log saved to: {self.log_file_path}")
        print(f"Total messages logged: {self.message_count}")

# Create additional loggers for different message types
class OrderLogger:
    def __init__(self, log_directory):
        if not os.path.exists(log_directory):
            os.makedirs(log_directory)
        
        self.order_file_path = os.path.join(log_directory, "all_orders.log")
        self.order_file = open(self.order_file_path, 'w')
        self.order_file.write("# All Order Activity Log\n")
        self.order_file.write("# Timestamp | Agent | Action | Order Details\n")
        self.order_file.write("# " + "="*80 + "\n")
        self.order_count = 0
        print(f"Order logging to: {self.order_file_path}")
    
    def log_order(self, timestamp, agent_id, agent_name, action, order):
        self.order_count += 1
        ts_str = str(timestamp)
        
        order_details = f"SYMBOL={getattr(order, 'symbol', 'N/A')} | "
        order_details += f"SIDE={'BUY' if getattr(order, 'is_buy_order', None) else 'SELL' if getattr(order, 'is_buy_order', None) is False else 'N/A'} | "
        order_details += f"QTY={getattr(order, 'quantity', 'N/A')} | "
        order_details += f"PRICE={getattr(order, 'limit_price', 'N/A')}"
        
        log_entry = f"{ts_str} | {agent_name}({agent_id}) | {action} | {order_details}"
        self.order_file.write(f"{log_entry}\n")
        self.order_file.flush()
    
    def close(self):
        self.order_file.write(f"\n# Total orders logged: {self.order_count}\n")
        self.order_file.close()
        print(f"Order log saved to: {self.order_file_path}")
        print(f"Total orders logged: {self.order_count}")

# Initialize loggers - they will always create files
itch_logger = ITCHMessageLogger(log_dir)
order_logger = OrderLogger(log_dir)
# Initialize PCAP exporter
pcap_exporter = PCAPExporter(log_dir)
kernel.pcap_exporter = pcap_exporter

# Send an initialization PCAP packet
init_message = {
    'msg': 'ORDER_BOOK_DIRECTORY',
    'order_book_dir': {
        'order_book_id': 70796,
        'instrument': 'AKBNK.E',
        'long_name': 'AKBANK',
        'isin': 'TRAAKBNK91N6',
        'financial_product': 5,
        'trading_currency': 'TRY',
        'price_decimals': 3,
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

def itch_message_interceptor(sender_id, recipient_id, msg, delay=0):
    # Log messages from Exchange (ID 0) to agents
    if sender_id == 0:  # Exchange Agent
        sender_name = "EXCHANGE_AGENT"
        recipient_name = agents[recipient_id].name if recipient_id < len(agents) else f"Agent_{recipient_id}"
        itch_logger.log_message(
            timestamp=kernel.currentTime,
            sender_id=sender_id,
            recipient_id=recipient_id,
            msg_body=msg.body,
            sender_name=sender_name,
            recipient_name=recipient_name
        )
        # Export to PCAP as UDP packet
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
            order_logger.log_order(
                timestamp=kernel.currentTime,
                agent_id=sender_id,
                agent_name=sender_name,
                action=msg.body.get('msg'),
                order=order
            )
            # Export to PCAP as UDP packet
            pcap_exporter.log_message(
                timestamp=kernel.currentTime,
                sender_id=sender_id,
                recipient_id=recipient_id,
                message=msg.body
            )
    # Call original function
    original_sendMessage(sender_id, recipient_id, msg, delay)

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
    # Ensure all loggers are closed
    itch_logger.close()
    order_logger.close()
    pcap_exporter.close()

print("Simulation complete with full logging!")
print(f"Log files saved in: {log_dir}")
print("Files created:")
print(f"  - {log_dir}/itch_messages.log (Exchange->Agent messages)")
print(f"  - {log_dir}/all_orders.log (Agent->Exchange orders)")
print(f"  - Plus standard ABIDES logs if -l parameter was used")


