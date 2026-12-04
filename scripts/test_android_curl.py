import subprocess
import json

cmd = [
    'adb', 'shell',
    """curl -s -X POST http://10.16.177.59:5050/api/remote-exec -H "Content-Type: application/json" -d "{\\\"target\\\":\\\"PC-B\\\",\\\"action\\\":\\\"CONVERSATION\\\",\\\"query\\\":\\\"Can you check system info?\\\"}" """
]
p = subprocess.run(cmd, capture_output=True, text=True)
print("Android Query Output:", p.stdout)
