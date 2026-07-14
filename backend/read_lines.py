with open('app/db/models.py', 'r', encoding='utf-8') as f:
    lines = f.readlines()

print(f"Total lines: {len(lines)}")
for i, line in enumerate(lines[65:80], start=66):
    print(f"Line {i}: {repr(line)}")
