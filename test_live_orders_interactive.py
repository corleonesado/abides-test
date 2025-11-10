#!/usr/bin/env python3
"""
Interactive test script for live orders functionality.
This script runs the simulation and sends predefined commands.
"""

import subprocess
import time
import sys
import threading
import queue

def run_simulation():
    """Run the simulation in a subprocess."""
    cmd = [
        'python', 'abides.py', 
        '-c', 'enhanced_zi', 
        '-t', 'JPM', 
        '-d', '20190628', 
        '-l', 'test_interactive', 
        '-v'
    ]
    
    print("🚀 Starting simulation...")
    process = subprocess.Popen(
        cmd,
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        bufsize=1,
        universal_newlines=True
    )
    
    return process

def send_commands(process):
    """Send test commands to the simulation."""
    commands = [
        "STATUS",
        "BUY JPM 100 1000.0",
        "STATUS", 
        "SELL JPM 50 1010.0",
        "STATUS",
        "BUY JPM 200 995.0",
        "STATUS",
        "QUIT"
    ]
    
    print("📤 Sending test commands...")
    
    for i, cmd in enumerate(commands):
        print(f"\n--- Command {i+1}: {cmd} ---")
        process.stdin.write(cmd + '\n')
        process.stdin.flush()
        time.sleep(2)  # Wait between commands
    
    print("✅ All test commands sent!")

def main():
    """Main function to run the interactive test."""
    print("🧪 Interactive Live Orders Test")
    print("=" * 50)
    
    # Start simulation
    process = run_simulation()
    
    # Wait a bit for simulation to start
    time.sleep(5)
    
    # Send commands
    send_commands(process)
    
    # Wait for simulation to finish
    print("\n⏳ Waiting for simulation to complete...")
    stdout, _ = process.communicate()
    
    print("\n📊 Simulation Output:")
    print("-" * 50)
    print(stdout)
    
    print("\n✅ Test completed!")

if __name__ == "__main__":
    main()

