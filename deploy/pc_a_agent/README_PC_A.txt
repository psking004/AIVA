========================================================
  AIVA PC-A Node Agent Bundle (psking004)
========================================================

Requirements:
- Windows 10 / 11
- Python 3.9+ installed and on PATH (Standard Library only - zero pip packages required)

Step 1 (Firewall Rule):
Open PowerShell as Administrator and run:
    netsh advfirewall firewall add rule name="AIVA Node Agent" dir=in action=allow protocol=TCP localport=5052

Step 2 (Run Agent):
Double-click "start_agent.bat" or run in Command Prompt:
    python standalone_pc_a_agent.py --port 5052 --gateway http://10.192.171.59:5051 --token aiva-cluster-secure-token-2026

Step 3 (Verify):
From PC-B or browser on PC-A, open:
    http://localhost:5052/health

To stop:
Double-click "stop_agent.bat" or press Ctrl+C in the console.
========================================================
