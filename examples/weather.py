"""Put a short weather forecast on the sign.

    python examples/weather.py "Ottawa, ON"
    python examples/weather.py --lat 51.51 --lon -0.13 --name London
    python examples/weather.py Toronto --slot 3 --keep-others
    python examples/weather.py Toronto --dry-run

Gets the forecast from Open-Meteo (https://open-meteo.com: free, no account or key)
and sends one line to slot 1 through the LedSign service, which must be running
(see install-startup.ps1). Every other slot is emptied, so the sign shows only the
weather; --keep-others leaves them alone. For example:

    Now -3° light snow · Today -1°/-8° · snow 70%

After 6 pm it gives tomorrow's high and low instead. It only sends when the text
or another slot needs emptying, so running it every 15 minutes (install-weather.ps1)
doesn't keep restarting the sign for nothing.
"""

import argparse
import datetime
import json
import sys
import urllib.parse
import urllib.request

SERVICE = "http://127.0.0.1:8765"

# WMO weather codes, as Open-Meteo reports them, in a few words each
WEATHER = {
    0: "clear", 1: "mostly clear", 2: "partly cloudy", 3: "cloudy",
    45: "fog", 48: "freezing fog",
    51: "light drizzle", 53: "drizzle", 55: "heavy drizzle",
    56: "freezing drizzle", 57: "freezing drizzle",
    61: "light rain", 63: "rain", 65: "heavy rain",
    66: "freezing rain", 67: "freezing rain",
    71: "light snow", 73: "snow", 75: "heavy snow", 77: "snow grains",
    80: "showers", 81: "showers", 82: "heavy showers",
    85: "snow showers", 86: "heavy snow showers",
    95: "thunderstorm", 96: "thunderstorm, hail", 99: "thunderstorm, hail",
}
SNOW = {71, 73, 75, 77, 85, 86}


def get_json(url: str, body: dict | None = None) -> dict:
    data = None if body is None else json.dumps(body).encode()
    req = urllib.request.Request(url, data=data, headers={
        "User-Agent": "LedSign weather example", "Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=20) as r:
        return json.load(r)


# Province and state codes, so "Kingston, ON" can pick Ontario out of the geocoder's
# full names (it reports "Ontario", not "ON").
REGIONS = {
    "AB": "Alberta", "BC": "British Columbia", "MB": "Manitoba", "NB": "New Brunswick",
    "NL": "Newfoundland and Labrador", "NS": "Nova Scotia", "NT": "Northwest Territories",
    "NU": "Nunavut", "ON": "Ontario", "PE": "Prince Edward Island", "QC": "Quebec",
    "SK": "Saskatchewan", "YT": "Yukon",
    "AL": "Alabama", "AK": "Alaska", "AZ": "Arizona", "AR": "Arkansas", "CA": "California",
    "CO": "Colorado", "CT": "Connecticut", "DE": "Delaware", "FL": "Florida", "GA": "Georgia",
    "HI": "Hawaii", "ID": "Idaho", "IL": "Illinois", "IN": "Indiana", "IA": "Iowa",
    "KS": "Kansas", "KY": "Kentucky", "LA": "Louisiana", "ME": "Maine", "MD": "Maryland",
    "MA": "Massachusetts", "MI": "Michigan", "MN": "Minnesota", "MS": "Mississippi",
    "MO": "Missouri", "MT": "Montana", "NE": "Nebraska", "NV": "Nevada", "NH": "New Hampshire",
    "NJ": "New Jersey", "NM": "New Mexico", "NY": "New York", "NC": "North Carolina",
    "ND": "North Dakota", "OH": "Ohio", "OK": "Oklahoma", "OR": "Oregon", "PA": "Pennsylvania",
    "RI": "Rhode Island", "SC": "South Carolina", "SD": "South Dakota", "TN": "Tennessee",
    "TX": "Texas", "UT": "Utah", "VT": "Vermont", "VA": "Virginia", "WA": "Washington",
    "WV": "West Virginia", "WI": "Wisconsin", "WY": "Wyoming",
}


def find_place(name: str) -> tuple[float, float, str]:
    """Latitude, longitude and a short name for a place such as "Toronto" or "Paris, FR".

    After the comma can come a province or state (code or name) or a country (code
    or name). It must match a whole name: "ON" is Ontario, never VermONt.
    """
    city, _, hint = (s.strip() for s in name.partition(","))
    q = urllib.parse.urlencode({"name": city, "count": 20, "language": "en"})
    results = get_json(f"https://geocoding-api.open-meteo.com/v1/search?{q}").get("results") or []
    if hint:
        wanted = {hint.lower(), REGIONS.get(hint.upper(), "").lower()} - {""}
        results = [r for r in results
                   if wanted & {str(r.get(k, "")).lower() for k in ("admin1", "country_code", "country")}]
    if not results:
        raise ValueError(f"couldn't find a place called {name!r}")
    r = results[0]
    return r["latitude"], r["longitude"], r["name"]


def forecast(lat: float, lon: float, fahrenheit: bool = False) -> dict:
    q = urllib.parse.urlencode({
        "latitude": lat, "longitude": lon, "timezone": "auto", "forecast_days": 2,
        "current": "temperature_2m,weather_code",
        "daily": "temperature_2m_max,temperature_2m_min,precipitation_probability_max,weather_code",
        "temperature_unit": "fahrenheit" if fahrenheit else "celsius",
    })
    return get_json(f"https://api.open-meteo.com/v1/forecast?{q}")


def message(f: dict, name: str = "", now: datetime.datetime | None = None) -> str:
    cur, daily = f["current"], f["daily"]
    now = now or datetime.datetime.fromisoformat(cur["time"])   # the place's local time
    day, label = (1, "Tmrw") if now.hour >= 18 else (0, "Today")
    hi, lo = round(daily["temperature_2m_max"][day]), round(daily["temperature_2m_min"][day])
    parts = [f"{name + ' ' if name else ''}Now {round(cur['temperature_2m'])}° "
             f"{WEATHER.get(cur['weather_code'], '')}".rstrip(),
             f"{label} {hi}°/{lo}°"]
    pop = daily["precipitation_probability_max"][day]
    if pop is not None and pop >= 20:
        parts.append(f"{'snow' if daily['weather_code'][day] in SNOW else 'rain'} {pop}%")
    return " · ".join(parts)


def main() -> int:
    ap = argparse.ArgumentParser(description="Put a short weather forecast on the LED sign.")
    ap.add_argument("place", nargs="?", help='where, e.g. "Toronto" or "London, GB"')
    ap.add_argument("--lat", type=float)
    ap.add_argument("--lon", type=float)
    ap.add_argument("--name", default=None, help="show this name at the start (default: none)")
    ap.add_argument("--slot", type=int, default=1, help="sign slot, 1-8 (default 1)")
    ap.add_argument("--keep-others", action="store_true",
                    help="leave the other slots alone (default: empty them)")
    ap.add_argument("--speed", type=int, default=3, help="1 fastest to 8 slowest (default 3)")
    ap.add_argument("--fahrenheit", action="store_true")
    ap.add_argument("--service", default=SERVICE)
    ap.add_argument("--dry-run", action="store_true", help="print the message, don't send it")
    ap.add_argument("--log", help="also append what happened to this file")
    a = ap.parse_args()

    def say(msg: str) -> None:
        print(msg)
        if a.log:
            with open(a.log, "a", encoding="utf-8") as f:
                f.write(f"{datetime.datetime.now():%Y-%m-%d %H:%M} {msg}\n")

    try:
        return run(a, ap, say)
    except Exception as e:  # network down, service not running...
        say(f"error: {e}")
        return 1


def run(a, ap, say) -> int:
    if a.lat is not None and a.lon is not None:
        lat, lon = a.lat, a.lon
    elif a.place:
        lat, lon, _ = find_place(a.place)
    else:
        ap.error("give a place, or --lat and --lon")

    text = message(forecast(lat, lon, a.fahrenheit), a.name or "")
    if a.dry_run:
        print(text)
        return 0

    slots = get_json(f"{a.service}/api/status")["slots"]
    current = slots[a.slot - 1]
    others = [] if a.keep_others else [i + 1 for i, s in enumerate(slots) if s and i != a.slot - 1]
    if current and current.get("text") == text and current.get("speed") == a.speed:
        say(f"unchanged: {text}")
    else:
        get_json(f"{a.service}/api/send", {"slot": a.slot, "text": text, "speed": a.speed, "action": 0})
        say(f"sent to slot {a.slot}: {text}")
    for n in others:
        get_json(f"{a.service}/api/clear", {"slot": n})
        say(f"emptied slot {n}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
