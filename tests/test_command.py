import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

from kable.__main__ import main
from kable.check import doubts
from kable.spec import canonical

SKETCH = """#include <WiFi.h>
#include <DHT.h>
#define DHTPIN 4
#define LED_PIN 2
DHT dht(DHTPIN, DHT22);
void setup() { pinMode(LED_PIN, OUTPUT); dht.begin(); }
void loop() { digitalWrite(LED_PIN, HIGH); }
"""
ANSWER = {"board": "esp32", "parts": [{"type": "led", "pins": {"A": "2"}}, {"type": "dht22", "pins": {"SDA": "4"}}]}


@pytest.fixture
def sketch(tmp_path):
    path = tmp_path / "demo.ino"
    path.write_text(SKETCH, encoding="utf-8")
    return path


@pytest.fixture
def server(monkeypatch):
    """A stand-in model server; set .reply to choose what it says."""
    class Handler(BaseHTTPRequestHandler):
        reply, asked = json.dumps(ANSWER), []

        def do_POST(self):
            Handler.asked.append(json.loads(self.rfile.read(int(self.headers["Content-Length"]))))
            body = json.dumps({"choices": [{"message": {"content": Handler.reply}}]}).encode()
            self.send_response(200)
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *args):
            pass

    web = HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=web.serve_forever, daemon=True).start()
    monkeypatch.setenv("KABLE_URL", f"http://127.0.0.1:{web.server_port}")
    yield Handler
    web.shutdown()


def test_rules_engine_writes_a_diagram(sketch, capsys):
    assert main([str(sketch), "--engine", "rules"]) == 0
    diagram = json.loads((sketch.parent / "diagram.json").read_text(encoding="utf-8"))
    assert {"wokwi-dht22", "wokwi-led", "wokwi-resistor"} <= {p["type"] for p in diagram["parts"]}
    assert "SDA -> 4" in capsys.readouterr().out


def test_model_engine(sketch, server, capsys):
    assert main([str(sketch)]) == 0
    assert "Board: esp32" in server.asked[-1]["messages"][0]["content"]
    assert "Check these" not in capsys.readouterr().out


MADE_UP = {"board": "esp32", "parts": [{"type": "dht22", "pins": {"SDA": "4"}}, {"type": "servo", "pins": {"PWM": "27"}}]}


def test_rules_step_in_when_the_model_answer_fails_the_code_check(sketch, server, capsys):
    server.reply = json.dumps(MADE_UP)
    assert main([str(sketch)]) == 0
    out = capsys.readouterr().out
    assert "LED: A -> 2" in out and "Servo" not in out and "uses the plain rules instead" in out


def test_made_up_pin_is_pointed_out_when_the_rules_do_no_better(sketch, server, capsys, monkeypatch):
    monkeypatch.setattr("kable.engine.guess", lambda code, board: canonical({"board": board, "parts": [{"type": "led", "pins": {"A": "33"}}]}))
    server.reply = json.dumps(MADE_UP)
    assert main([str(sketch)]) == 0
    out = capsys.readouterr().out
    assert "GPIO27 is in the diagram" in out and "uses GPIO2 but" in out and "plain rules" not in out


def test_part_outside_the_catalogue_is_pointed_out(sketch, server, capsys):
    server.reply = json.dumps({"board": "esp32", "parts": [{"type": "dht22", "pins": {"SDA": "4"}},
                                                           {"type": "laser", "pins": {"OUT": "2"}}]})
    assert main([str(sketch)]) == 0
    out = capsys.readouterr().out
    assert "laser (can't be drawn): 2" in out and "named a part I don't know ('laser')" in out


def test_bad_reply_writes_nothing(sketch, server, capsys):
    server.reply = "Sure! Here is your diagram"
    assert main([str(sketch)]) == 1
    assert "wasn't usable" in capsys.readouterr().err and not (sketch.parent / "diagram.json").exists()


def test_will_not_overwrite(sketch):
    (sketch.parent / "diagram.json").write_text("mine", encoding="utf-8")
    assert main([str(sketch), "--engine", "rules"]) == 1
    assert (sketch.parent / "diagram.json").read_text(encoding="utf-8") == "mine"
    assert main([str(sketch), "--engine", "rules", "--force"]) == 0


def test_clear_errors(sketch, monkeypatch, capsys):
    monkeypatch.delenv("KABLE_URL", raising=False)
    assert main([str(sketch)]) == 1
    monkeypatch.setenv("KABLE_URL", "http://example.com")
    assert main([str(sketch)]) == 1
    err = capsys.readouterr().err
    assert "No model is set up" in err and "https://" in err
    assert main([str(sketch.parent / "missing.ino"), "--engine", "rules"]) == 1


def test_right_answer_has_no_doubts():
    assert doubts(canonical(ANSWER), SKETCH) == []
