"""Code people write for each part, with @PIN placeholders.

@SDA, @TRIG ... become the pin as the sketch spells it. @obj is the object, @v a variable, @fn a function,
@N a number that has nothing to do with pins. The answer is built from the pins that appear here, so a
label can't disagree with its code.
"""
from __future__ import annotations

from dataclasses import dataclass, field


@dataclass(frozen=True)
class Snippet:
    glob: str = ""
    setup: str = ""
    loop: str = ""
    inc: str = ""
    func: str = ""
    board: str = ""                                  # only for this board
    choice: dict[str, str] = field(default_factory=dict)
    hidden: dict[str, str] = field(default_factory=dict)   # our pin -> SPI signal the code leaves to the hardware


S = Snippet


def _out(*pins: str) -> str:
    return "\n".join(f"pinMode(@{p}, OUTPUT);" for p in pins)


_BLINK = "digitalWrite(@A, HIGH);\ndelay(@N);\ndigitalWrite(@A, LOW);\ndelay(@N);"
_LOW, _HIGH = {"active": "low"}, {"active": "high"}
_SONAR = ("digitalWrite(@TRIG, LOW);\ndelayMicroseconds(2);\ndigitalWrite(@TRIG, HIGH);\n"
          "delayMicroseconds(10);\ndigitalWrite(@TRIG, LOW);\n")
_SEG = "ABCDEFG"
_SEG_LIST = ", ".join(f"@{s}" for s in _SEG)
_DIGIT_TABLE = "const byte digits[10] = {0x3F, 0x06, 0x5B, 0x4F, 0x66, 0x6D, 0x7D, 0x07, 0x7F, 0x6F};\n"
_KEYS4 = ("const byte ROWS = 4;\nconst byte COLS = 4;\nchar keys[ROWS][COLS] = {\n  {'1','2','3','A'},\n  {'4','5','6','B'},\n"
          "  {'7','8','9','C'},\n  {'*','0','#','D'}\n};\n")
_KEYS3 = ("const byte ROWS = 4;\nconst byte COLS = 3;\nchar hexaKeys[ROWS][COLS] = {\n  {'1','2','3'},\n  {'4','5','6'},\n"
          "  {'7','8','9'},\n  {'*','0','#'}\n};\n")
_ANALOG = "int @v = analogRead(@{0});\nSerial.println(@v);"


def _analog_digital(a: str, d: str) -> list[Snippet]:
    return [
        S(loop=_ANALOG.replace("{0}", a)),
        S(setup=f"pinMode(@{a}, INPUT);", loop=f"int @v = analogRead(@{a});\nif (@v > @N) {{\n  Serial.println(\"High\");\n}}"),
        S(setup=f"pinMode(@{d}, INPUT);", loop=f"if (digitalRead(@{d}) == LOW) {{\n  Serial.println(\"Detected\");\n}}"),
        S(setup=f"pinMode(@{d}, INPUT);\npinMode(@{a}, INPUT);",
          loop=f"int @v = analogRead(@{a});\nbool @vFlag = digitalRead(@{d});\nSerial.print(@v);\nSerial.println(@vFlag);"),
        S(loop=f"float @v = analogRead(@{a}) * 100.0 / 4095.0;\nSerial.printf(\"level: %.1f\\n\", @v);", board="esp32"),
    ]


SNIPPETS: dict[str, list[Snippet]] = {
    "led": [
        S(setup=_out("A"), loop=_BLINK),
        S(glob="bool @vState = false;", setup=_out("A"), loop="@vState = !@vState;\ndigitalWrite(@A, @vState);\ndelay(@N);"),
        S(setup=_out("A") + "\ndigitalWrite(@A, LOW);", loop="if (millis() / 1000 % 2) digitalWrite(@A, HIGH);\nelse digitalWrite(@A, LOW);"),
        S(setup=_out("A"), loop="for (int i = 0; i <= 255; i += 5) {\n  analogWrite(@A, i);\n  delay(@N);\n}"),
        S(setup="ledcSetup(0, 5000, 8);\nledcAttachPin(@A, 0);", loop="ledcWrite(0, @N);", board="esp32"),
        S(setup="ledcAttach(@A, 5000, 8);", loop="ledcWrite(@A, @N);", board="esp32"),
        S(setup="gpio_set_direction((gpio_num_t)@A, GPIO_MODE_OUTPUT);", loop="gpio_set_level((gpio_num_t)@A, 1);", board="esp32"),
        S(setup=_out("A"), loop="@fn(@A, 3);", func="void @fn(int pin, int times) {\n  for (int i = 0; i < times; i++) {\n    digitalWrite(pin, HIGH);\n    delay(100);\n    digitalWrite(pin, LOW);\n    delay(100);\n  }\n}"),
    ],
    "rgb_led": [
        S(setup=_out("R", "G", "B"), func="void @fn(int r, int g, int b) {\n  analogWrite(@R, r);\n  analogWrite(@G, g);\n  analogWrite(@B, b);\n}",
          loop="@fn(255, 0, 0);  // red\ndelay(@N);\n@fn(0, 255, 0);  // green\ndelay(@N);\n@fn(0, 0, 0);  // off", choice={"common": "cathode"}),
        S(setup=_out("R", "G", "B"), func="void @fn(int r, int g, int b) {\n  analogWrite(@R, 255 - r);\n  analogWrite(@G, 255 - g);\n  analogWrite(@B, 255 - b);\n}",
          loop="@fn(255, 0, 0);\ndelay(@N);\n@fn(0, 0, 255);\ndelay(@N);", choice={"common": "anode"}),
        S(setup=_out("R", "G", "B"), loop="// red on\ndigitalWrite(@R, HIGH);\ndigitalWrite(@G, LOW);\ndigitalWrite(@B, LOW);\ndelay(@N);", choice={"common": "cathode"}),
        S(setup=_out("R", "G", "B"), loop="// red on (common anode, LOW = on)\ndigitalWrite(@R, LOW);\ndigitalWrite(@G, HIGH);\ndigitalWrite(@B, HIGH);\ndelay(@N);", choice={"common": "anode"}),
    ],
    "neopixel": [
        S(inc="Adafruit_NeoPixel.h", glob="#define NUMPIXELS @N\nAdafruit_NeoPixel @obj(NUMPIXELS, @DIN, NEO_GRB + NEO_KHZ800);",
          setup="@obj.begin();\n@obj.show();", loop="@obj.setPixelColor(0, @obj.Color(150, 0, 0));\n@obj.show();"),
        S(inc="Adafruit_NeoPixel.h", glob="Adafruit_NeoPixel @obj = Adafruit_NeoPixel(@N, @DIN, NEO_GRB + NEO_KHZ800);",
          setup="@obj.begin();\n@obj.setBrightness(50);", loop="for (int i = 0; i < @obj.numPixels(); i++) {\n  @obj.setPixelColor(i, 0, 0, 255);\n}\n@obj.show();"),
        S(inc="FastLED.h", glob="#define NUM_LEDS @N\nCRGB @obj[NUM_LEDS];", setup="FastLED.addLeds<WS2812B, @DIN, GRB>(@obj, NUM_LEDS);",
          loop="fill_rainbow(@obj, NUM_LEDS, millis() / 10);\nFastLED.show();"),
        S(inc="FastLED.h", glob="CRGB @obj[@N];", setup="FastLED.addLeds<NEOPIXEL, @DIN>(@obj, @N);", loop="@obj[0] = CRGB::Red;\nFastLED.show();"),
    ],
    "button": [
        S(setup="pinMode(@OUT, INPUT_PULLUP);", loop="if (digitalRead(@OUT) == LOW) {\n  Serial.println(\"Pressed\");\n}", choice=_LOW),
        S(setup="pinMode(@OUT, INPUT_PULLUP);", glob="bool @vLast = HIGH;\nunsigned long @vTime = 0;",
          loop="bool @v = digitalRead(@OUT);\nif (@v != @vLast && millis() - @vTime > 50) {\n  @vTime = millis();\n  if (@v == LOW) Serial.println(\"click\");\n  @vLast = @v;\n}", choice=_LOW),
        S(setup="pinMode(@OUT, INPUT_PULLUP);\nattachInterrupt(digitalPinToInterrupt(@OUT), @fn, FALLING);", glob="volatile int @v = 0;",
          func="void @fn() {\n  @v++;\n}", loop="Serial.println(@v);", choice=_LOW),
        S(setup="pinMode(@OUT, INPUT);", loop="if (digitalRead(@OUT) == HIGH) {\n  Serial.println(\"Pressed\");\n}", choice=_HIGH),
        S(setup="pinMode(@OUT, INPUT);", loop="int @v = digitalRead(@OUT);\nif (@v) {\n  Serial.println(\"button on\");\n}", choice=_HIGH),
        S(setup="pinMode(@OUT, INPUT_PULLDOWN);", loop="if (digitalRead(@OUT)) {\n  Serial.println(\"Pressed\");\n}", choice=_HIGH, board="esp32"),
        S(inc="Bounce2.h", glob="Bounce @obj = Bounce();", setup="@obj.attach(@OUT, INPUT_PULLUP);\n@obj.interval(25);", loop="@obj.update();\nif (@obj.fell()) Serial.println(\"fell\");", choice=_LOW),
        S(inc="ezButton.h", glob="ezButton @obj(@OUT);", setup="@obj.setDebounceTime(50);", loop="@obj.loop();\nif (@obj.isPressed()) Serial.println(\"pressed\");", choice=_LOW),
        S(inc="OneButton.h", glob="OneButton @obj(@OUT, true);", setup="@obj.attachClick(@fn);", func="void @fn() {\n  Serial.println(\"click\");\n}", loop="@obj.tick();", choice=_LOW),
    ],
    "switch": [
        S(setup="pinMode(@OUT, INPUT);", loop="bool @v = digitalRead(@OUT);\nSerial.println(@v ? \"ON\" : \"OFF\");"),
        S(setup="pinMode(@OUT, INPUT_PULLUP);", loop="if (digitalRead(@OUT) == HIGH) {\n  Serial.println(\"mode A\");\n} else {\n  Serial.println(\"mode B\");\n}"),
    ],
    "potentiometer": [
        S(loop=_ANALOG.replace("{0}", "SIG")),
        S(setup="pinMode(@SIG, INPUT);", loop="int @v = map(analogRead(@SIG), 0, 4095, 0, 100);\nSerial.println(@v);", board="esp32"),
        S(loop="int @v = map(analogRead(@SIG), 0, 1023, 0, 180);\nSerial.println(@v);", board="arduino"),
        S(loop="float @v = analogRead(@SIG) * (3.3 / 4095.0);\nSerial.println(@v);", setup="analogReadResolution(12);", board="esp32"),
    ],
    "joystick": [
        S(setup="pinMode(@SEL, INPUT_PULLUP);", loop="int @vX = analogRead(@HORZ);\nint @vY = analogRead(@VERT);\nbool @vB = digitalRead(@SEL) == LOW;\nSerial.print(@vX);\nSerial.print(\",\");\nSerial.println(@vY);"),
        S(loop="int @vX = analogRead(@HORZ);\nint @vY = analogRead(@VERT);\nif (@vX < @N) Serial.println(\"right\");\nif (@vY > @N) Serial.println(\"up\");"),
    ],
    "encoder": [
        S(glob="int @v = 0;\nint @vLast = HIGH;", setup="pinMode(@CLK, INPUT);\npinMode(@DT, INPUT);\npinMode(@SW, INPUT_PULLUP);",
          loop="int @vNow = digitalRead(@CLK);\nif (@vNow != @vLast && @vNow == LOW) {\n  if (digitalRead(@DT) == HIGH) @v++;\n  else @v--;\n}\n@vLast = @vNow;\nif (digitalRead(@SW) == LOW) @v = 0;"),
        S(glob="volatile long @v = 0;", setup="pinMode(@CLK, INPUT_PULLUP);\npinMode(@DT, INPUT_PULLUP);\nattachInterrupt(digitalPinToInterrupt(@CLK), @fn, FALLING);",
          func="void @fn() {\n  if (digitalRead(@DT)) @v++;\n  else @v--;\n}", loop="Serial.println(@v);"),
        S(inc="ESP32Encoder.h", glob="ESP32Encoder @obj;", setup="@obj.attachHalfQuad(@DT, @CLK);\n@obj.setCount(0);", loop="Serial.println((int32_t)@obj.getCount());", board="esp32"),
        S(inc="Encoder.h", glob="Encoder @obj(@DT, @CLK);", loop="long @v = @obj.read();\nSerial.println(@v);", board="arduino"),
    ],
    "keypad": [
        S(inc="Keypad.h", glob=_KEYS4 + "byte rowPins[ROWS] = {@R1, @R2, @R3, @R4};\nbyte colPins[COLS] = {@C1, @C2, @C3, @C4};\nKeypad @obj = Keypad(makeKeymap(keys), rowPins, colPins, ROWS, COLS);",
          loop="char @v = @obj.getKey();\nif (@v) {\n  Serial.println(@v);\n}"),
        S(inc="Keypad.h", glob=_KEYS3 + "uint8_t rowPins[ROWS] = { @R1, @R2, @R3, @R4 };\nuint8_t colPins[COLS] = { @C1, @C2, @C3 };\nKeypad @obj(makeKeymap(hexaKeys), rowPins, colPins, ROWS, COLS);",
          loop="char @v = @obj.getKey();\nif (@v != NO_KEY) Serial.print(@v);"),
    ],
    "buzzer": [
        S(setup=_out("SIG"), loop="tone(@SIG, 1000);\ndelay(@N);\nnoTone(@SIG);"),
        S(setup=_out("SIG"), loop="digitalWrite(@SIG, HIGH);\ndelay(@N);\ndigitalWrite(@SIG, LOW);"),
        S(loop="tone(@SIG, 262, 250);\ndelay(@N);"),
        S(setup="ledcSetup(2, 2000, 8);\nledcAttachPin(@SIG, 2);", loop="ledcWriteTone(2, 880);\ndelay(@N);\nledcWriteTone(2, 0);", board="esp32"),
        S(setup=_out("SIG"), func="void @fn(int ms) {\n  tone(@SIG, 2000);\n  delay(ms);\n  noTone(@SIG);\n}", loop="@fn(@N);"),
    ],
    "servo": [
        S(inc="ESP32Servo.h", glob="Servo @obj;", setup="@obj.attach(@PWM);", loop="@obj.write(90);\ndelay(@N);\n@obj.write(0);", board="esp32"),
        S(inc="ESP32Servo.h", glob="Servo @obj;", setup="@obj.setPeriodHertz(50);\n@obj.attach(@PWM, 500, 2400);", loop="for (int pos = 0; pos <= 180; pos++) {\n  @obj.write(pos);\n  delay(15);\n}", board="esp32"),
        S(inc="Servo.h", glob="Servo @obj;", setup="@obj.attach(@PWM);\n@obj.write(0);", loop="@obj.write(180);\ndelay(@N);\n@obj.write(0);\ndelay(@N);", board="arduino"),
        S(inc="Servo.h", glob="Servo @obj;\nint @v = 0;", setup="@obj.attach(@PWM);", loop="@v = (@v + 10) % 180;\n@obj.write(@v);\ndelay(15);", board="arduino"),
    ],
    "relay": [
        S(setup=_out("IN"), loop="digitalWrite(@IN, HIGH);\ndelay(@N);\ndigitalWrite(@IN, LOW);"),
        S(setup=_out("IN") + "\ndigitalWrite(@IN, HIGH);  // relay off", loop="if (millis() > @N) digitalWrite(@IN, LOW);"),
        S(setup=_out("IN"), glob="bool @vOn = false;", func="void @fn(bool on) {\n  @vOn = on;\n  digitalWrite(@IN, on ? HIGH : LOW);\n}", loop="@fn(!@vOn);\ndelay(@N);"),
    ],
    "stepper_driver": [
        S(setup=_out("STEP", "DIR"), glob="const int stepsPerRevolution = 200;", loop="digitalWrite(@DIR, HIGH);\nfor (int i = 0; i < stepsPerRevolution; i++) {\n  digitalWrite(@STEP, HIGH);\n  delayMicroseconds(@N);\n  digitalWrite(@STEP, LOW);\n  delayMicroseconds(@N);\n}"),
        S(setup=_out("STEP", "DIR", "ENABLE") + "\ndigitalWrite(@ENABLE, LOW);", loop="digitalWrite(@DIR, LOW);\ndigitalWrite(@STEP, HIGH);\ndelayMicroseconds(@N);\ndigitalWrite(@STEP, LOW);"),
        S(inc="AccelStepper.h", glob="AccelStepper @obj(AccelStepper::DRIVER, @STEP, @DIR);", setup="@obj.setMaxSpeed(@N);\n@obj.setAcceleration(500);", loop="if (@obj.distanceToGo() == 0) @obj.moveTo(-@obj.currentPosition());\n@obj.run();"),
        S(inc="AccelStepper.h", glob="AccelStepper @obj(1, @STEP, @DIR);", setup="@obj.setSpeed(@N);", loop="@obj.runSpeed();"),
    ],
    "dht22": [
        S(inc="DHT.h", glob="#define DHTTYPE DHT22\nDHT @obj(@SDA, DHTTYPE);", setup="@obj.begin();", loop="float @vH = @obj.readHumidity();\nfloat @vT = @obj.readTemperature();\nif (isnan(@vH) || isnan(@vT)) {\n  Serial.println(\"Failed to read from DHT sensor!\");\n}"),
        S(inc="DHT.h", glob="DHT @obj(@SDA, DHT11);", setup="@obj.begin();", loop="float @v = @obj.readTemperature();\nSerial.println(@v);\ndelay(2000);"),
        S(inc="DHTesp.h", glob="DHTesp @obj;", setup="@obj.setup(@SDA, DHTesp::DHT22);", loop="TempAndHumidity @v = @obj.getTempAndHumidity();\nSerial.println(\"Temp: \" + String(@v.temperature, 2));", board="esp32"),
        S(inc="DHT.h", glob="DHT @obj = DHT(@SDA, DHT22);", setup="@obj.begin();", loop="Serial.print(@obj.readHumidity());"),
    ],
    "ds18b20": [
        S(inc="OneWire.h,DallasTemperature.h", glob="OneWire oneWire(@DQ);\nDallasTemperature @obj(&oneWire);", setup="@obj.begin();", loop="@obj.requestTemperatures();\nfloat @v = @obj.getTempCByIndex(0);\nSerial.println(@v);"),
    ],
    "hcsr04": [
        S(setup="pinMode(@TRIG, OUTPUT);\npinMode(@ECHO, INPUT);", loop=_SONAR + "long @vT = pulseIn(@ECHO, HIGH);\nfloat @v = @vT * 0.034 / 2;\nSerial.println(@v);"),
        S(setup="pinMode(@TRIG, OUTPUT);\npinMode(@ECHO, INPUT);", func="float @fn() {\n" + "\n".join("  " + x for x in _SONAR.strip().split("\n")) + "\n  return pulseIn(@ECHO, HIGH) / 58.0;\n}", loop="float @v = @fn();\nif (@v < @N) Serial.println(\"near\");"),
        S(setup="pinMode(@TRIG, OUTPUT);\npinMode(@ECHO, INPUT);", func="long @fn(int t, int e) {\n  digitalWrite(t, LOW);\n  delayMicroseconds(2);\n  digitalWrite(t, HIGH);\n  delayMicroseconds(10);\n  digitalWrite(t, LOW);\n  return pulseIn(e, HIGH) / 58;\n}", loop="long @v = @fn(@TRIG, @ECHO);\nSerial.println(@v);"),
        S(inc="NewPing.h", glob="#define MAX_DISTANCE 200\nNewPing @obj(@TRIG, @ECHO, MAX_DISTANCE);", loop="unsigned int @v = @obj.ping_cm();\nSerial.println(@v);"),
        S(inc="Ultrasonic.h", glob="Ultrasonic @obj(@TRIG, @ECHO);", loop="int @v = @obj.read();\nSerial.println(@v);"),
    ],
    "pir": [
        S(setup="pinMode(@OUT, INPUT);", loop="int @v = digitalRead(@OUT);\nif (@v == HIGH) {\n  Serial.println(\"Motion detected!\");\n}"),
        S(glob="volatile bool @vSeen = false;", setup="pinMode(@OUT, INPUT);\nattachInterrupt(digitalPinToInterrupt(@OUT), @fn, RISING);", func="void @fn() {\n  @vSeen = true;\n}", loop="if (@vSeen) {\n  Serial.println(\"motion\");\n  @vSeen = false;\n}"),
    ],
    "ldr": _analog_digital("AO", "DO"),
    "gas_sensor": _analog_digital("AOUT", "DOUT"),
    "ntc": [
        S(glob="const float BETA = 3950;", loop="int @vRaw = analogRead(@OUT);\nfloat @v = 1 / (log(1 / (1023. / @vRaw - 1)) / BETA + 1.0 / 298.15) - 273.15;\nSerial.println(@v);", board="arduino"),
        S(glob="const float BETA = 3950;", loop="int @vRaw = analogRead(@OUT);\nfloat @v = 1 / (log(1 / (4095. / @vRaw - 1)) / BETA + 1.0 / 298.15) - 273.15;\nSerial.println(@v);", board="esp32"),
    ],
    "ir_receiver": [
        S(inc="IRremote.h", glob="IRrecv @obj(@DAT);\ndecode_results results;", setup="@obj.enableIRIn();", loop="if (@obj.decode(&results)) {\n  Serial.println(results.value, HEX);\n  @obj.resume();\n}"),
        S(inc="IRremote.hpp", setup="IrReceiver.begin(@DAT, ENABLE_LED_FEEDBACK);", loop="if (IrReceiver.decode()) {\n  Serial.println(IrReceiver.decodedIRData.command);\n  IrReceiver.resume();\n}"),
        S(inc="IRremoteESP8266.h,IRrecv.h", glob="IRrecv @obj(@DAT);\ndecode_results results;", setup="@obj.enableIRIn();", loop="if (@obj.decode(&results)) @obj.resume();", board="esp32"),
    ],
    "hx711": [
        S(inc="HX711.h", glob="HX711 @obj;\nfloat calibration_factor = @N;", setup="@obj.begin(@DT, @SCK);\n@obj.set_scale(calibration_factor);\n@obj.tare();", loop="float @v = @obj.get_units(5);\nSerial.println(@v);"),
    ],
    "mpu6050": [
        S(inc="Adafruit_MPU6050.h,Adafruit_Sensor.h,Wire.h", glob="Adafruit_MPU6050 @obj;", setup="if (!@obj.begin()) {\n  Serial.println(\"MPU6050 not found\");\n}", loop="sensors_event_t a, g, temp;\n@obj.getEvent(&a, &g, &temp);\nSerial.println(a.acceleration.x);"),
        S(inc="Wire.h,MPU6050.h", glob="MPU6050 @obj;\nint16_t ax, ay, az;", setup="@obj.initialize();", loop="@obj.getAcceleration(&ax, &ay, &az);\nSerial.println(ax);"),
        S(inc="Wire.h", glob="const int MPU_ADDR = 0x68;", setup="Wire.beginTransmission(MPU_ADDR);\nWire.write(0x6B);\nWire.write(0);\nWire.endTransmission(true);", loop="Wire.beginTransmission(MPU_ADDR);\nWire.write(0x3B);\nWire.endTransmission(false);\nWire.requestFrom(MPU_ADDR, 14, true);"),
    ],
    "ds1307": [
        S(inc="Wire.h,RTClib.h", glob="RTC_DS1307 @obj;", setup="if (!@obj.begin()) {\n  Serial.println(\"Couldn't find RTC\");\n}\n@obj.adjust(DateTime(F(__DATE__), F(__TIME__)));", loop="DateTime @v = @obj.now();\nSerial.println(@v.hour());"),
    ],
    "bmp180": [
        S(inc="Wire.h,Adafruit_BMP085.h", glob="Adafruit_BMP085 @obj;", setup="if (!@obj.begin()) {\n  Serial.println(\"BMP180 not found\");\n}", loop="Serial.println(@obj.readPressure());"),
    ],
    "oled": [
        S(inc="Wire.h,Adafruit_GFX.h,Adafruit_SSD1306.h", glob="#define SCREEN_WIDTH 128\n#define SCREEN_HEIGHT 64\n#define OLED_RESET -1\nAdafruit_SSD1306 @obj(SCREEN_WIDTH, SCREEN_HEIGHT, &Wire, OLED_RESET);", setup="if (!@obj.begin(SSD1306_SWITCHCAPVCC, 0x3C)) {\n  Serial.println(F(\"SSD1306 allocation failed\"));\n}\n@obj.clearDisplay();", loop="@obj.setCursor(0, 10);\n@obj.print(\"Hello\");\n@obj.display();"),
        S(inc="U8g2lib.h,Wire.h", glob="U8G2_SSD1306_128X64_NONAME_F_HW_I2C @obj(U8G2_R0, U8X8_PIN_NONE);", setup="@obj.begin();", loop="@obj.clearBuffer();\n@obj.setFont(u8g2_font_ncenB08_tr);\n@obj.drawStr(0, 24, \"Hi\");\n@obj.sendBuffer();"),
        S(inc="Wire.h,Adafruit_SSD1306.h", glob="Adafruit_SSD1306 @obj(128, 64, &Wire, -1);", setup="@obj.begin(SSD1306_SWITCHCAPVCC, 0x3C);\n@obj.setTextSize(1);\n@obj.setTextColor(WHITE);", loop="@obj.println(millis());\n@obj.display();"),
    ],
    "lcd1602_i2c": [
        S(inc="Wire.h,LiquidCrystal_I2C.h", glob="LiquidCrystal_I2C @obj(0x27, 16, 2);", setup="@obj.init();\n@obj.backlight();", loop="@obj.setCursor(0, 0);\n@obj.print(\"Hello\");"),
        S(inc="LiquidCrystal_I2C.h", glob="#define I2C_ADDR 0x27\n#define LCD_COLUMNS 16\n#define LCD_LINES 2\nLiquidCrystal_I2C @obj(I2C_ADDR, LCD_COLUMNS, LCD_LINES);", setup="@obj.begin(16, 2);\n@obj.backlight();", loop="@obj.setCursor(0, 1);\n@obj.print(millis() / 1000);"),
    ],
    "lcd2004_i2c": [
        S(inc="Wire.h,LiquidCrystal_I2C.h", glob="LiquidCrystal_I2C @obj(0x27, 20, 4);", setup="@obj.init();\n@obj.backlight();", loop="@obj.setCursor(0, 3);\n@obj.print(\"Hello\");"),
        S(inc="LiquidCrystal_I2C.h", glob="const int lcdCols = 20;\nconst int lcdRows = 4;\nLiquidCrystal_I2C @obj(0x27, lcdCols, lcdRows);", setup="@obj.init();\n@obj.backlight();", loop="@obj.setCursor(0, 2);\n@obj.print(millis());"),
    ],
    "lcd1602": [
        S(inc="LiquidCrystal.h", glob="LiquidCrystal @obj(@RS, @E, @D4, @D5, @D6, @D7);", setup="@obj.begin(16, 2);\n@obj.print(\"hello, world!\");", loop="@obj.setCursor(0, 1);\n@obj.print(millis() / 1000);"),
    ],
    "lcd2004": [
        S(inc="LiquidCrystal.h", glob="LiquidCrystal @obj(@RS, @E, @D4, @D5, @D6, @D7);", setup="@obj.begin(20, 4);", loop="@obj.setCursor(0, 3);\n@obj.print(\"Ready\");"),
    ],
    "tm1637": [
        S(inc="TM1637Display.h", glob="TM1637Display @obj(@CLK, @DIO);", setup="@obj.setBrightness(0x0f);", loop="@obj.showNumberDec(@N, true);"),
        S(inc="TM1637.h", glob="TM1637 @obj(@CLK, @DIO);", setup="@obj.init();\n@obj.set(BRIGHT_TYPICAL);", loop="@obj.display(0, 1);"),
    ],
    "max7219": [
        S(inc="LedControl.h", glob="LedControl @obj = LedControl(@DIN, @CLK, @CS, 1);", setup="@obj.shutdown(0, false);\n@obj.setIntensity(0, 8);\n@obj.clearDisplay(0);", loop="@obj.setLed(0, 3, 3, true);"),
        S(inc="MD_Parola.h,MD_MAX72xx.h,SPI.h", glob="#define HARDWARE_TYPE MD_MAX72XX::PAROLA_HW\n#define MAX_DEVICES 4\nMD_Parola @obj = MD_Parola(HARDWARE_TYPE, @DIN, @CLK, @CS, MAX_DEVICES);", setup="@obj.begin();\n@obj.displayText(\"Hello\", PA_CENTER, 50, 0, PA_SCROLL_LEFT, PA_SCROLL_LEFT);", loop="if (@obj.displayAnimate()) @obj.displayReset();"),
        S(inc="MD_Parola.h,MD_MAX72xx.h,SPI.h", glob="#define MAX_DEVICES 4\nMD_Parola @obj(MD_MAX72XX::PAROLA_HW, @CS, MAX_DEVICES);", setup="@obj.begin();", loop="@obj.print(millis() / 1000);", hidden={"DIN": "MOSI", "CLK": "SCK"}),
    ],
    "seven_segment": [
        S(glob="const int segmentPins[] = {" + _SEG_LIST + "};\n" + _DIGIT_TABLE, setup="for (int i = 0; i < 7; i++) pinMode(segmentPins[i], OUTPUT);",
          loop="int n = millis() / 1000 % 10;\nfor (int i = 0; i < 7; i++) digitalWrite(segmentPins[i], bitRead(digits[n], i));", choice={"common": "cathode"}),
        S(glob="int segPins[7] = {" + _SEG_LIST + "};  // a b c d e f g\n" + _DIGIT_TABLE, setup="for (int i = 0; i < 7; i++) {\n  pinMode(segPins[i], OUTPUT);\n}",
          loop="int n = millis() / 1000 % 10;\nfor (int i = 0; i < 7; i++) digitalWrite(segPins[i], !bitRead(digits[n], i));", choice={"common": "anode"}),
        S(setup=_out(*_SEG), func="void @fn() {\n" + "\n".join(f"  digitalWrite(@{s}, {'LOW' if s in 'ADEFG' else 'HIGH'});" for s in _SEG) + "\n}", loop="@fn();  // shows 1", choice={"common": "cathode"}),
        S(inc="SevSeg.h", glob="SevSeg @obj;", setup="byte numDigits = 4;\nbyte digitPins[] = {@DIG1, @DIG2, @DIG3, @DIG4};\nbyte segmentPins[] = {" + _SEG_LIST + ", @DP};\n@obj.begin(COMMON_ANODE, numDigits, digitPins, segmentPins, true);", loop="@obj.setNumber(@N);\n@obj.refreshDisplay();", choice={"common": "anode"}),
        S(inc="SevSeg.h", glob="SevSeg @obj;", setup="byte numDigits = 4;\nbyte digitPins[] = {@DIG1, @DIG2, @DIG3, @DIG4};\nbyte segmentPins[] = {" + _SEG_LIST + ", @DP};\n@obj.begin(COMMON_CATHODE, numDigits, digitPins, segmentPins, true);", loop="@obj.setNumber(@N);\n@obj.refreshDisplay();", choice={"common": "cathode"}),
    ],
    "shift_register": [
        S(setup=_out("STCP", "SHCP", "DS"), loop="digitalWrite(@STCP, LOW);\nshiftOut(@DS, @SHCP, MSBFIRST, 0b10101010);\ndigitalWrite(@STCP, HIGH);\ndelay(@N);"),
        S(setup=_out("DS", "STCP", "SHCP"), func="void @fn(byte value) {\n  digitalWrite(@STCP, LOW);\n  shiftOut(@DS, @SHCP, LSBFIRST, value);\n  digitalWrite(@STCP, HIGH);\n}", loop="for (int i = 0; i < 8; i++) {\n  @fn(1 << i);\n  delay(@N);\n}"),
    ],
    "sd_card": [
        S(inc="SPI.h,SD.h", glob="File dataFile;", setup="if (!SD.begin(@CS)) {\n  Serial.println(\"Card failed\");\n}", loop="dataFile = SD.open(\"/log.txt\", FILE_WRITE);\nif (dataFile) {\n  dataFile.println(millis());\n  dataFile.close();\n}"),
    ],
    "ili9341": [
        S(inc="SPI.h,Adafruit_GFX.h,Adafruit_ILI9341.h", glob="Adafruit_ILI9341 @obj = Adafruit_ILI9341(@CS, @DC, @RST);", setup="@obj.begin();\n@obj.setRotation(1);", loop="@obj.fillScreen(ILI9341_BLACK);\n@obj.println(\"Hello\");"),
        S(inc="SPI.h,Adafruit_GFX.h,Adafruit_ILI9341.h", glob="Adafruit_ILI9341 @obj(@CS, @DC);", setup="@obj.begin();", loop="@obj.setCursor(20, 120);\n@obj.print(millis());"),
        S(inc="Adafruit_GFX.h,Adafruit_ILI9341.h", glob="Adafruit_ILI9341 @obj(@CS, @DC, @MOSI, @SCK, @RST);", setup="@obj.begin();", loop="@obj.drawPixel(10, 10, ILI9341_RED);"),
    ],
    "mfrc522": [
        S(inc="SPI.h,MFRC522.h", glob="MFRC522 @obj(@CS, @RST);", setup="@obj.PCD_Init();", loop="if (@obj.PICC_IsNewCardPresent() && @obj.PICC_ReadCardSerial()) {\n  Serial.println(@obj.uid.uidByte[0], HEX);\n  @obj.PICC_HaltA();\n}"),
    ],
}

# Modules Kable can't draw. Every @P in the code is one of their pins.
OTHERS: list[tuple[str, Snippet]] = [
    ("NEO-6M GPS", S(inc="TinyGPSPlus.h", glob="TinyGPSPlus @obj;\nHardwareSerial gpsSerial(2);", setup="gpsSerial.begin(9600, SERIAL_8N1, @P1, @P2);", loop="while (gpsSerial.available()) @obj.encode(gpsSerial.read());", board="esp32")),
    ("HC-05 Bluetooth", S(inc="SoftwareSerial.h", glob="SoftwareSerial BTSerial(@P1, @P2);", setup="BTSerial.begin(9600);", loop="if (BTSerial.available()) Serial.write(BTSerial.read());", board="arduino")),
    ("SIM800L GSM", S(inc="SoftwareSerial.h", glob="SoftwareSerial sim800l(@P1, @P2);", setup="sim800l.begin(9600);\nsim800l.println(\"AT\");", loop="if (sim800l.available()) Serial.write(sim800l.read());", board="arduino")),
    ("L298N motor driver", S(setup=_out("P1", "P2", "P3"), loop="// motor forward\ndigitalWrite(@P1, HIGH);\ndigitalWrite(@P2, LOW);\nanalogWrite(@P3, @N);")),
    ("L298N motor driver", S(setup=_out("P1", "P2", "P3", "P4"), func="void moveForward() {\n  digitalWrite(@P1, HIGH);\n  digitalWrite(@P2, LOW);\n  digitalWrite(@P3, HIGH);\n  digitalWrite(@P4, LOW);\n}", loop="moveForward();")),
    ("stepper motor", S(inc="Stepper.h", glob="const int stepsPerRevolution = 2048;\nStepper @obj(stepsPerRevolution, @P1, @P2, @P3, @P4);", setup="@obj.setSpeed(10);", loop="@obj.step(stepsPerRevolution);")),
    ("nRF24L01 radio", S(inc="SPI.h,nRF24L01.h,RF24.h", glob="RF24 @obj(@P1, @P2);  // CE, CSN\nconst byte address[6] = \"00001\";", setup="@obj.begin();\n@obj.openWritingPipe(address);", loop="const char text[] = \"Hi\";\n@obj.write(&text, sizeof(text));")),
    ("LoRa SX1278", S(inc="SPI.h,LoRa.h", setup="LoRa.setPins(@P1, @P2, @P3);\nif (!LoRa.begin(433E6)) Serial.println(\"LoRa failed\");", loop="LoRa.beginPacket();\nLoRa.print(\"hello\");\nLoRa.endPacket();", board="esp32")),
    ("BME280", S(inc="Wire.h,Adafruit_BME280.h", glob="Adafruit_BME280 @obj;", setup="@obj.begin(0x76);", loop="Serial.println(@obj.readTemperature());")),
    ("BH1750 light sensor", S(inc="Wire.h,BH1750.h", glob="BH1750 @obj;", setup="@obj.begin();", loop="float @v = @obj.readLightLevel();\nSerial.println(@v);")),
    ("ADS1115", S(inc="Wire.h,Adafruit_ADS1X15.h", glob="Adafruit_ADS1115 @obj;", setup="@obj.begin();", loop="int16_t @v = @obj.readADC_SingleEnded(0);\nSerial.println(@v);")),
    ("PCA9685 servo driver", S(inc="Wire.h,Adafruit_PWMServoDriver.h", glob="Adafruit_PWMServoDriver @obj = Adafruit_PWMServoDriver();", setup="@obj.begin();\n@obj.setPWMFreq(60);", loop="@obj.setPWM(0, 0, @N);")),
    ("flow sensor", S(glob="volatile int pulseCount = 0;", func="void pulseCounter() {\n  pulseCount++;\n}", setup="pinMode(@P1, INPUT_PULLUP);\nattachInterrupt(digitalPinToInterrupt(@P1), pulseCounter, FALLING);", loop="Serial.println(pulseCount / 7.5);")),
    ("flame sensor", S(setup="pinMode(@P1, INPUT);", loop="if (digitalRead(@P1) == LOW) {\n  Serial.println(\"Flame detected\");\n}")),
    ("sound sensor", S(setup="pinMode(@P1, INPUT);", loop="if (digitalRead(@P1) == HIGH) Serial.println(\"clap\");")),
    ("I2S microphone", S(inc="driver/i2s.h", setup="i2s_pin_config_t pins = {\n  .bck_io_num = @P1,\n  .ws_io_num = @P2,\n  .data_out_num = I2S_PIN_NO_CHANGE,\n  .data_in_num = @P3\n};\ni2s_set_pin(I2S_NUM_0, &pins);", loop="size_t bytesRead;\ni2s_read(I2S_NUM_0, buffer, sizeof(buffer), &bytesRead, portMAX_DELAY);", glob="int16_t buffer[64];", board="esp32")),
]
OTHER_PIN_WORDS = {
    "NEO-6M GPS": ["rx", "tx"], "HC-05 Bluetooth": ["rx", "tx"], "SIM800L GSM": ["rx", "tx"],
    "L298N motor driver": ["in1", "in2", "ena", "enb"], "stepper motor": ["in1", "in2", "in3", "in4"],
    "nRF24L01 radio": ["ce", "csn"], "LoRa SX1278": ["ss", "rst", "dio0"], "I2S microphone": ["sck", "ws", "sd"],
}
I2C_OTHERS = {"BME280", "BH1750 light sensor", "ADS1115", "PCA9685 servo driver"}
SPI_OTHERS = {"nRF24L01 radio", "LoRa SX1278"}
