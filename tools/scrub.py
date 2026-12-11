"""Take secrets out of sketches before any data leaves this laptop.

Real sketches from GitHub sometimes carry a Wi-Fi password, an API key, an MQTT login or a private broker address.
Secrets are looked for in the sketch only, then swapped for a placeholder there and everywhere else in the row (an
AI's reasoning may quote them).
Public values stay: Wokwi's simulator Wi-Fi, public brokers, values that are already placeholders.
"""
from __future__ import annotations

import re

SECRET_NAME = re.compile(r"ssid|pass|pwd|token|auth|key|secret|chat_?id|user|mail", re.I)
NAMED = re.compile(r'\b(\w+)\s*(?:\[\s*\d*\s*\])?\s*=\s*"([^"\n]*)"|#define\s+(\w+)\s+"([^"\n]*)"')
CALL = re.compile(r"\b(?:WiFi|WiFiMulti|wifiMulti|Blynk|Firebase|client|mqtt|mqttClient)\.(?:begin|addAP|connect)\s*\(([^;\n]*)\)")
STRING = re.compile(r'"([^"\n]*)"')
TOKEN = re.compile(r'"([A-Za-z0-9_\-]{20,})"')
EMAIL = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
PRIVATE_HOST = re.compile(r"[\w-]+\.s\d+\.[\w-]+\.hivemq\.cloud|[\w.-]+\.(?:firebaseio\.com|firebasedatabase\.app)")
SAFE = re.compile(r"^$|^Wokwi-GUEST$|your|xxx|\*\*\*|<|seu|change|example|placeholder|redacted|^(?:ssid|password|pass|user|token)$", re.I)
IDENTIFIER = re.compile(r"[A-Z0-9]+(?:_[A-Z0-9]+)+")     # U8G2_SSD1306_128X64_NONAME_F_HW_I2C is a class, not a key
RANDOM_SWITCHES = 0.4               # random base62 keys switch ~0.6 of the time, hex ~0.47; names like Adafruit_PN532 ~0.3
MIN_LEN = 4                         # shorter values are too likely to be ordinary words elsewhere in a row


def _placeholder(name: str) -> str:
    lower = name.lower()
    if "ssid" in lower:
        return "your-ssid"
    if "pass" in lower or "pwd" in lower:
        return "your-password"
    if "mail" in lower:
        return "user@example.com"
    if "user" in lower:
        return "your-user"
    return "your-token"


def looks_random(value: str) -> bool:
    """True for key-like strings: letters, capitals and digits switch often, as in AIzaSyD4f9x8kq2Lm3Np."""
    chars = [c for c in value if c.isalnum()]
    kinds = ["d" if c.isdigit() else "u" if c.isupper() else "l" for c in chars]
    switches = sum(a != b for a, b in zip(kinds, kinds[1:]))
    return bool(chars) and switches / len(chars) >= RANDOM_SWITCHES


def secrets(text: str) -> dict[str, str]:
    """Each secret value in the text, with the placeholder that replaces it."""
    found: dict[str, str] = {}

    def add(value: str, placeholder: str) -> None:
        if len(value) >= MIN_LEN and not SAFE.search(value):
            found.setdefault(value, placeholder)

    for match in NAMED.finditer(text):
        name, value = (match.group(1), match.group(2)) if match.group(1) else (match.group(3), match.group(4))
        if SECRET_NAME.search(name):
            add(value, _placeholder(name))
    for match in CALL.finditer(text):
        for value in STRING.findall(match.group(1)):
            if not PRIVATE_HOST.fullmatch(value) and "." not in value:
                add(value, "your-secret")
    for value in TOKEN.findall(text):
        if re.search(r"\d", value) and re.search(r"[A-Za-z]", value) and not IDENTIFIER.fullmatch(value) and looks_random(value):
            add(value, "your-token")
    for value in EMAIL.findall(text):
        add(value, "user@example.com")
    for value in PRIVATE_HOST.findall(text):
        add(value, "your-broker.example.com")
    return found


def scrub(text: str, found: dict[str, str]) -> str:
    """Replace every found value, longest first so a value inside another is not cut in half.
    A plain word (an MQTT user called "publish") is replaced only in quotes, so client.publish() stays code."""
    for value in sorted(found, key=len, reverse=True):
        text = text.replace(f'"{value}"', f'"{found[value]}"')
        if not re.fullmatch(r"[a-z]+", value):
            text = text.replace(value, found[value])
    return text


def scrub_row(row: dict, sketch_field: str = "prompt") -> tuple[dict, int]:
    """The row with the sketch's secrets replaced in every text field, and how many values were found."""
    found = secrets(row.get(sketch_field) or "")
    clean = {key: scrub(value, found) if isinstance(value, str) else value for key, value in row.items()}
    return clean, len(found)
