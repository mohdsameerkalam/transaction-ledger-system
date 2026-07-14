with open('app/db/models.py', 'rb') as f:
    content = f.read()
    
# Find the position of request_hash
search = b'request_hash'
pos = content.find(search)

if pos != -1:
    # Show 100 bytes before and after
    start = max(0, pos - 50)
    end = min(len(content), pos + 100)
    
    chunk = content[start:end]
    print(f"Found at byte position {pos}")
    print(f"Hex dump:")
    print(chunk.hex())
    print(f"\nASCII:")
    print(repr(chunk))
else:
    print("request_hash not found!")
