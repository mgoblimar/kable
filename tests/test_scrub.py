from tools.scrub import scrub_row, secrets

SKETCH = '''#include <WiFi.h>
const char* ssid = "Casa_Silva_5G";
const char* password = "hunter22!";
#define BLYNK_AUTH_TOKEN "3ff0c1d2e3f4a5b6c7d8e9f0a1b2c3d493"
const char* mqtt_server = "52dddef9726d.s1.eu.hivemq.cloud";
// by maria.silva@gmail.com
void setup() { WiFi.begin(ssid, password); }'''


# Made up, and split so secret scanners don't mistake it for a real Google key.
FAKE_KEY = "AIza" + "SyD4f9x8kq2Lm3Np5Rs7Tv9Wx1Yz3Bc5De7"

def test_finds_named_secrets_tokens_hosts_and_emails():
    found = secrets(SKETCH)
    assert found == {
        "Casa_Silva_5G": "your-ssid",
        "hunter22!": "your-password",
        "3ff0c1d2e3f4a5b6c7d8e9f0a1b2c3d493": "your-token",
        "52dddef9726d.s1.eu.hivemq.cloud": "your-broker.example.com",
        "maria.silva@gmail.com": "user@example.com",
    }


def test_leaves_public_and_placeholder_values_alone():
    code = '''const char* ssid = "Wokwi-GUEST";
const char* password = "";
const char* mqtt_server = "broker.hivemq.com";
#define WIFI_PASSWORD "YOUR_PASSWORD"
WiFi.begin("Wokwi-GUEST", "", 6);
int ledPin = 4;'''
    assert secrets(code) == {}


def test_library_names_in_capitals_are_not_tokens():
    assert secrets('U8G2_SSD1306_128X64_NONAME_F_HW_I2C u8g2(U8G2_R0); const char* model = "U8G2_SSD1306_128X64_NONAME_F_HW_I2C";') == {}


def test_long_part_and_library_names_are_not_tokens():
    code = 'const char* a = "temperature-ds18b20"; const char* b = "wokwi-max7219-matrix"; const char* c = "Adafruit_PN532_ShieldV3";'
    assert secrets(code) == {}
    assert secrets('const char* k = "' + FAKE_KEY + '";') == {FAKE_KEY: "your-token"}


def test_a_plain_word_secret_is_replaced_only_in_quotes():
    row = {"prompt": 'const char* mqtt_user = "publish";\nvoid loop() { client.publish("t", "1"); }'}
    clean, _ = scrub_row(row)
    assert clean["prompt"] == 'const char* mqtt_user = "your-user";\nvoid loop() { client.publish("t", "1"); }'


def test_secrets_are_looked_for_in_the_sketch_only():
    clean, count = scrub_row({"prompt": "int led = 4;", "reasoning_trace": 'The key "' + FAKE_KEY + '" is unused.'})
    assert count == 0 and "AIza" in clean["reasoning_trace"]


def test_secret_in_a_direct_call_is_found():
    assert secrets('WiFi.begin("MyHome2G", "s3cretpass");') == {"MyHome2G": "your-secret", "s3cretpass": "your-secret"}


def test_row_is_scrubbed_in_every_field_and_numbers_stay():
    row = {"prompt": SKETCH, "reasoning_trace": 'It joins "Casa_Silva_5G" with hunter22! then reads GPIO 4.', "score": 27}
    clean, count = scrub_row(row)
    assert count == 5
    assert "Casa_Silva_5G" not in clean["reasoning_trace"] and "hunter22!" not in clean["reasoning_trace"]
    assert "GPIO 4" in clean["reasoning_trace"] and clean["score"] == 27
    assert 'ssid = "your-ssid"' in clean["prompt"] and "maria" not in clean["prompt"]
