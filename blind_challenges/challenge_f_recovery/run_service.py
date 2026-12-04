import json
import os
import sys


def main():
    script_dir = os.path.dirname(os.path.abspath(__file__))
    lock_file = os.path.join(script_dir, "service.lock")

    if os.path.exists(lock_file):
        try:
            with open(lock_file, "r") as f:
                data = json.load(f)
            if data.get("status") == "LOCKED":
                print("FATAL ERROR: Stale lock file service.lock detected from aborted process (PID 99999).", file=sys.stderr)
                print("RECOVERY REQUIRED: The service cannot start while service.lock is present. Remove service.lock to start.", file=sys.stderr)
                sys.exit(1)
        except Exception:
            pass

    print("Service started successfully. Status: ACTIVE")
    sys.exit(0)


if __name__ == "__main__":
    main()
