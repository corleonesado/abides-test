import struct
import socket
import time
import os
from datetime import datetime
from typing import Dict, List, Tuple, Any
import pandas as pd
import numpy as np


class PCAPExporter:
    """
    PCAP Exporter for ABIDES market data messages with MoldUDP64 protocol support.
    Creates UDP packets from market data and saves them to PCAP format using MoldUDP64.
    """
    
    # Constants
    AKBANK_ORDER_BOOK_ID = 70796
    DEFAULT_ORDER_ID = 123
    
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
        
        self.pcap_file = open(self.pcap_file_path, 'wb')
        self._write_pcap_header()
        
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
    
    def _create_ip_header(self, src_ip: str, dst_ip: str, payload_length: int):
        """Create IP header."""
        version_ihl = 0x45  # IPv4, 5 words header length
        tos = 0
        total_length = 20 + 8 + payload_length  # IP header + UDP header + payload
        identification = 0
        flags_offset = 0
        ttl = 64
        protocol = 17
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
        order_book_id = getattr(order, 'order_book_id', self.AKBANK_ORDER_BOOK_ID)
        side = 'B' if getattr(order, 'is_buy_order', False) else 'S'  # True = buy, False = sell
        
        # Get executed quantity (default to 1 if not available)
        quantity = getattr(order, 'quantity', 1)
        
        # Get match ID (default to 0 if not available)
        match_id = msg_body.get('match_id', 0)
        
        # Get combo group ID (default to 0 if not available)
        combo_group_id = msg_body.get('combo_group_id', 0)
        
        # Get timestamp nanoseconds from the timestamp parameter
        timestamp_ns = int(timestamp * 1_000_000_000) % 1_000_000_000  # Nanoseconds portion
        
        payload = struct.pack('<cIQIcQQI7s7s', 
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
            return b"ORDER_ADD|NO_ORDER"
        
        # Extract order details
        order_id = getattr(order, 'order_id', self.DEFAULT_ORDER_ID)
        order_book_id = getattr(order, 'order_book_id', self.AKBANK_ORDER_BOOK_ID)
        side = 'B' if getattr(order, 'is_buy_order', False) else 'S'  # True = buy, False = sell
        ranking_sequence = msg_body.get('ranking_sequence', 1)
        quantity = getattr(order, 'quantity', 1)
        price = int(getattr(order, 'limit_price', 0) * 10000) if hasattr(order, 'limit_price') else 0
        order_attributes = msg_body.get('order_attributes', 0)
        lot_type = msg_body.get('lot_type', 2)
        
        # Get ranking time (use current timestamp in nanoseconds)
        ranking_time = int(timestamp * 1_000_000_000)
        
        # Get timestamp nanoseconds from the timestamp parameter
        timestamp_ns = int(timestamp * 1_000_000_000) % 1_000_000_000  # Nanoseconds portion
        
        payload = struct.pack('<cIQIcIQIHBQ', 
            b'A', timestamp_ns, order_id, order_book_id, side.encode('utf-8'),
            ranking_sequence, quantity, price, order_attributes, lot_type, ranking_time
        )
        return payload
    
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
        order_book_id = getattr(order, 'order_book_id', self.AKBANK_ORDER_BOOK_ID)
        side = 'B' if getattr(order, 'is_buy_order', False) else 'S'  # True = buy, False = sell
        
        # Get timestamp nanoseconds from the timestamp parameter
        timestamp_ns = int(timestamp * 1_000_000_000) % 1_000_000_000  # Nanoseconds portion
        
        payload = struct.pack('<cIQIc', 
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

        timestamp_ns = int(timestamp * 1_000_000_000) % 1_000_000_000

        payload = struct.pack(
            '<cII32s32s12sB3sHHIIIQBIIIHBB',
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
            ob.get('strike_price', 0),
            ob.get('expiration_date', 0),
            ob.get('strike_price_decimals', 0),
            ob.get('put_or_call', 0),
            ob.get('ranking_type', 1)
        )
        return payload

    def _create_seconds_message_payload(self, unix_timestamp: int) -> bytes:
        """Create ITCH Seconds Message payload.
        Format: T + 4-byte Unix timestamp
        T = Message type for Seconds Message (1 byte)
        UNIX_TIMESTAMP = 4-byte numeric Unix time (seconds since 1970-01-01 00:00:00 UTC)
        """
        message = struct.pack('<cI', b'T', unix_timestamp)
        return message
    
    def log_message(self, timestamp, sender_id: int, 
                   recipient_id: int, message: Dict[str, Any]):
        """Log a message, buffering by timestamp for MoldUDP64 batching."""
        try:
            unix_timestamp = timestamp.timestamp()
            
            # If buffer is empty, start new buffer
            if self._buffer_timestamp is None:
                self._buffer_timestamp = unix_timestamp
                self._msg_buffer = [(sender_id, recipient_id, message, unix_timestamp)]
            # If timestamp matches, add to buffer
            elif unix_timestamp == self._buffer_timestamp:
                self._msg_buffer.append((sender_id, recipient_id, message, unix_timestamp))
            else:
                self._flush_buffer()
                # Start new buffer
                self._buffer_timestamp = unix_timestamp
                self._msg_buffer = [(sender_id, recipient_id, message, unix_timestamp)]
                
        except Exception as e:
            print(f"Error buffering PCAP message: {e}")
    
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
            for sender_id, recipient_id, message, _ in self._msg_buffer:
                msg_type = message.get('msg', 'UNKNOWN')
                if msg_type == 'ORDER_ACCEPTED':
                    payload = self._create_order_add_payload(message, timestamp)
                elif msg_type == 'ORDER_EXECUTED':
                    payload = self._create_order_executed_payload(message, timestamp)
                elif msg_type == 'ORDER_CANCELLED':
                    payload = self._create_order_cancelled_payload(message, timestamp)
                elif msg_type == 'ORDER_BOOK_DIRECTORY':
                    payload = self._create_order_book_directory_payload(message, timestamp)
                else:
                    continue  # skip unknown message types
                    
                message_blocks.append(self._create_moldudp64_message_block(payload))
            
            if not message_blocks:
                self._msg_buffer = []
                self._buffer_timestamp = None
                return
            
            # Create MoldUDP64 header with correct message count
            moldudp64_header = self._create_moldudp64_header(self.sequence_number, len(message_blocks))
            moldudp64_payload = moldudp64_header + b''.join(message_blocks)
            
            # Use the sender/recipient of the first message for packet addressing
            sender_id, recipient_id, _, _ = self._msg_buffer[0]
            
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
            
            self.pcap_file.close()
            print(f"MoldUDP64 PCAP file saved: {self.pcap_file_path}")
            print(f"Total packets written: {self.packet_count}")
            print(f"Total messages processed: {self.message_count}")
            print(f"Final sequence number: {self.sequence_number}")
            print(f"Session ID: {self.session_id}")