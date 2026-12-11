"""Wispbyte: haelt den Render-Dienst wach. Start: python keepalive.py"""
import time, urllib.request
URL = "https://advance-iom8.onrender.com/health"
while True:
    try:
        with urllib.request.urlopen(URL, timeout=30) as r: print(time.strftime("%H:%M:%S"), r.status, flush=True)
    except Exception as e: print(time.strftime("%H:%M:%S"), "fehler:", e, flush=True)
    time.sleep(600)  # alle 10 Min (Render schlaeft nach 15 Min Inaktivitaet)
