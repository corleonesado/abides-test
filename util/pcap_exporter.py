import struct
import socket
import time
import os
from datetime import datetime
from typing import Dict, List, Tuple, Any
import pandas as pd
import numpy as np
import re


class PCAPExporter:
    """
    PCAP Exporter for ABIDES market data messages with MoldUDP64 protocol support.
    Creates UDP packets from market data and saves them to PCAP format using MoldUDP64.
    """
    
    # Constants
    AKBANK_ORDER_BOOK_ID = 70796
    DEFAULT_ORDER_ID = 123
    
    # Symbol to Order Book ID mapping
    # Each symbol should have a unique order book ID
    SYMBOL_TO_ORDER_BOOK_ID = {
        'JPM': 70796,  # Default for JPM (can be changed per config)
        'AKBNK.E': 70796,  # AKBANK example
    }
    
    def __init__(self, log_directory: str, file_name: str = "market_data.pcap"):
        """
        Initialize PCAP exporter.
        
        Args:
            log_directory: Directory to save PCAP file
            file_name: Name of the PCAP file
        """
        self.log_directory = log_directory
        self.file_name = file_name
        self.pcap_file_path = os.path.join(log_directory, file_name)
        
        if not os.path.exists(log_directory):
            os.makedirs(log_directory)
        
        # Open in 'wb' mode to TRUNCATE and overwrite existing file
        self.pcap_file = open(self.pcap_file_path, 'wb')
        self.pcap_file.truncate(0)  # Explicitly truncate to ensure file is empty
        self._write_pcap_header()
        self.pcap_file.flush()  # Ensure header is written immediately
        print(f"PCAP file: {self.pcap_file_path} (OVERWRITE mode - previous data will be lost)")
        
        self.packet_count = 0
        self.message_count = 0
        
        self.base_port = 21001
        self.exchange_ip = "192.168.1.100"
        self.agent_base_ip = "233.113.216.71"
        
        # MoldUDP64 specific fields
        self.session_id = "SESSION01"  # Session identifier (10 bytes)
        self.sequence_number = 1  # Sequence number for messages (8 bytes)
        
        self.last_seconds_message = 0  # Track last second we sent a T message
        self.seconds_messages_enabled = True  # Enable/disable seconds messages

        self._msg_buffer = []
        self._buffer_timestamp = None
        
        # Track last MoldUDP64 packet send time for heartbeat (simulation time)
        self._last_moldudp64_sent = None
        self.last_heartbeat_sent = 0  # Track last heartbeat interval we sent
        self.heartbeat_enabled = True  # Enable/disable heartbeats
        self.heartbeat_interval = 0.1  # Heartbeat interval in seconds (100ms)

        print(f"PCAP exporter initialized: {self.pcap_file_path}")
    
    def _write_pcap_header(self):
        """Write PCAP file header."""
        # PCAP Global Header (24 bytes)
        magic_number = 0xA1B2C3D4
        version_major = 2
        version_minor = 4
        timezone = 0
        timestamp_accuracy = 0
        snapshot_length = 65535
        link_layer_type = 1
        
        header = struct.pack('<IHHiIII', 
                           magic_number, version_major, version_minor,
                           timezone, timestamp_accuracy, snapshot_length,
                           link_layer_type)
        self.pcap_file.write(header)
    
    def _write_packet_header(self, timestamp: float, packet_length: int):
        """Write PCAP packet header."""
        # PCAP Packet Header (16 bytes)
        ts_sec = int(timestamp)
        ts_usec = int((timestamp - ts_sec) * 1000000)
        captured_length = packet_length
        original_length = packet_length
        
        header = struct.pack('<IIII', ts_sec, ts_usec, captured_length, original_length)
        self.pcap_file.write(header)
    
    def _create_ethernet_header(self, src_mac: str, dst_mac: str):
        """Create Ethernet header."""
        src_bytes = bytes.fromhex(src_mac.replace(':', ''))
        dst_bytes = bytes.fromhex(dst_mac.replace(':', ''))
        eth_type = 0x0800
        return dst_bytes + src_bytes + struct.pack('>H', eth_type)
    
    def _create_ip_header(self, src_ip: str, dst_ip: str, payload_length: int, protocol: int = 17):
        """Create IP header."""
        version_ihl = 0x45  # IPv4, 5 words header length
        tos = 0
        if protocol == 17:  # UDP
            total_length = 20 + 8 + payload_length  # IP header + UDP header + payload
        elif protocol == 6:  # TCP
            total_length = 20 + 20 + payload_length  # IP header + TCP header + payload
        else:
            total_length = 20 + payload_length  # IP header + payload
        identification = 0
        flags_offset = 0
        ttl = 64
        checksum = 0
        src_ip_bytes = socket.inet_aton(src_ip)
        dst_ip_bytes = socket.inet_aton(dst_ip)
        
        header = struct.pack('!BBHHHBBH4s4s',
                           version_ihl, tos, total_length, identification,
                           flags_offset, ttl, protocol, checksum,
                           src_ip_bytes, dst_ip_bytes)
        
        checksum = self._calculate_checksum(header)
        header = header[:10] + struct.pack('!H', checksum) + header[12:]
        
        return header
    
    def _create_udp_header(self, src_port: int, dst_port: int, payload: bytes, src_ip: str, dst_ip: str):
        """Create UDP header with checksum."""
        length = 8 + len(payload)
        checksum = 0
        # Build UDP header with zero checksum
        udp_header = struct.pack('!HHHH', src_port, dst_port, length, checksum)
        # Build pseudo-header
        src_ip_bytes = socket.inet_aton(src_ip)
        dst_ip_bytes = socket.inet_aton(dst_ip)
        placeholder = 0
        protocol = 17  # UDP
        udp_length = length
        pseudo_header = struct.pack('!4s4sBBH', src_ip_bytes, dst_ip_bytes, placeholder, protocol, udp_length)
        # Concatenate pseudo-header, UDP header, and payload
        checksum_data = pseudo_header + udp_header + payload
        checksum = self._calculate_checksum(checksum_data)
        # Rebuild UDP header with checksum
        udp_header = struct.pack('!HHHH', src_port, dst_port, length, checksum)
        return udp_header
    
    def _create_tcp_header(self, src_port: int, dst_port: int, payload: bytes, src_ip: str, dst_ip: str, seq_num: int = 1, ack_num: int = 0):
        """Create TCP header with checksum."""
        # TCP header fields
        src_port = src_port
        dst_port = dst_port
        seq_number = seq_num
        ack_number = ack_num
        data_offset = 5  # 5 * 4 = 20 bytes header length
        flags = 0x18  # ACK + PSH flags
        window_size = 65535
        checksum = 0
        urgent_pointer = 0
        
        # Build TCP header
        tcp_header = struct.pack('!HHIIBBHHH', 
                               src_port, dst_port, seq_number, ack_number,
                               data_offset << 4 | flags, window_size, checksum, urgent_pointer)
        
        # Calculate TCP checksum
        src_ip_bytes = socket.inet_aton(src_ip)
        dst_ip_bytes = socket.inet_aton(dst_ip)
        placeholder = 0
        protocol = 6  # TCP
        tcp_length = len(tcp_header) + len(payload)
        
        # Build pseudo-header for checksum calculation
        pseudo_header = struct.pack('!4s4sBBH', src_ip_bytes, dst_ip_bytes, placeholder, protocol, tcp_length)
        
        # Calculate checksum
        checksum_data = pseudo_header + tcp_header + payload
        checksum = self._calculate_checksum(checksum_data)
        
        # Rebuild TCP header with checksum
        tcp_header = struct.pack('!HHIIBBHHH', 
                               src_port, dst_port, seq_number, ack_number,
                               data_offset << 4 | flags, window_size, checksum, urgent_pointer)
        
        return tcp_header
    
    def _calculate_checksum(self, data: bytes) -> int:
        """Calculate IP checksum."""
        if len(data) % 2 == 1:
            data += b'\x00'
        
        checksum = 0
        for i in range(0, len(data), 2):
            checksum += (data[i] << 8) + data[i + 1]
        
        while checksum >> 16:
            checksum = (checksum & 0xFFFF) + (checksum >> 16)
        
        return ~checksum & 0xFFFF
    
    def _create_moldudp64_header(self, sequence_number: int, message_count: int) -> bytes:
        """Create MoldUDP64 Downstream Packet Header (20 bytes)."""
        session_bytes = str(self.session_id).encode('utf-8')
        session_bytes = session_bytes.ljust(10, b'\x00')  # Pad to 10 bytes
        
        return struct.pack('>10sQH', session_bytes, sequence_number, message_count)
    
    def _create_moldudp64_message_block(self, message_data: bytes) -> bytes:
        """Create MoldUDP64 Message Block."""
        message_length = len(message_data)
        return struct.pack('>H', message_length) + message_data
    
    def _get_timestamp_ns(self, timestamp):
        """
        Extract nanoseconds portion from Unix timestamp.
        
        Args:
            timestamp: Unix timestamp (float) in seconds since epoch
            
        Returns:
            int: Nanoseconds portion (0-999999999)
        """
        # Convert to nanoseconds and extract the fractional part
        # timestamp is Unix timestamp in seconds (float)
        # We want the nanoseconds portion (0-999999999)
        # Prefer precise pandas.Timestamp handling
        try:
            import pandas as _pd  # local import to avoid global dependency issues
            if isinstance(timestamp, _pd.Timestamp):
                # Nanoseconds since start of current second
                s_floor = _pd.Timestamp(timestamp.floor('S'))
                delta = (timestamp - s_floor).to_timedelta64()
                return int(delta.astype('timedelta64[ns]').astype('int64'))
        except Exception:
            pass

        if isinstance(timestamp, (int, float)):
            # Unix timestamp (float): e.g., 1561718400.123456789
            # Extract nanoseconds: fractional part * 1e9
            timestamp_seconds = int(timestamp)
            fractional_seconds = timestamp - timestamp_seconds
            nanoseconds = int(fractional_seconds * 1_000_000_000)
            # Ensure nanoseconds is in valid range [0, 999999999]
            nanoseconds = max(0, min(999999999, nanoseconds))
            return nanoseconds
        else:
            # Fallback: if it's somehow not a number, use modulo method
            return int(timestamp * 1_000_000_000) % 1_000_000_000


    def _create_order_executed_payload(self, msg_body: Dict[str, Any], timestamp) -> bytes:
        """Create payload for ORDER_EXECUTED messages.
        Protocol format:
        - Message Type (1 byte): "E"
        - Timestamp Nanoseconds (4 bytes): Numeric nanoseconds portion
        - Order ID (8 bytes): Numeric order ID
        - Order book ID (4 bytes): Numeric order book identifier
        - Side (1 byte): "B" for buy, "S" for sell
        - Quantity (8 bytes): Numeric quantity being executed
        - Match ID (8 bytes): Numeric system-assigned match ID
        - Combo Group ID (4 bytes): Numeric combo group identifier
        - Reserved (7 bytes): Reserved field
        - Reserved (7 bytes): Reserved field
        """
        order = msg_body.get('order')
        if not order:
            return b"ORDER_EXECUTED|NO_ORDER"
        
        # Extract order details
        order_id = getattr(order, 'order_id', self.DEFAULT_ORDER_ID)
        # Get order_book_id from order, or map from symbol, or use default
        if hasattr(order, 'order_book_id') and order.order_book_id:
            order_book_id = order.order_book_id
        elif hasattr(order, 'symbol') and order.symbol in self.SYMBOL_TO_ORDER_BOOK_ID:
            order_book_id = self.SYMBOL_TO_ORDER_BOOK_ID[order.symbol]
        else:
            order_book_id = self.AKBANK_ORDER_BOOK_ID
        side = 'B' if getattr(order, 'is_buy_order', False) else 'S'  # True = buy, False = sell
        
        # Get executed quantity (default to 1 if not available)
        quantity = getattr(order, 'quantity', 1)
        
        # Get match ID (default to 0 if not available)
        match_id = msg_body.get('match_id', 0)
        
        # Get combo group ID (default to 0 if not available)
        combo_group_id = msg_body.get('combo_group_id', 0)
        
        # Get timestamp nanoseconds from the timestamp parameter
        timestamp_ns = self._get_timestamp_ns(timestamp)
        
        # ITCH uses BIG-ENDIAN for all numeric values (MoldUDP64 requirement)
        payload = struct.pack('>cIQIcQQI7s7s', 
            b'E', timestamp_ns, order_id, order_book_id, side.encode('utf-8'),quantity, match_id, combo_group_id, b'\x00'*7, b'\x00'*7
        )
        return payload
    
    def _create_order_add_payload(self, msg_body: Dict[str, Any], timestamp) -> bytes:
        """Create payload for ORDER_ADD messages (Add Order Message).
        Protocol format:
        - Message Type (1 byte): "A"
        - Timestamp Nanoseconds (4 bytes): Numeric nanoseconds portion
        - Order ID (8 bytes): Numeric order identifier (unique per order book and side)
        - Order Book ID (4 bytes): Numeric order book identifier
        - Side (1 byte): "B" for buy, "S" for sell
        - Ranking Sequence Number (4 bytes): Numeric transaction-based sequential number starting from 1
        - Quantity (8 bytes): Numeric visible quantity of the order (0 for undisclosed)
        - Price (4 bytes): Numeric display price of the new order
        - Order Attributes (2 bytes): Numeric additional order attributes (0=Not applicable, 8192=Bait/implied)
        - Lot Type (1 byte): Numeric lot type (2=Round Lot)
        - Ranking Time (8 bytes): Numeric ranking timestamp in nanoseconds
        """
        order = msg_body.get('order')
        if not order:
            print(f"PCAP ERROR: ORDER_ACCEPTED message has no order object!")
            return None
        
        try:
            # Extract order details
            order_id = getattr(order, 'order_id', self.DEFAULT_ORDER_ID)
            # Get order_book_id from order, or map from symbol, or use default
            if hasattr(order, 'order_book_id') and order.order_book_id:
                order_book_id = order.order_book_id
            elif hasattr(order, 'symbol') and order.symbol in self.SYMBOL_TO_ORDER_BOOK_ID:
                order_book_id = self.SYMBOL_TO_ORDER_BOOK_ID[order.symbol]
            else:
                order_book_id = self.AKBANK_ORDER_BOOK_ID
            side = 'B' if getattr(order, 'is_buy_order', False) else 'S'  # True = buy, False = sell
            ranking_sequence = msg_body.get('ranking_sequence', 1)
            quantity = getattr(order, 'quantity', 1)
            
            # Price is 4-byte SIGNED integer according to ITCH spec
            # Price field: number of decimals specified in Order Book Directory
            # ABIDES uses cents internally, convert if needed (price_decimals=2)
            limit_price = getattr(order, 'limit_price', None)
            if limit_price is None:
                # Check if this might be a MarketOrder that was converted (shouldn't happen but be safe)
                print(f"PCAP ERROR: ORDER_ACCEPTED order {order_id} has no limit_price!")
                print(f"  Order type: {type(order).__name__}")
                print(f"  Order attributes: {dir(order)}")
                print(f"  This might be a MarketOrder that wasn't converted properly")
                return None
            
            # If price is in cents, convert to base units based on price_decimals (typically 2 or 3)
            price_decimals = msg_body.get('price_decimals', 2)  # Default to 2 decimals
            if price_decimals == 2:
                price = int(limit_price)  # Already in cents
            elif price_decimals == 3:
                price = int(limit_price * 10)  # Convert from cents to milli-units
            else:
                price = int(limit_price * (10 ** price_decimals))
            
            order_attributes = msg_body.get('order_attributes', 0)
            lot_type = msg_body.get('lot_type', 2)
            
            # Get ranking time in nanoseconds since epoch
            try:
                import pandas as _pd
                if isinstance(timestamp, _pd.Timestamp):
                    # pandas stores ns since epoch in .value
                    ranking_time = int(timestamp.value)
                else:
                    ranking_time = int(timestamp * 1_000_000_000)
            except Exception:
                ranking_time = int(float(timestamp) * 1_000_000_000)
            
            # Get timestamp nanoseconds from the timestamp parameter
            timestamp_ns = self._get_timestamp_ns(timestamp)
            
            # ITCH uses BIG-ENDIAN for all numeric values (MoldUDP64 requirement)
            # Price is 4-byte SIGNED integer ('i'), all others are unsigned
            # Format: c I Q I c I Q i H B Q
            payload = struct.pack('>cIQIcIQiHBQ', 
                b'A', timestamp_ns, order_id, order_book_id, side.encode('utf-8'),
                ranking_sequence, quantity, price, order_attributes, lot_type, ranking_time
            )
            return payload
        except Exception as e:
            print(f"PCAP ERROR: Failed to create ORDER_ADD payload: {e}")
            import traceback
            traceback.print_exc()
            return None
    
    def _create_order_cancelled_payload(self, msg_body: Dict[str, Any], timestamp) -> bytes:
        """Create payload for ORDER_CANCELLED messages (Order Delete Message).
        Protocol format:
        - Message Type (1 byte): "D"
        - Timestamp Nanoseconds (4 bytes): Numeric nanoseconds portion
        - Order ID (8 bytes): Numeric original order identifier
        - Order book ID (4 bytes): Numeric order book identifier
        - Side (1 byte): "B" for buy, "S" for sell
        """
        order = msg_body.get('order')
        if not order:
            return b"ORDER_CANCELLED|NO_ORDER"
        
        # Extract order details
        order_id = getattr(order, 'order_id', self.DEFAULT_ORDER_ID)
        # Get order_book_id from order, or map from symbol, or use default
        if hasattr(order, 'order_book_id') and order.order_book_id:
            order_book_id = order.order_book_id
        elif hasattr(order, 'symbol') and order.symbol in self.SYMBOL_TO_ORDER_BOOK_ID:
            order_book_id = self.SYMBOL_TO_ORDER_BOOK_ID[order.symbol]
        else:
            order_book_id = self.AKBANK_ORDER_BOOK_ID
        side = 'B' if getattr(order, 'is_buy_order', False) else 'S'  # True = buy, False = sell
        
        # Get timestamp nanoseconds from the timestamp parameter
        timestamp_ns = self._get_timestamp_ns(timestamp)
        
        # ITCH uses BIG-ENDIAN for all numeric values (MoldUDP64 requirement)
        payload = struct.pack('>cIQIc', 
            b'D', timestamp_ns, order_id, order_book_id, side.encode('utf-8')
        )
        return payload

    def _create_order_book_directory_payload(self, msg_body: Dict[str, Any], timestamp) -> bytes:
        """Create payload for ORDER_BOOK_DIRECTORY messages.
        Protocol format:
        - Message Type (1 byte): "R"
        - Timestamp Nanoseconds (4 bytes): Numeric nanoseconds portion
        - Order Book ID (4 bytes): Numeric identifier of the order book
        - Instrument (32 bytes): Alpha, short name of the security
        - Long Name (32 bytes): Alpha, human-readable name
        - ISIN (12 bytes): Alpha ISIN code
        - Financial Product (1 byte): Numeric code for financial product
        - Trading Currency (3 bytes): Alpha currency code
        - Price Decimals (2 bytes): Numeric
        - Nominal Value Decimals (2 bytes): Numeric
        - Odd Lot Size (4 bytes): Numeric
        - Round Lot Size (4 bytes): Numeric
        - Block Lot Size (4 bytes): Numeric
        - Nominal Value (8 bytes): Numeric
        - Number of Legs (1 byte): Numeric
        - Underlying Order Book ID (4 bytes): Numeric
        - Strike Price (4 bytes): Numeric
        - Expiration Date (4 bytes): Numeric YYYYMMDD
        - Strike Price Decimals (2 bytes): Numeric
        - Put or Call (1 byte): Numeric
        - Ranking Type (1 byte): Numeric
        """
        ob = msg_body.get('order_book_dir')
        if not ob:
            return b"ORDER_BOOK_DIR|EMPTY"

        timestamp_ns = self._get_timestamp_ns(timestamp)

        # ITCH uses BIG-ENDIAN for all numeric values (MoldUDP64 requirement)
        # Format: > = big-endian, c = char, I = 4-byte uint, i = 4-byte signed int (for Price), 
        #         s = string, B = 1-byte uint, H = 2-byte uint, Q = 8-byte uint
        # Strike Price is a Price field (signed 4-byte integer) per spec Table 2
        payload = struct.pack(
            '>cII32s32s12sB3sHHIIIQBIIIHiHBB',
            b'R',
            timestamp_ns,
            ob.get('order_book_id', 0),
            ob.get('instrument', '').encode('utf-8').ljust(32, b'\x00'),
            ob.get('long_name', '').encode('utf-8').ljust(32, b'\x00'),
            ob.get('isin', '').encode('utf-8').ljust(12, b'\x00'),
            ob.get('financial_product', 0),
            ob.get('trading_currency', '').encode('utf-8').ljust(3, b'\x00'),
            ob.get('price_decimals', 0),
            ob.get('nominal_decimals', 0),
            ob.get('odd_lot_size', 0),
            ob.get('round_lot_size', 0),
            ob.get('block_lot_size', 0),
            ob.get('nominal_value', 0),
            ob.get('num_legs', 0),
            ob.get('underlying_order_book_id', 0),
            ob.get('strike_price', 0),  # Signed integer for Price field
            ob.get('expiration_date', 0),
            ob.get('strike_price_decimals', 0),
            ob.get('put_or_call', 0),
            ob.get('ranking_type', 1)
        )
        return payload

    def _create_ouch_limit_order_payload(self, msg_body: Dict[str, Any], timestamp) -> bytes:
        """Create OUCH payload for LIMIT_ORDER messages (OUCH Enter Order).
        Protocol format:
        - Message Type (1 byte): "O" (Enter Order)
        - Timestamp Nanoseconds (4 bytes): Numeric nanoseconds portion
        - Order Token (14 bytes): Alpha order identifier
        - Buy/Sell Indicator (1 byte): "B" for buy, "S" for sell
        - Shares (4 bytes): Numeric quantity
        - Stock (8 bytes): Alpha stock symbol
        - Price (4 bytes): Numeric price in cents
        - Time in Force (4 bytes): Numeric time in force code
        - Firm (4 bytes): Alpha firm identifier
        - Display (1 byte): Numeric display flag
        - Capacity (1 byte): Numeric capacity code
        - Intermarket Sweep (1 byte): Numeric sweep flag
        - Minimum Quantity (4 bytes): Numeric minimum quantity
        - Cross Type (1 byte): Numeric cross type
        - Order Classification (1 byte): Numeric order classification
        """
        order = msg_body.get('order')
        if not order:
            return b"OUCH_LIMIT_ORDER|NO_ORDER"
        
        timestamp_ns = self._get_timestamp_ns(timestamp)
        
        # Extract order details
        order_token = str(getattr(order, 'order_id', self.DEFAULT_ORDER_ID)).encode('utf-8').ljust(14, b'\x00')
        side = 'B' if getattr(order, 'is_buy_order', False) else 'S'
        shares = getattr(order, 'quantity', 1)
        stock = getattr(order, 'symbol', 'UNKNOWN').encode('utf-8').ljust(8, b'\x00')
        price = int(getattr(order, 'limit_price', 0) * 100) if hasattr(order, 'limit_price') else 0
        time_in_force = 0  # Day order
        firm = b'ABIDES'.ljust(4, b'\x00')
        display = 1  # Display order
        capacity = 0  # Agency
        intermarket_sweep = 0  # No sweep
        minimum_quantity = 1
        cross_type = 0  # No cross
        order_classification = 0  # Regular order
        
        payload = struct.pack('<cI14scI8sI4s4sBBBB',
            b'O', timestamp_ns, order_token, side.encode('utf-8')[0],
            shares, stock, price, time_in_force, firm,
            display, capacity, intermarket_sweep, minimum_quantity,
            cross_type, order_classification
        )
        return payload

    def _create_ouch_cancel_order_payload(self, msg_body: Dict[str, Any], timestamp) -> bytes:
        """Create OUCH payload for CANCEL_ORDER messages (OUCH Cancel Order).
        Protocol format:
        - Message Type (1 byte): "X" (Cancel Order)
        - Timestamp Nanoseconds (4 bytes): Numeric nanoseconds portion
        - Order Token (14 bytes): Alpha order identifier
        - Shares (4 bytes): Numeric quantity to cancel
        """
        order = msg_body.get('order')
        if not order:
            return b"OUCH_CANCEL_ORDER|NO_ORDER"
        
        timestamp_ns = self._get_timestamp_ns(timestamp)
        
        order_token = str(getattr(order, 'order_id', self.DEFAULT_ORDER_ID)).encode('utf-8').ljust(14, b'\x00')
        shares = getattr(order, 'quantity', 1)
        
        payload = struct.pack('<cI14sI',
            b'X', timestamp_ns, order_token, shares
        )
        return payload

    def _create_seconds_message_payload(self, unix_timestamp: int) -> bytes:
        """Create ITCH Seconds Message payload.
        Format: T + 4-byte Unix timestamp
        T = Message type for Seconds Message (1 byte)
        UNIX_TIMESTAMP = 4-byte numeric Unix time (seconds since 1970-01-01 00:00:00 UTC)
        
        """
        # ITCH uses BIG-ENDIAN for all numeric values (MoldUDP64 requirement)
        message = struct.pack('>cI', b'T', unix_timestamp)
        return message
    
    def log_message(self, timestamp, sender_id: int, 
                   recipient_id: int, message: Dict[str, Any]):
        """Log a message, buffering by timestamp for MoldUDP64 batching."""
        try:
            # Keep high-precision timestamp object for ITCH nanoseconds
            precise_ts = timestamp
            unix_timestamp = precise_ts.timestamp()
            msg_type = message.get('msg', 'UNKNOWN')
            
            # Handle OUCH messages (TCP) immediately without buffering
            # MARKET_ORDER is NOT an OUCH message - it gets converted to LIMIT_ORDERs by Exchange
            # Only LIMIT_ORDER and CANCEL_ORDER are OUCH messages
            if msg_type in ['LIMIT_ORDER', 'CANCEL_ORDER']:
                self._log_ouch_message(unix_timestamp, sender_id, recipient_id, message)
                return
            
            # Skip MARKET_ORDER messages - they will be converted to LIMIT_ORDERs by Exchange
            # which will generate ORDER_EXECUTED ITCH messages
            if msg_type == 'MARKET_ORDER':
                # Debug: print that we're skipping MARKET_ORDER
                # print(f"PCAP: Skipping MARKET_ORDER (will be converted to LIMIT_ORDERs by Exchange)")
                return
            
            # Handle ITCH messages (UDP)
            # Only process ITCH message types: ORDER_ACCEPTED, ORDER_EXECUTED, ORDER_CANCELLED, ORDER_BOOK_DIRECTORY
            # MARKET_DATA is NOT an ITCH message - skip it (it's just market data updates, not ITCH protocol)
            if msg_type == 'MARKET_DATA':
                # MARKET_DATA is not a valid ITCH message type - skip it
                return
            
            if msg_type not in ['ORDER_ACCEPTED', 'ORDER_EXECUTED', 'ORDER_CANCELLED', 'ORDER_BOOK_DIRECTORY']:
                # Debug: print unhandled message types
                # print(f"PCAP: Skipping non-ITCH message type: {msg_type}")
                return
            
            # Write each ITCH message immediately as its own MoldUDP64 packet (no batching)
            if msg_type == 'ORDER_ACCEPTED':
                payload = self._create_order_add_payload(message, precise_ts)
            elif msg_type == 'ORDER_EXECUTED':
                payload = self._create_order_executed_payload(message, precise_ts)
            elif msg_type == 'ORDER_CANCELLED':
                payload = self._create_order_cancelled_payload(message, precise_ts)
            elif msg_type == 'ORDER_BOOK_DIRECTORY':
                payload = self._create_order_book_directory_payload(message, precise_ts)
            else:
                payload = None

            if payload is None:
                return

            moldudp64_header = self._create_moldudp64_header(self.sequence_number, 1)
            message_block = self._create_moldudp64_message_block(payload)
            moldudp64_payload = moldudp64_header + message_block

            # Determine source and destination
            if sender_id == 0:  # Exchange
                src_ip = self.exchange_ip
                src_port = self.base_port
                dst_ip = self.agent_base_ip
                dst_port = self.base_port
            else:  # Agent to Exchange (rare for ITCH)
                src_ip = self.agent_base_ip
                src_port = self.base_port
                dst_ip = self.exchange_ip
                dst_port = self.base_port

            ethernet_header = self._create_ethernet_header(
                "00:1B:21:C0:8F:E0", "00:1B:21:C0:8F:E1"
            )
            ip_header = self._create_ip_header(src_ip, dst_ip, len(moldudp64_payload))
            udp_header = self._create_udp_header(src_port, dst_port, moldudp64_payload, src_ip, dst_ip)
            packet = ethernet_header + ip_header + udp_header + moldudp64_payload

            self._write_packet_header(unix_timestamp, len(packet))
            self.pcap_file.write(packet)
            self.pcap_file.flush()

            self.packet_count += 1
            self.message_count += 1
            self.sequence_number += 1
            
            # Optional: brief log for ORDER_ACCEPTED visibility
            if msg_type == 'ORDER_ACCEPTED':
                print("PCAP: Wrote Add Order (A) as single-message MoldUDP64 packet")
                
        except Exception as e:
            print(f"Error buffering PCAP message: {e}")
            import traceback
            traceback.print_exc()
    
    def _log_ouch_message(self, timestamp, sender_id: int, recipient_id: int, message: Dict[str, Any]):
        """Log OUCH message as TCP packet immediately."""
        try:
            msg_type = message.get('msg', 'UNKNOWN')
            
            # Create OUCH payload based on message type
            # Note: MARKET_ORDER is not an OUCH message - it gets converted to LIMIT_ORDERs by Exchange
            if msg_type == 'LIMIT_ORDER':
                payload = self._create_ouch_limit_order_payload(message, timestamp)
            elif msg_type == 'CANCEL_ORDER':
                payload = self._create_ouch_cancel_order_payload(message, timestamp)
            elif msg_type == 'MARKET_ORDER':
                # MARKET_ORDER is not a standard OUCH message type
                # It will be converted to LIMIT_ORDERs by Exchange, which will generate ORDER_EXECUTED ITCH messages
                # Skip logging MARKET_ORDER as OUCH
                return
            else:
                return  # Skip unknown OUCH message types
            
            # Determine source and destination for OUCH (Agent to Exchange)
            if sender_id == 0:  # Exchange sending OUCH response (unusual)
                src_ip = self.exchange_ip
                src_port = self.base_port + 1  # Different port for TCP
                dst_ip = self.agent_base_ip
                dst_port = self.base_port + 1
            else:  # Agent to Exchange (normal OUCH flow)
                src_ip = self.agent_base_ip
                src_port = self.base_port + 1  # TCP port
                dst_ip = self.exchange_ip
                dst_port = self.base_port + 1
            
            # Create packet layers for TCP
            ethernet_header = self._create_ethernet_header(
                "00:1B:21:C0:8F:E0", "00:1B:21:C0:8F:E1"
            )
            ip_header = self._create_ip_header(src_ip, dst_ip, len(payload), protocol=6)  # TCP protocol
            tcp_header = self._create_tcp_header(src_port, dst_port, payload, src_ip, dst_ip)
            
            # Combine all layers
            packet = ethernet_header + ip_header + tcp_header + payload
            
            # Write packet header and data
            self._write_packet_header(timestamp, len(packet))
            self.pcap_file.write(packet)
            self.pcap_file.flush()
            
            self.packet_count += 1
            self.message_count += 1
            
            print(f"Logged OUCH {msg_type} packet: {len(payload)} bytes")
            
        except Exception as e:
            print(f"Error logging OUCH message: {e}")
    
    def _flush_buffer(self):
        """Flush the current message buffer as a single MoldUDP64 packet."""
        if not self._msg_buffer:
            return
            
        try:
            # Use the timestamp of the buffer for the packet
            timestamp = self._buffer_timestamp
            if timestamp is None:
                return
            
            # Build MoldUDP64 message blocks
            message_blocks = []
            for sender_id, recipient_id, message, msg_unix_timestamp, precise_ts in self._msg_buffer:
                msg_type = message.get('msg', 'UNKNOWN')
                if msg_type == 'ORDER_ACCEPTED':
                    # Use the message's own timestamp for payload creation
                    payload = self._create_order_add_payload(message, precise_ts)
                    if payload is None:
                        print(f"PCAP: Skipping ORDER_ACCEPTED (payload creation failed)")
                        continue
                    message_blocks.append(self._create_moldudp64_message_block(payload))
                elif msg_type == 'ORDER_EXECUTED':
                    payload = self._create_order_executed_payload(message, precise_ts)
                    if payload is None:
                        print(f"PCAP: Skipping ORDER_EXECUTED (payload creation failed)")
                        continue
                    message_blocks.append(self._create_moldudp64_message_block(payload))
                elif msg_type == 'ORDER_CANCELLED':
                    payload = self._create_order_cancelled_payload(message, precise_ts)
                    if payload is None:
                        print(f"PCAP: Skipping ORDER_CANCELLED (payload creation failed)")
                        continue
                    message_blocks.append(self._create_moldudp64_message_block(payload))
                elif msg_type == 'ORDER_BOOK_DIRECTORY':
                    payload = self._create_order_book_directory_payload(message, precise_ts)
                    if payload is None:
                        print(f"PCAP: Skipping ORDER_BOOK_DIRECTORY (payload creation failed)")
                        continue
                    message_blocks.append(self._create_moldudp64_message_block(payload))
                else:
                    # Debug: print skipped message types
                    print(f"PCAP _flush_buffer: Skipping message type '{msg_type}' (not an ITCH message)")
                    continue  # skip unknown message types
            
            if not message_blocks:
                # Debug: warn if buffer had messages but none were processed
                if self._msg_buffer:
                    msg_types = [m.get('msg', 'UNKNOWN') for _, _, m, _ in self._msg_buffer]
                    print(f"PCAP _flush_buffer: Buffer had {len(self._msg_buffer)} messages but none were ITCH types: {msg_types}")
                self._msg_buffer = []
                self._buffer_timestamp = None
                return
            
            # Create MoldUDP64 header with correct message count
            moldudp64_header = self._create_moldudp64_header(self.sequence_number, len(message_blocks))
            moldudp64_payload = moldudp64_header + b''.join(message_blocks)
            
            # Use the sender/recipient of the first message for packet addressing
            sender_id, recipient_id, _, _, _ = self._msg_buffer[0]
            
            # Determine source and destination
            if sender_id == 0:  # Exchange
                src_ip = self.exchange_ip
                src_port = self.base_port
                dst_ip = self.agent_base_ip
                dst_port = self.base_port
            else:  # Agent to Exchange
                src_ip = self.agent_base_ip
                src_port = self.base_port
                dst_ip = self.exchange_ip
                dst_port = self.base_port
            
            # Create packet layers
            ethernet_header = self._create_ethernet_header(
                "00:1B:21:C0:8F:E0", "00:1B:21:C0:8F:E1"
            )
            ip_header = self._create_ip_header(src_ip, dst_ip, len(moldudp64_payload))
            udp_header = self._create_udp_header(src_port, dst_port, moldudp64_payload, src_ip, dst_ip)
            
            # Combine all layers
            packet = ethernet_header + ip_header + udp_header + moldudp64_payload
            
            # Write packet header and data
            self._write_packet_header(timestamp, len(packet))
            self.pcap_file.write(packet)
            self.pcap_file.flush()
            
            self.packet_count += 1
            self.message_count += len(message_blocks)
            self.sequence_number += len(message_blocks)
            
            # Debug: print successful flush (reduced verbosity)
            if len(message_blocks) > 0:
                msg_types = [m.get('msg', 'UNKNOWN') for _, _, m, _, _ in self._msg_buffer[:5]]  # Show first 5
                msg_type_counts = {}
                for _, _, m, _, _ in self._msg_buffer:
                    mt = m.get('msg', 'UNKNOWN')
                    msg_type_counts[mt] = msg_type_counts.get(mt, 0) + 1
                # Only print every 100th flush or if it's interesting
                if self.packet_count % 100 == 0 or 'ORDER_ACCEPTED' in msg_type_counts:
                    print(f"PCAP: Flushed packet #{self.packet_count} with {len(message_blocks)} ITCH messages: {msg_type_counts}")
            
            # Update last MoldUDP64 sent time (simulation time)
            self._last_moldudp64_sent = timestamp
            
            # Clear buffer
            self._msg_buffer = []
            self._buffer_timestamp = None
            
        except Exception as e:
            print(f"Error flushing PCAP buffer: {e}")
    
    def maybe_send_seconds_message(self, timestamp):
        # Get the floor of the current second
        current_second = int(timestamp.timestamp())

        # Check if we've crossed into a new second
        if self.seconds_messages_enabled and current_second > self.last_seconds_message:
            # Flush any pending messages before sending seconds message
            self._flush_buffer()
            # Send messages for any skipped seconds
            if self.last_seconds_message != 0: 
                for second in range(self.last_seconds_message + 1, current_second + 1):
                    self._send_seconds_message(second)

            self.last_seconds_message = current_second
    
    def flush(self):
        """Manually flush any buffered messages."""
        self._flush_buffer()
    
    def _send_seconds_message(self, unix_timestamp: int):
        """Send a seconds message to all agents with MoldUDP64 header."""
        try:
            # Create seconds message payload
            payload = self._create_seconds_message_payload(unix_timestamp)
            
            # Create MoldUDP64 header (20 bytes)
            moldudp64_header = self._create_moldudp64_header(self.sequence_number, 1)
            
            # Create MoldUDP64 message block
            message_block = self._create_moldudp64_message_block(payload)
            
            # Combine MoldUDP64 header with message block
            moldudp64_payload = moldudp64_header + message_block
            
            # Create packet (broadcast from exchange to all agents)
            # Use a special broadcast IP for seconds messages
            src_ip = self.exchange_ip
            src_port = self.base_port
            dst_ip = self.agent_base_ip  # Broadcast IP
            dst_port = self.base_port
            
            # Create packet layers
            ethernet_header = self._create_ethernet_header(
                "00:1B:21:C0:8F:E0", "FF:FF:FF:FF:FF:FF"  # Broadcast MAC
            )
            ip_header = self._create_ip_header(src_ip, dst_ip, len(moldudp64_payload))
            udp_header = self._create_udp_header(src_port, dst_port, moldudp64_payload, src_ip, dst_ip)
            
            # Combine all layers
            packet = ethernet_header + ip_header + udp_header + moldudp64_payload
            
            # Write packet header
            self._write_packet_header(unix_timestamp, len(packet))
            
            # Write packet data
            self.pcap_file.write(packet)
            self.pcap_file.flush()
            
            self.packet_count += 1
            self.sequence_number += 1  # Increment sequence number for next message
            print(f"Sent seconds message: T|{unix_timestamp}")
            
        except Exception as e:
            print(f"Error sending seconds message: {e}")
    
    def maybe_send_heartbeat(self, timestamp):
        """Send heartbeat if no message has been sent within the heartbeat interval."""
        if not self.heartbeat_enabled:
            return
            
        current_time = timestamp.timestamp()
        
        # Initialize last sent time if this is the first call
        if self._last_moldudp64_sent is None:
            self._last_moldudp64_sent = current_time
            return
        
        # Calculate how much time has passed since last message
        time_since_last_message = current_time - self._last_moldudp64_sent
        
        # If we've exceeded the heartbeat interval, send heartbeats for all missed intervals
        if time_since_last_message >= self.heartbeat_interval:
            # Flush any pending messages before sending heartbeats
            self._flush_buffer()
            
            # Calculate how many heartbeat intervals we've missed
            missed_intervals = int(time_since_last_message / self.heartbeat_interval)
            
            # Send heartbeats for each missed interval
            for i in range(1, missed_intervals + 1):
                heartbeat_time = self._last_moldudp64_sent + (i * self.heartbeat_interval)
                self._send_heartbeat_packet(heartbeat_time)
            
            # Update the last sent time to the last heartbeat we sent
            self._last_moldudp64_sent = self._last_moldudp64_sent + (missed_intervals * self.heartbeat_interval)

    def _send_heartbeat_packet(self, timestamp):
        """Send a UDP heartbeat packet as an empty MoldUDP64 packet (message count 0)."""
        try:
            # Create MoldUDP64 header with sequence number 1 and message count 0
            moldudp64_header = self._create_moldudp64_header(1, 0)
            payload = moldudp64_header  # No message blocks
            src_ip = self.exchange_ip
            dst_ip = self.agent_base_ip
            src_port = self.base_port
            dst_port = self.base_port
            ethernet_header = self._create_ethernet_header(
                "00:1B:21:C0:8F:E0", "FF:FF:FF:FF:FF:FF"  # Broadcast MAC
            )
            ip_header = self._create_ip_header(src_ip, dst_ip, len(payload))
            udp_header = self._create_udp_header(src_port, dst_port, payload, src_ip, dst_ip)
            packet = ethernet_header + ip_header + udp_header + payload
            self._write_packet_header(timestamp, len(packet))
            self.pcap_file.write(packet)
            self.pcap_file.flush()
            print(f"Heartbeat (empty MoldUDP64) packet sent at {timestamp}")
        except Exception as e:
            print(f"Error sending heartbeat packet: {e}")
    
    def close(self):
        """Close the PCAP file."""
        if self.pcap_file:
            # Flush any remaining buffered messages
            self._flush_buffer()
            
            # Ensure all data is written to disk
            self.pcap_file.flush()
            self.pcap_file.close()
            print(f"MoldUDP64 PCAP file saved: {self.pcap_file_path}")
            print(f"Total packets written: {self.packet_count}")
            print(f"Total messages processed: {self.message_count}")
            print(f"Final sequence number: {self.sequence_number}")
            print(f"Session ID: {self.session_id}")

    # ==========================
    # ITCH log file export path
    # ==========================
    def export_itch_from_log(self, itch_log_path: str):
        """
        Read an ITCH log file (itch_messages.log) and emit ITCH packets for each
        message, generating a Seconds (T) message per second boundary.

        Nanoseconds fields in ITCH payloads are set to the offset within the
        current second (time since last T message), i.e., (ts - floor(ts)) in ns.
        """
        if not os.path.exists(itch_log_path):
            print(f"ITCH log not found: {itch_log_path}")
            return

        # Maintain simple order registry to fill missing fields on executions/cancels
        # order_id -> {symbol, side (B/S), order_book_id}
        order_registry: Dict[int, Dict[str, Any]] = {}

        # Track last seconds message sent (unix sec int)
        last_sec_sent = None

        # Simple line parser for the logger format
        # Example:
        # 2019-06-28 09:30:00.002158818 | EXCHANGE_AGENT(0) -> ZI Agent 70 ...(70) | ORDER_ACCEPTED | ORDER_ID=4 | SYMBOL=JPM | SIDE=SELL | QTY=869 | PRICE=101538
        ts_re = re.compile(r"^(?P<ts>\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}(?:\.\d{1,9})?)\s*\|")

        def parse_line(line: str):
            if not line or line.startswith('#'):
                return None
            m = ts_re.search(line)
            if not m:
                return None
            ts_str = m.group('ts')
            try:
                # pandas handles nanosecond precision
                ts = pd.Timestamp(ts_str)
            except Exception:
                return None

            # Split by '|' and strip
            parts = [p.strip() for p in line.split('|')]
            if len(parts) < 3:
                return None
            # parts[0] = timestamp, parts[1] = sender->recipient, parts[2] = msg_type, rest = details
            msg_type = parts[2]
            details_parts = parts[3:]
            details: Dict[str, str] = {}
            for d in details_parts:
                if '=' in d:
                    k, v = d.split('=', 1)
                    details[k.strip()] = v.strip()
            return ts, msg_type, details

        def ns_within_second(ts: pd.Timestamp) -> int:
            # Nanoseconds since start of second
            s_floor = pd.Timestamp(ts.floor('S'))
            delta = (ts - s_floor).to_timedelta64()
            # Convert to nanoseconds as int
            return int(delta.astype('timedelta64[ns]').astype('int64'))

        def ensure_seconds_messages(ts: pd.Timestamp):
            nonlocal last_sec_sent
            current_sec = int(ts.floor('S').timestamp())
            if last_sec_sent is None:
                # Send initial seconds message up to current second
                self._send_seconds_message(current_sec)
                last_sec_sent = current_sec
                return
            if current_sec > last_sec_sent:
                for s in range(last_sec_sent + 1, current_sec + 1):
                    self._send_seconds_message(s)
                last_sec_sent = current_sec

        def write_one_itch_payload(payload: bytes, ts: pd.Timestamp, sender_is_exchange: bool = True):
            # Build single-message MoldUDP64 packet and write as UDP
            moldudp64_header = self._create_moldudp64_header(self.sequence_number, 1)
            message_block = self._create_moldudp64_message_block(payload)
            moldudp64_payload = moldudp64_header + message_block

            # Addressing: Exchange to agents for market data
            if sender_is_exchange:
                src_ip = self.exchange_ip
                src_port = self.base_port
                dst_ip = self.agent_base_ip
                dst_port = self.base_port
            else:
                src_ip = self.agent_base_ip
                src_port = self.base_port
                dst_ip = self.exchange_ip
                dst_port = self.base_port

            ethernet_header = self._create_ethernet_header(
                "00:1B:21:C0:8F:E0", "00:1B:21:C0:8F:E1"
            )
            ip_header = self._create_ip_header(src_ip, dst_ip, len(moldudp64_payload))
            udp_header = self._create_udp_header(src_port, dst_port, moldudp64_payload, src_ip, dst_ip)
            packet = ethernet_header + ip_header + udp_header + moldudp64_payload

            self._write_packet_header(ts.timestamp(), len(packet))
            self.pcap_file.write(packet)
            self.pcap_file.flush()
            self.packet_count += 1
            self.message_count += 1
            self.sequence_number += 1

        # Iterate log lines
        with open(itch_log_path, 'r') as f:
            for raw in f:
                parsed = parse_line(raw.strip())
                if not parsed:
                    continue
                ts, msg_type, det = parsed

                # Ensure seconds messages are up-to-date
                ensure_seconds_messages(ts)

                # Nanoseconds since last T (i.e., within second)
                ts_ns = ns_within_second(ts)

                try:
                    if msg_type == 'ORDER_ACCEPTED':
                        order_id = int(det.get('ORDER_ID', '0'))
                        symbol = det.get('SYMBOL', 'JPM')
                        side_str = det.get('SIDE', 'BUY').upper()
                        side = 'B' if side_str == 'BUY' else 'S'
                        qty = int(det.get('QTY', '0'))
                        price = int(det.get('PRICE', '0'))

                        order_book_id = self.SYMBOL_TO_ORDER_BOOK_ID.get(symbol, self.AKBANK_ORDER_BOOK_ID)

                        # Build ADD (A) payload directly from fields
                        ranking_sequence = 1
                        order_attributes = 0
                        lot_type = 2
                        ranking_time = int(ts.timestamp() * 1_000_000_000)
                        # Format: c I Q I c I Q i H B Q
                        payload = struct.pack('>cIQIcIQiHBQ',
                                              b'A', ts_ns, order_id, order_book_id, side.encode('utf-8'),
                                              ranking_sequence, qty, price, order_attributes, lot_type, ranking_time)

                        # Register order for future executions/cancels
                        order_registry[order_id] = {
                            'symbol': symbol,
                            'side': side,
                            'order_book_id': order_book_id
                        }

                        write_one_itch_payload(payload, ts)

                    elif msg_type == 'ORDER_EXECUTED':
                        order_id = int(det.get('ORDER_ID', '0'))
                        exec_qty = int(det.get('EXEC_QTY', '0'))
                        match_id = 0
                        combo_group_id = 0
                        info = order_registry.get(order_id, {})
                        order_book_id = info.get('order_book_id', self.AKBANK_ORDER_BOOK_ID)
                        side = info.get('side', 'B')
                        payload = struct.pack('>cIQIcQQI7s7s',
                                              b'E', ts_ns, order_id, order_book_id, side.encode('utf-8'),
                                              exec_qty, match_id, combo_group_id, b'\x00'*7, b'\x00'*7)
                        write_one_itch_payload(payload, ts)

                    elif msg_type == 'ORDER_CANCELLED':
                        order_id = int(det.get('ORDER_ID', '0'))
                        info = order_registry.get(order_id, {})
                        order_book_id = info.get('order_book_id', self.AKBANK_ORDER_BOOK_ID)
                        side = info.get('side', 'B')
                        payload = struct.pack('>cIQIc', b'D', ts_ns, order_id, order_book_id, side.encode('utf-8'))
                        write_one_itch_payload(payload, ts)

                    elif msg_type == 'ORDER_BOOK_DIRECTORY':
                        # Not typically present in itch_messages.log; skip or handle if emitted
                        pass

                    else:
                        # Skip non-ITCH or unsupported types here
                        continue
                except Exception as e:
                    print(f"ITCH export parse/write error at {ts}: {e}")
