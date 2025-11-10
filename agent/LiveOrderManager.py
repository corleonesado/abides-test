#!/usr/bin/env python3
"""
Live Order Manager for ABIDES simulation.
Handles interactive user order input during simulation.
"""

import os
import pandas as pd
from util.order.LimitOrder import LimitOrder
from util.order.MarketOrder import MarketOrder
from message.Message import Message

class LiveOrderManager:
    def __init__(self, kernel, agent_id, name, type, random_state, log_dir, ouch_logger, pcap_exporter):
        self.kernel = kernel
        self.user_agent_id = agent_id
        self.name = name
        self.type = type
        self.random_state = random_state
        self.log_dir = log_dir
        self.ouch_logger = ouch_logger
        self.pcap_exporter = pcap_exporter
        self.order_counter = 1000000  # Start user order IDs from 1M
        
        print("Live Order Manager initialized!")
        print("Commands:")
        print("  BUY <symbol> <quantity> [price]   - Place limit buy order (price optional, uses market ask if omitted)")
        print("  SELL <symbol> <quantity> [price] - Place limit sell order (price optional, uses market bid if omitted)")
        print("  MKT BUY <symbol> <quantity>      - Place market buy order (sweeps through ask side)")
        print("  MKT SELL <symbol> <quantity>     - Place market sell order (sweeps through bid side)")
        print("  CANCEL <order_id>                - Cancel order")
        print("  STATUS                           - Show current market status")
        print("  QUIT                             - Exit simulation")
        print("Type commands during simulation...")
    
    def process_command(self, command):
        """Process user command and create order if valid."""
        print(f" DEBUG: Processing command: '{command}'")
        try:
            parts = command.strip().upper().split()
            if not parts:
                return False
                
            cmd = parts[0]
            print(f" DEBUG: Command parts: {parts}")
            
            if cmd == "QUIT":
                return True  # Signal to exit
            elif cmd == "STATUS":
                self._show_status()
            elif cmd == "MKT" and len(parts) >= 4:
                # Market order: MKT BUY/SELL symbol quantity
                side_cmd = parts[1]
                symbol = parts[2]
                quantity = int(parts[3])
                if side_cmd == "BUY":
                    self._place_market_order(symbol, quantity, True)
                elif side_cmd == "SELL":
                    self._place_market_order(symbol, quantity, False)
                else:
                    print(f"Invalid market order: {command}")
                    print("Use: MKT BUY/SELL <symbol> <quantity>")
            elif cmd == "BUY" and len(parts) >= 3:
                symbol = parts[1]
                quantity = int(parts[2])
                # Price is optional - if not provided, use market ask price (limit order at market)
                if len(parts) == 4:
                    price = float(parts[3])
                else:
                    price = None  # Will be set to market price in _place_order
                self._place_order(symbol, quantity, price, True)
            elif cmd == "SELL" and len(parts) >= 3:
                symbol = parts[1]
                quantity = int(parts[2])
                # Price is optional - if not provided, use market bid price (limit order at market)
                if len(parts) == 4:
                    price = float(parts[3])
                else:
                    price = None  # Will be set to market price in _place_order
                self._place_order(symbol, quantity, price, False)
            elif cmd == "CANCEL" and len(parts) == 2:
                order_id = int(parts[1])
                self._cancel_order(order_id)
            else:
                print(f"Invalid command: {command}")
                print("Use: BUY/SELL <symbol> <quantity> [price] or MKT BUY/SELL <symbol> <quantity>")
                print("     or CANCEL <order_id>")
                print("     (price is optional - uses market price if omitted for limit orders)")
                
        except (ValueError, IndexError) as e:
            print(f"Command error: {e}")
            print("Use: BUY/SELL <symbol> <quantity> <price> or CANCEL <order_id>")
        
        return False
    
    def _place_order(self, symbol, quantity, price, is_buy):
        """Place a live order during simulation.
        
        Args:
            symbol: Trading symbol
            quantity: Order quantity
            price: Order price (None = use market price)
            is_buy: True for buy, False for sell
        """
        # Get current market prices
        market_price = None
        if hasattr(self.kernel, 'agents') and len(self.kernel.agents) > 0:
            exchange_agent = self.kernel.agents[0]
            if hasattr(exchange_agent, 'order_books') and symbol in exchange_agent.order_books:
                order_book = exchange_agent.order_books[symbol]
                best_bid = order_book.getInsideBids(1)
                best_ask = order_book.getInsideAsks(1)
                
                if best_bid and best_ask:
                    best_bid_price = best_bid[0][0] / 100.0  # Convert from cents
                    best_ask_price = best_ask[0][0] / 100.0  # Convert from cents
                    
                    print(f"Current market: Bid={best_bid_price:.2f}, Ask={best_ask_price:.2f}")
                    
                    # If price not provided, use market price
                    if price is None:
                        if is_buy:
                            # For BUY, use best ASK (market price for immediate execution)
                            price = best_ask_price
                            market_price = best_ask_price
                            print(f" Using market ASK price: {price:.2f} (will execute immediately)")
                        else:
                            # For SELL, use best BID (market price for immediate execution)
                            price = best_bid_price
                            market_price = best_bid_price
                            print(f" Using market BID price: {price:.2f} (will execute immediately)")
                    else:
                        # Price was provided, show warnings if needed
                        if is_buy and price < best_ask_price:
                            print(f"  WARNING: Your BUY price ({price:.2f}) is below current ASK ({best_ask_price:.2f})")
                            print("   This order will likely execute immediately!")
                        elif not is_buy and price > best_bid_price:
                            print(f"  WARNING: Your SELL price ({price:.2f}) is above current BID ({best_bid_price:.2f})")
                            print("   This order will likely execute immediately!")
                else:
                    # No market data available
                    if price is None:
                        print(f" ERROR: No market data available for {symbol}. Please specify a price.")
                        return
                    else:
                        print(f" WARNING: Limited market data for {symbol}. Using your specified price: {price:.2f}")
            else:
                # Order book not found
                if price is None:
                    print(f" ERROR: Symbol {symbol} not found. Please specify a price.")
                    return
        else:
            # Exchange agent not found
            if price is None:
                print(f" ERROR: Exchange not available. Please specify a price.")
                return
        
        print(f"Your order: {'BUY' if is_buy else 'SELL'} {quantity} {symbol} @ {price:.2f}")
        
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
            sender=self.user_agent_id,
            recipient=exchange_id,
            msg=Message(msg_body)
        )
        
        print(f"Placed {'BUY' if is_buy else 'SELL'} limit order: {quantity} {symbol} @ {price:.2f} (ID: {self.order_counter})")
        self.order_counter += 1
    
    def _place_market_order(self, symbol, quantity, is_buy):
        """Place a market order that sweeps through the order book."""
        print(f"\n Placing MARKET {'BUY' if is_buy else 'SELL'} order: {quantity} {symbol}")
        
        # Show current market prices
        if hasattr(self.kernel, 'agents') and len(self.kernel.agents) > 0:
            exchange_agent = self.kernel.agents[0]
            if hasattr(exchange_agent, 'order_books') and symbol in exchange_agent.order_books:
                order_book = exchange_agent.order_books[symbol]
                best_bid = order_book.getInsideBids(1)
                best_ask = order_book.getInsideAsks(1)
                
                if best_bid and best_ask:
                    best_bid_price = best_bid[0][0] / 100.0  # Convert from cents
                    best_ask_price = best_ask[0][0] / 100.0  # Convert from cents
                    
                    print(f"   Current market: Bid={best_bid_price:.2f}, Ask={best_ask_price:.2f}")
                    print(f"   MARKET ORDER: Will sweep through {'ASK' if is_buy else 'BID'} side until filled")
                    print(f"   This may execute at multiple price levels!")
                else:
                    print(f"   WARNING: Limited market data for {symbol}")
            else:
                print(f" ERROR: Symbol {symbol} not found.")
                return
        else:
            print(f" ERROR: Exchange not available.")
            return
        
        # Create market order
        order = MarketOrder(
            agent_id=self.user_agent_id,
            time_placed=self.kernel.currentTime,
            symbol=symbol,
            quantity=quantity,
            is_buy_order=is_buy,
            order_id=self.order_counter
        )
        
        # Create message
        msg_body = {
            'msg': 'MARKET_ORDER',
            'order': order
        }
        
        # Send to exchange (agent 0)
        exchange_id = 0
        
        # Note: Logging is handled by itch_message_interceptor when message is sent
        # No need to log here to avoid duplicates
        
        # Send message to exchange (interceptor will log it)
        self.kernel.sendMessage(
            sender=self.user_agent_id,
            recipient=exchange_id,
            msg=Message(msg_body)
        )
        
        print(f"   MARKET {'BUY' if is_buy else 'SELL'} order placed: {quantity} {symbol} (ID: {self.order_counter})")
        print(f"   This order will sweep through the order book at all available price levels!\n")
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
            sender=self.user_agent_id,
            recipient=exchange_id,
            msg=Message(msg_body)
        )
    
    def _show_status(self):
        """Show current market status."""
        if hasattr(self.kernel, 'currentTime') and self.kernel.currentTime:
            print(f"Current time: {self.kernel.currentTime}")
            
            # Show order book if available
            if hasattr(self.kernel, 'agents') and len(self.kernel.agents) > 0:
                exchange_agent = self.kernel.agents[0]
                if hasattr(exchange_agent, 'order_books'):
                    for symbol, book in exchange_agent.order_books.items():
                        bids = book.getInsideBids(3)
                        asks = book.getInsideAsks(3)
                        print(f"{symbol} - Bids: {bids[:3]}, Asks: {asks[:3]}")
        else:
            print("Simulation not started yet")
    
    def kernelInitializing(self, kernel):
        """Called by kernel during initialization."""
        pass
    
    def kernelStarting(self, startTime, marketName=None, log_dir=None):
        """Called by kernel when simulation starts."""
        pass
    
    def getWakeFrequency(self):
        """Return wake frequency for this agent."""
        return pd.Timedelta('1s')  # Wake every second to check for commands

    def receiveMessage(self, currentTime, message):
        """Handle messages received from other agents."""
        # LiveOrderManager doesn't need to handle incoming messages
        # It only sends orders to the exchange
        pass

    def kernelStopping(self):
        """Called by kernel when simulation stops."""
        pass
    
    def kernelTerminating(self):
        
        pass