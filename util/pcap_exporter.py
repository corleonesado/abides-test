import struct
import socket
import time
import os
from datetime import datetime
from typing import Dict, List, Tuple, Any, Optional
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
        
        self.base_port = 50000
        self.exchange_ip = "192.168.1.100"
        self.agent_base_ip = "192.168.1.101"
        
        # MoldUDP64 specific fields
        self.session_id = "SESSION01"  # Session identifier (10 bytes)
        self.sequence_number = 1  # Sequence number for messages (8 bytes)
        
        self.last_seconds_message = 0  # Track last second we sent a T message
        self.seconds_messages_enabled = True  # Enable/disable seconds messages
        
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
    
    def _create_udp_header(self, src_port: int, dst_port: int, payload_length: int):
        """Create UDP header."""
        src_port = src_port
        dst_port = dst_port
        length = 8 + payload_length
        checksum = 0
        return struct.pack('!HHHH', src_port, dst_port, length, checksum)
    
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
    
    def _create_market_data_packet(self, timestamp: float, sender_id: int, 
                                 recipient_id: int, message: Dict[str, Any]) -> Optional[bytes]:
        """Create a UDP packet containing a single market data message with MoldUDP64 header.
        """
        # Process single message, only for known types
        msg_type = message.get('msg', 'UNKNOWN')
        
        if msg_type == 'ORDER_EXECUTED':
            payload = self._create_order_executed_payload(message)
        elif msg_type == 'ORDER_CANCELLED':
            payload = self._create_order_cancelled_payload(message)
        else:
            return None  # Skip unknown message types
        
        # Create message block for this message
        message_block = self._create_moldudp64_message_block(payload)
        
        # Create MoldUDP64 header (20 bytes) - always 1 message
        moldudp64_header = self._create_moldudp64_header(self.sequence_number, 1)
        
        # Combine MoldUDP64 header with message block
        moldudp64_payload = moldudp64_header + message_block
        
        # Determine source and destination
        if sender_id == 0:  # Exchange
            src_ip = self.exchange_ip
            src_port = self.base_port
            dst_ip = f"{self.agent_base_ip[:-1]}{recipient_id}"
            dst_port = self.base_port + recipient_id
        else:  # Agent to Exchange
            src_ip = f"{self.agent_base_ip[:-1]}{sender_id}"
            src_port = self.base_port + sender_id
            dst_ip = self.exchange_ip
            dst_port = self.base_port
        
        # Create packet layers
        ethernet_header = self._create_ethernet_header(
            "00:1B:21:C0:8F:E0", "00:1B:21:C0:8F:E1"
        )
        ip_header = self._create_ip_header(src_ip, dst_ip, len(moldudp64_payload))
        udp_header = self._create_udp_header(src_port, dst_port, len(moldudp64_payload))
        
        # Combine all layers
        packet = ethernet_header + ip_header + udp_header + moldudp64_payload
        
        return packet

    
    def _create_order_executed_payload(self, msg_body: Dict[str, Any]) -> bytes:
        """Create payload for ORDER_EXECUTED messages.
        Protocol format:
        - Message Type (1 byte): "E"
        - Timestamp Nanoseconds (4 bytes): Numeric nanoseconds portion
        - Order ID (8 bytes): Numeric order ID
        - Order book ID (4 bytes): Numeric order book identifier
        - Side (1 byte): "B" for buy, "S" for sell
        - Executed Quantity (8 bytes): Numeric quantity being executed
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
        side = 'B' if getattr(order, 'direction', False) else 'S'  # True = buy, False = sell
        
        # Get executed quantity (default to 1 if not available)
        executed_quantity = msg_body.get('executed_quantity', 1)
        
        # Get match ID (default to 0 if not available)
        match_id = msg_body.get('match_id', 0)
        
        # Get combo group ID (default to 0 if not available)
        combo_group_id = msg_body.get('combo_group_id', 0)
        
        # Get timestamp nanoseconds (use current time if not available)
        timestamp_ns = msg_body.get('timestamp_ns', 0)
        if timestamp_ns == 0:
            import time
            timestamp_ns = int(time.time() * 1_000_000_000) % 1_000_000_000  # Nanoseconds portion
        
        payload = struct.pack('<cIQIcQQI7s7s', 
            b'E', timestamp_ns, order_id, order_book_id, side.encode('utf-8'),executed_quantity, match_id, combo_group_id, b'\x00'*7, b'\x00'*7
        )
        return payload
    
    def _create_order_cancelled_payload(self, msg_body: Dict[str, Any]) -> bytes:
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
        side = 'B' if getattr(order, 'direction', False) else 'S'  # True = buy, False = sell
        
        # Get timestamp nanoseconds (use current time if not available)
        timestamp_ns = msg_body.get('timestamp_ns', 0)
        if timestamp_ns == 0:
            import time
            timestamp_ns = int(time.time() * 1_000_000_000) % 1_000_000_000  # Nanoseconds portion
        
        payload = struct.pack('<cIQIc', 
            b'D', timestamp_ns, order_id, order_book_id, side.encode('utf-8')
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
    
    def log_message(self, timestamp: pd.Timestamp, sender_id: int, 
                   recipient_id: int, message: Dict[str, Any]):
        """Log a single message as UDP packet in PCAP format."""
        try:
            unix_timestamp = timestamp.timestamp()
            current_second = int(unix_timestamp)
            
            # Handle seconds messages if enabled
            if (self.seconds_messages_enabled and 
                current_second > self.last_seconds_message):
                real_unix_timestamp = int(time.time())
                self._send_seconds_message(real_unix_timestamp)
                self.last_seconds_message = current_second
            
            # Create packet with single message
            packet = self._create_market_data_packet(
                unix_timestamp, sender_id, recipient_id, message
            )
            
            if packet is None:
                return  # No valid message, do not write packet
            
            self._write_packet_header(unix_timestamp, len(packet))
            
            self.pcap_file.write(packet)
            self.pcap_file.flush()
            
            self.packet_count += 1
            self.message_count += 1
            self.sequence_number += 1  # Increment sequence number for next packet
            
        except Exception as e:
            print(f"Error creating PCAP packet: {e}")
    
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
            dst_ip = "192.168.1.255"  # Broadcast IP
            dst_port = self.base_port + 999  # Special port for seconds messages
            
            # Create packet layers
            ethernet_header = self._create_ethernet_header(
                "00:1B:21:C0:8F:E0", "FF:FF:FF:FF:FF:FF"  # Broadcast MAC
            )
            ip_header = self._create_ip_header(src_ip, dst_ip, len(moldudp64_payload))
            udp_header = self._create_udp_header(src_port, dst_port, len(moldudp64_payload))
            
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
    
    def close(self):
        """Close the PCAP file."""
        if self.pcap_file:
            self.pcap_file.close()
            print(f"MoldUDP64 PCAP file saved: {self.pcap_file_path}")
            print(f"Total packets written: {self.packet_count}")
            print(f"Total messages processed: {self.message_count}")
            print(f"Final sequence number: {self.sequence_number}")
            print(f"Session ID: {self.session_id}")