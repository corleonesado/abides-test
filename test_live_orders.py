#!/usr/bin/env python3
"""
Test script for live order functionality in ABIDES simulation.
This script demonstrates the new features:
1. OUCH message logging (ouch_messages.log)
2. PCAP file with both ITCH (UDP) and OUCH (TCP) messages
3. Live order input during simulation
4. All orders logged in all_orders.log including user orders
"""

import subprocess
import sys
import time
import threading
import os

def run_simulation_with_commands():
    """Run the simulation and send test commands."""
    
    # Start the simulation
    print("Starting ABIDES simulation with live order support...")
    print("=" * 60)
    
    # Run the enhanced_zi configuration
    cmd = [
        sys.executable, 
        "abides.py", 
        "-c", "enhanced_zi", 
        "-t", "JPM", 
        "-d", "20190628", 
        "-l", "live_test_log", 
        "-v"
    ]
    
    process = subprocess.Popen(
        cmd,
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        bufsize=1,
        universal_newlines=True
    )
    
    # Commands to send during simulation
    test_commands = [
        "STATUS",
        "BUY JPM 100 150.50",
        "SELL JPM 50 151.00", 
        "STATUS",
        "BUY JPM 200 149.75",
        "STATUS",
        "QUIT"
    ]
    
    def send_commands():
        """Send test commands to the simulation."""
        time.sleep(5)  # Wait for simulation to start
        
        for cmd in test_commands:
            print(f"\n>>> Sending command: {cmd}")
            process.stdin.write(cmd + "\n")
            process.stdin.flush()
            time.sleep(2)  # Wait between commands
    
    # Start command sender in a separate thread
    command_thread = threading.Thread(target=send_commands)
    command_thread.daemon = True
    command_thread.start()
    
    # Read output
    try:
        for line in iter(process.stdout.readline, ''):
            print(line.rstrip())
            if process.poll() is not None:
                break
    except KeyboardInterrupt:
        print("\nSimulation interrupted by user")
        process.terminate()
    
    process.wait()
    print("\n" + "=" * 60)
    print("Simulation completed!")
    
    # Check generated files
    log_dir = "log/live_test_log"
    if os.path.exists(log_dir):
        print(f"\nGenerated files in {log_dir}:")
        files = os.listdir(log_dir)
        for file in sorted(files):
            file_path = os.path.join(log_dir, file)
            size = os.path.getsize(file_path)
            print(f"  - {file} ({size} bytes)")
        
        # Show sample content from key files
        print("\n" + "=" * 60)
        print("SAMPLE CONTENT FROM LOG FILES:")
        print("=" * 60)
        
        # Show OUCH messages
        ouch_file = os.path.join(log_dir, "ouch_messages.log")
        if os.path.exists(ouch_file):
            print("\nOUCH MESSAGES (ouch_messages.log):")
            print("-" * 40)
            with open(ouch_file, 'r') as f:
                lines = f.readlines()
                for line in lines[:10]:  # Show first 10 lines
                    print(line.rstrip())
                if len(lines) > 10:
                    print(f"... and {len(lines) - 10} more lines")
        
        # Show all orders
        orders_file = os.path.join(log_dir, "all_orders.log")
        if os.path.exists(orders_file):
            print("\nALL ORDERS (all_orders.log):")
            print("-" * 40)
            with open(orders_file, 'r') as f:
                lines = f.readlines()
                for line in lines[:10]:  # Show first 10 lines
                    print(line.rstrip())
                if len(lines) > 10:
                    print(f"... and {len(lines) - 10} more lines")
        
        # Show ITCH messages
        itch_file = os.path.join(log_dir, "itch_messages.log")
        if os.path.exists(itch_file):
            print("\nITCH MESSAGES (itch_messages.log):")
            print("-" * 40)
            with open(itch_file, 'r') as f:
                lines = f.readlines()
                for line in lines[:10]:  # Show first 10 lines
                    print(line.rstrip())
                if len(lines) > 10:
                    print(f"... and {len(lines) - 10} more lines")
        
        # Check PCAP file
        pcap_file = os.path.join(log_dir, "market_data.pcap")
        if os.path.exists(pcap_file):
            print(f"\nPCAP FILE (market_data.pcap):")
            print("-" * 40)
            print(f"File size: {os.path.getsize(pcap_file)} bytes")
            print("This file contains both ITCH (UDP) and OUCH (TCP) packets")
            print("You can analyze it with Wireshark or tcpdump")
    
    else:
        print(f"Log directory {log_dir} not found!")

if __name__ == "__main__":
    print("ABIDES Live Order Test Script")
    print("This script will test the new live order functionality:")
    print("1. OUCH message logging")
    print("2. PCAP file with ITCH (UDP) + OUCH (TCP) messages")
    print("3. Live order input during simulation")
    print("4. All orders logged including user orders")
    print()
    
    try:
        run_simulation_with_commands()
    except Exception as e:
        print(f"Error running test: {e}")
        sys.exit(1)

