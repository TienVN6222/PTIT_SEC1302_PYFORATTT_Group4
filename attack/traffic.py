import os
import requests


url = os.getenv("PING_WEB_URL", "http://127.0.0.1:5001/api/ping")
ips = ["127.0.0.1", "not-an-ip", "identity", "127.0.0.1;whoami"]

for ip in ips:
    response = requests.get(url, params={"ip": ip}, timeout=5)
    print(ip, "->", response.status_code, response.text)
