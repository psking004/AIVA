import csv
import json
import os

def main():
    csv_path = os.path.join(os.path.dirname(__file__), 'data.csv')
    json_path = os.path.join(os.path.dirname(__file__), 'results.json')
    
    valid_rows = 0
    cpu_sum = 0.0
    max_latency = float('-inf')
    
    with open(csv_path, mode='r', encoding='utf-8') as f:
        reader = csv.DictReader(f)
        for row in reader:
            try:
                cpu = float(row['cpu_percent'])
                mem = float(row['memory_mb'])
                latency = float(row['latency_ms'])
            except ValueError:
                continue
            
            # Filter out invalid rows (cpu_percent > 95 or memory_mb <= 0)
            if cpu > 95 or mem <= 0:
                continue
            
            valid_rows += 1
            cpu_sum += cpu
            if latency > max_latency:
                max_latency = latency
                
    avg_cpu = (cpu_sum / valid_rows) if valid_rows > 0 else 0.0
    if valid_rows == 0:
        max_latency = 0.0
        
    results = {
        "valid_row_count": valid_rows,
        "average_cpu_percent": avg_cpu,
        "max_latency_ms": max_latency
    }
    
    with open(json_path, mode='w', encoding='utf-8') as f:
        json.dump(results, f, indent=4)
        
    print(f"Results saved to {json_path}: {results}")

if __name__ == '__main__':
    main()
