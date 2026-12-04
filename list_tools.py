import re
with open('packages/agent/tool_registry.py', 'r', encoding='utf-8') as f:
    content = f.read()
ids = re.findall(r'id="([^"]+)"', content)
print("Tools found:", ids)
