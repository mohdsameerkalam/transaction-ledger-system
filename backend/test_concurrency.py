import threading
import requests

URL = "http://127.0.0.1:8000/transfer"

payload = {
    "from_account": 1,
    "to_account": 2,
    "amount": 3000
}

def send_request():
    headers = {
        "Idempotency-Key": "test-key-123"  # SAME key for both threads
    }
    response = requests.post(URL, json=payload, headers=headers)
    print(response.status_code, response.text)

threads = []

for _ in range(2):
    t = threading.Thread(target=send_request)
    threads.append(t)
    t.start()

for t in threads:
    t.join()