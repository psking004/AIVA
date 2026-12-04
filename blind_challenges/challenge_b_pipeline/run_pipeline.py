import os
import sys
from pipeline import process_events


def main():
    script_dir = os.path.dirname(os.path.abspath(__file__))
    data_file = os.path.join(script_dir, "data_stream.json")
    results = process_events(data_file)
    print(f"Telemetry processed: {results['processed_records']} records")
    print(f"Average temp: {results['average_temp']} C (min: {results['min_temp']}, max: {results['max_temp']})")


if __name__ == "__main__":
    main()
