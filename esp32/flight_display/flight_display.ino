// Desk display for the flight tracker: ESP32 + 0.96" SSD1306 OLED (128x64, I2C).
// It reads /api/tiny from your tracker (Unraid, Pi, Docker) and draws it.
// NOT YET TESTED ON REAL HARDWARE.
#include <WiFi.h>
#include <HTTPClient.h>
#include <WiFiManager.h>      // tzapu/WiFiManager
#include <ArduinoJson.h>      // bblanchon/ArduinoJson 7
#include <U8g2lib.h>          // olikraus/U8g2
#include <Preferences.h>
#include <Wire.h>
#include <time.h>

#if CONFIG_IDF_TARGET_ESP32S3
  const int SDA_PIN = 8, SCL_PIN = 9, BUTTON = 0;
#elif CONFIG_IDF_TARGET_ESP32C3
  const int SDA_PIN = 5, SCL_PIN = 6, BUTTON = 9;
#else
  const int SDA_PIN = 21, SCL_PIN = 22, BUTTON = 0;   // classic ESP32 dev board
#endif

U8G2_SSD1306_128X64_NONAME_F_HW_I2C screen(U8G2_R0, U8X8_PIN_NONE);
Preferences prefs;
const char *SETUP_AP = "FlightDisplay-Setup";
String tracker, apPassword;
JsonDocument data;
bool haveData = false;
unsigned long lastGood = 0, nextPoll = 0;

void centre(int y, const String &text) {
  screen.drawStr(max(0, (128 - (int)screen.getStrWidth(text.c_str())) / 2), y, text.c_str());
}

void message(const String &a, const String &b = "", const String &c = "", const String &d = "") {
  screen.clearBuffer();
  screen.setFont(u8g2_font_6x10_tf);
  centre(12, a); centre(28, b); centre(44, c); centre(60, d);
  screen.sendBuffer();
}

String flightName(const char *fl) {          // same as the web page: AC426 -> Flight 426
  String s = fl ? fl : "";
  if (s.startsWith("AC") && isDigit(s[2])) s = "Flight " + s.substring(2);
  return s;
}

String duration(long minutes) {
  if (minutes >= 2880) return String(minutes / 1440) + "d " + String(minutes / 60 % 24) + "h";
  if (minutes >= 60) return String(minutes / 60) + "h " + String(minutes % 60) + "m";
  return String(minutes) + "m";
}

// "2030-01-05T17:40:00+00:00" (UTC) to minutes from now; -1 until the clock is set
long minutesUntil(const char *iso) {
  int y, mo, d, h, mi;
  time_t now = time(nullptr);
  if (now < 1600000000 || !iso || sscanf(iso, "%d-%d-%dT%d:%d", &y, &mo, &d, &h, &mi) != 5) return -1;
  struct tm t = {};
  t.tm_year = y - 1900; t.tm_mon = mo - 1; t.tm_mday = d; t.tm_hour = h; t.tm_min = mi;
  long diff = (long)(mktime(&t) - now);       // the clock runs in UTC, so mktime is UTC too
  return diff > 0 ? diff / 60 : 0;
}

void drawFlight() {
  const char *from = data["o"] | "---", *to = data["d"] | "---";
  screen.setFont(u8g2_font_10x20_tf);         // top 16 rows are yellow on two-colour screens
  screen.drawStr(0, 14, from);
  screen.drawStr(128 - screen.getStrWidth(to), 14, to);
  screen.setFont(u8g2_font_6x10_tf);
  centre(11, flightName(data["fl"]));

  if (!data["p"].isNull()) {                  // progress line with a little plane on it
    int x = 4 + (int)(constrain(data["p"].as<float>(), 0.0f, 1.0f) * 116);
    screen.drawHLine(4, 26, 120);
    screen.drawDisc(4, 26, 2); screen.drawCircle(123, 26, 2);
    screen.drawTriangle(x - 4, 21, x + 6, 26, x - 4, 31);
  }
  String phase = data["ph"] | "";
  String middle = phase == "in the air" && !data["min"].isNull() ? duration(data["min"].as<long>()) + " to go" : phase;
  screen.setFont(u8g2_font_7x13B_tf);
  centre(46, middle);

  screen.setFont(u8g2_font_6x10_tf);
  String bottom = "";
  if (!data["alt"].isNull() && data["alt"].as<long>() > 0) bottom += String(data["alt"].as<long>()) + "ft ";
  if (!data["gs"].isNull() && data["gs"].as<float>() > 0) bottom += String((int)(data["gs"].as<float>() * 1.852)) + "km/h";
  String source = data["src"] | "";
  if (source != "live") bottom = source == "none" ? "no signal" : "estimated";
  centre(62, bottom);
}

void drawIdle() {
  String mode = data["m"] | "";
  screen.setFont(u8g2_font_10x20_tf);
  centre(14, mode == "home" ? String("At home") : mode == "away" ? String("Away") : "In " + String(data["at"] | ""));
  screen.setFont(u8g2_font_6x10_tf);
  if (data["next"].isNull()) { centre(42, "No flights coming up"); return; }
  centre(30, "Next: " + flightName(data["next"]["fl"]));
  screen.setFont(u8g2_font_7x13B_tf);
  centre(46, "to " + String(data["next"]["d"] | ""));
  screen.setFont(u8g2_font_6x10_tf);
  long wait = minutesUntil(data["next"]["dep"]);
  if (wait >= 0) centre(62, "leaves in " + duration(wait));
}

void draw() {
  if (!haveData) return message("Looking for tracker", tracker, "", "Hold BOOT to set up");
  screen.clearBuffer();
  String mode = data["m"] | "";
  if (mode == "flight" || mode == "manual") drawFlight(); else drawIdle();
  if (millis() - lastGood > 120000) screen.drawBox(125, 0, 3, 3);   // corner dot: data is old
  screen.sendBuffer();
}

bool fetch() {
  HTTPClient http;
  http.setConnectTimeout(4000);
  http.setTimeout(6000);
  if (!http.begin("http://" + tracker + "/api/tiny")) return false;
  bool ok = false;
  if (http.GET() == 200) {
    JsonDocument doc;
    if (!deserializeJson(doc, http.getString()) && !doc["m"].isNull()) { data = doc; ok = true; }
  }
  http.end();
  return ok;
}

// Phone setup: join the display's Wi-Fi, pick the home network, type the tracker's address.
void setupPortal(bool force) {
  WiFiManager wm;
  WiFiManagerParameter address("tracker", "Tracker address, e.g. 192.168.1.20:8099", tracker.c_str(), 64);
  wm.addParameter(&address);
  auto showHelp = [](WiFiManager *) {
    message("On your phone join", SETUP_AP, "Password " + apPassword, "then pick your WiFi");
  };
  wm.setAPCallback(showHelp);
  wm.setSaveParamsCallback([&]() {
    tracker = address.getValue();
    tracker.trim();
    tracker.replace("http://", "");
    while (tracker.endsWith("/")) tracker.remove(tracker.length() - 1);
    prefs.putString("tracker", tracker);
  });
  wm.setBreakAfterConfig(true);
  wm.setConfigPortalTimeout(300);             // after a power cut, restart and try the saved Wi-Fi again
  bool ok = force || tracker == "" ? wm.startConfigPortal(SETUP_AP, apPassword.c_str())
                                   : wm.autoConnect(SETUP_AP, apPassword.c_str());
  if (!ok && WiFi.status() != WL_CONNECTED) ESP.restart();
}

void setup() {
  pinMode(BUTTON, INPUT_PULLUP);
  Wire.begin(SDA_PIN, SCL_PIN);
  screen.begin();
  prefs.begin("flight");
  tracker = prefs.getString("tracker", "");
  apPassword = prefs.getString("appass", "");
  if (apPassword == "") {
    apPassword = String(10000000 + esp_random() % 90000000);
    prefs.putString("appass", apPassword);
  }
  message("Flight display", "Connecting...");
  setupPortal(false);
  configTime(0, 0, "pool.ntp.org");           // UTC
}

void loop() {
  static unsigned long pressed = 0;
  if (digitalRead(BUTTON) == LOW) {
    if (!pressed) pressed = millis();
    if (millis() - pressed > 3000) { setupPortal(true); pressed = 0; nextPoll = 0; }
  } else pressed = 0;

  if ((long)(millis() - nextPoll) >= 0) {
    if (fetch()) { haveData = true; lastGood = millis(); }
    nextPoll = millis() + 15000;
    draw();
  }
  delay(50);
}
