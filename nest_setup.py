#!/usr/bin/env python3
"""
Nest SDM setup & control helper.

Setup (one-time):
  python3 nest_setup.py auth            # prints the consent URL
  python3 nest_setup.py token CODE      # exchange the code for a refresh token
  python3 nest_setup.py devices         # list devices, grab DEVICE_ID

Control:
  python3 nest_setup.py set-mode HEAT   # HEAT | COOL | HEATCOOL | OFF
  python3 nest_setup.py set-heat 21.0   # target temp in Celsius (mode must be HEAT first)
  python3 nest_setup.py status          # read current thermostat traits
  python3 nest_setup.py smoke-test      # end-to-end: refresh -> status -> HEAT -> verify

Credentials are read from a .env file (see .env.example) or the environment.
No third-party packages required (stdlib only).
"""

import json
import os
import sys
import urllib.error
import urllib.parse
import urllib.request


# ---------------------------------------------------------------------------
# Config loading
# ---------------------------------------------------------------------------

def load_dotenv(path=".env"):
    """Minimal .env loader — KEY=VALUE, no quotes handling needed."""
    if not os.path.isfile(path):
        return
    with open(path) as f:
        for line in f:
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, _, value = line.partition("=")
            os.environ.setdefault(key.strip(), value.strip())


load_dotenv()

PROJECT_ID = os.environ.get("NEST_PROJECT_ID", "")
CLIENT_ID = os.environ.get("NEST_CLIENT_ID", "")
CLIENT_SECRET = os.environ.get("NEST_CLIENT_SECRET", "")
DEVICE_ID = os.environ.get("NEST_DEVICE_ID", "")
REDIRECT_URI = os.environ.get("NEST_REDIRECT_URI", "https://www.google.com")

SCOPE = "https://www.googleapis.com/auth/sdm.service"
TOKEN_FILE = "nest_tokens.json"

SDM_BASE = "https://smartdevicemanagement.googleapis.com/v1"


def _require(*names):
    missing = [n for n in names if not globals()[n]]
    if missing:
        print(f"Error: missing config — set these in .env or environment:")
        for n in missing:
            print(f"  NEST_{n}  (currently empty)")
        sys.exit(1)


# ---------------------------------------------------------------------------
# HTTP helpers
# ---------------------------------------------------------------------------

def post_form(url, fields):
    data = urllib.parse.urlencode(fields).encode()
    req = urllib.request.Request(url, data=data)
    return _do_request(req)


def api_get(url, access_token):
    req = urllib.request.Request(url, headers={"Authorization": f"Bearer {access_token}"})
    return _do_request(req)


def api_post(url, access_token, body):
    payload = json.dumps(body).encode()
    req = urllib.request.Request(
        url, data=payload,
        headers={
            "Authorization": f"Bearer {access_token}",
            "Content-Type": "application/json",
        },
    )
    return _do_request(req)


def _do_request(req):
    try:
        with urllib.request.urlopen(req) as r:
            return json.loads(r.read().decode())
    except urllib.error.HTTPError as e:
        body = e.read().decode()
        if e.code == 401:
            print("Error 401 — access token expired or invalid.")
            print("Re-run `python3 nest_setup.py auth` to get a new refresh token,")
            print("or the token exchange may have failed. Full response:")
            print(body)
            sys.exit(1)
        try:
            err = json.loads(body)
            msg = err.get("error", {}).get("message", body)
            print(f"HTTP {e.code}: {msg}")
        except json.JSONDecodeError:
            print(f"HTTP {e.code}: {body}")
        sys.exit(1)


# ---------------------------------------------------------------------------
# Token management
# ---------------------------------------------------------------------------

def _access_token_from_refresh():
    _require("CLIENT_ID", "CLIENT_SECRET")
    if not os.path.isfile(TOKEN_FILE):
        print(f"No {TOKEN_FILE} found. Run `auth` then `token CODE` first.")
        sys.exit(1)
    with open(TOKEN_FILE) as f:
        saved = json.load(f)
    tok = post_form(
        "https://oauth2.googleapis.com/token",
        {
            "client_id": CLIENT_ID,
            "client_secret": CLIENT_SECRET,
            "refresh_token": saved["refresh_token"],
            "grant_type": "refresh_token",
        },
    )
    return tok["access_token"]


def _device_path():
    _require("PROJECT_ID", "DEVICE_ID")
    return f"{SDM_BASE}/enterprises/{PROJECT_ID}/devices/{DEVICE_ID}"


# ---------------------------------------------------------------------------
# Commands
# ---------------------------------------------------------------------------

def cmd_auth():
    _require("PROJECT_ID", "CLIENT_ID")
    params = {
        "client_id": CLIENT_ID,
        "redirect_uri": REDIRECT_URI,
        "response_type": "code",
        "scope": SCOPE,
        "access_type": "offline",
        "prompt": "consent",
    }
    url = (
        f"https://nestservices.google.com/partnerconnections/{PROJECT_ID}/auth?"
        + urllib.parse.urlencode(params)
    )
    print("\n1) Open this URL in your browser and approve access:\n")
    print(url)
    print("\n2) Copy the `code=` value from the redirect URL.")
    print("3) Run:  python3 nest_setup.py token THE_CODE\n")


def cmd_token(code):
    _require("CLIENT_ID", "CLIENT_SECRET")
    tok = post_form(
        "https://oauth2.googleapis.com/token",
        {
            "client_id": CLIENT_ID,
            "client_secret": CLIENT_SECRET,
            "code": urllib.parse.unquote(code),
            "grant_type": "authorization_code",
            "redirect_uri": REDIRECT_URI,
        },
    )
    if "refresh_token" not in tok:
        print("No refresh_token in response:")
        print(json.dumps(tok, indent=2))
        print("\nTip: re-run `auth` — prompt=consent is required for a refresh token.")
        return
    with open(TOKEN_FILE, "w") as f:
        json.dump(tok, f, indent=2)
    print(f"\nSaved tokens to {TOKEN_FILE}")
    print("\n>>> REFRESH TOKEN (paste this into Shortcuts) <<<")
    print(tok["refresh_token"])
    print("\nNext:  python3 nest_setup.py devices\n")


def cmd_devices():
    _require("PROJECT_ID")
    access = _access_token_from_refresh()
    url = f"{SDM_BASE}/enterprises/{PROJECT_ID}/devices"
    data = api_get(url, access)
    devices = data.get("devices", [])
    if not devices:
        print("No devices found. Make sure you approved the thermostat during consent.")
        return
    print(f"\nFound {len(devices)} device(s):\n")
    for d in devices:
        name = d.get("name", "")
        dev_id = name.split("/")[-1]
        dtype = d.get("type", "")
        custom = (
            d.get("traits", {})
            .get("sdm.devices.traits.Info", {})
            .get("customName", "(no custom name)")
        )
        print(f"  type:      {dtype}")
        print(f"  name:      {custom}")
        print(f"  DEVICE_ID: {dev_id}")
        print(f"  full path: {name}\n")
    print("Set NEST_DEVICE_ID in .env to the thermostat's DEVICE_ID above.\n")


def cmd_status():
    access = _access_token_from_refresh()
    url = _device_path()
    data = api_get(url, access)
    traits = data.get("traits", {})

    mode_trait = traits.get("sdm.devices.traits.ThermostatMode", {})
    setpoint_trait = traits.get("sdm.devices.traits.ThermostatTemperatureSetpoint", {})
    ambient_trait = traits.get("sdm.devices.traits.Temperature", {})
    hvac_trait = traits.get("sdm.devices.traits.ThermostatHvac", {})

    print("\n--- Thermostat Status ---")
    print(f"  Mode:        {mode_trait.get('mode', '?')}")
    print(f"  HVAC:        {hvac_trait.get('status', '?')}")
    print(f"  Ambient:     {ambient_trait.get('ambientTemperatureCelsius', '?')} °C")
    print(f"  Heat target: {setpoint_trait.get('heatCelsius', '—')} °C")
    print(f"  Cool target: {setpoint_trait.get('coolCelsius', '—')} °C")
    print()


def cmd_set_mode(mode):
    mode = mode.upper()
    valid = ("HEAT", "COOL", "HEATCOOL", "OFF")
    if mode not in valid:
        print(f"Invalid mode '{mode}'. Must be one of: {', '.join(valid)}")
        sys.exit(1)
    access = _access_token_from_refresh()
    url = f"{_device_path()}:executeCommand"
    result = api_post(url, access, {
        "command": "sdm.devices.commands.ThermostatMode.SetMode",
        "params": {"mode": mode},
    })
    print(f"Mode set to {mode}.")
    if result:
        print(json.dumps(result, indent=2))


def cmd_set_heat(temp_c):
    try:
        temp = float(temp_c)
    except ValueError:
        print(f"Invalid temperature '{temp_c}'. Provide a number in Celsius.")
        sys.exit(1)
    access = _access_token_from_refresh()
    url = f"{_device_path()}:executeCommand"
    result = api_post(url, access, {
        "command": "sdm.devices.commands.ThermostatTemperatureSetpoint.SetHeat",
        "params": {"heatCelsius": temp},
    })
    print(f"Heat setpoint → {temp} °C")
    if result:
        print(json.dumps(result, indent=2))


def cmd_set_cool(temp_c):
    try:
        temp = float(temp_c)
    except ValueError:
        print(f"Invalid temperature '{temp_c}'. Provide a number in Celsius.")
        sys.exit(1)
    access = _access_token_from_refresh()
    url = f"{_device_path()}:executeCommand"
    result = api_post(url, access, {
        "command": "sdm.devices.commands.ThermostatTemperatureSetpoint.SetCool",
        "params": {"coolCelsius": temp},
    })
    print(f"Cool setpoint → {temp} °C")
    if result:
        print(json.dumps(result, indent=2))


def cmd_smoke_test():
    print("=== Smoke Test ===\n")

    print("[1/4] Refreshing access token...")
    access = _access_token_from_refresh()
    print("      OK — got access token.\n")

    print("[2/4] Reading thermostat status...")
    url = _device_path()
    data = api_get(url, access)
    traits = data.get("traits", {})
    mode_before = traits.get("sdm.devices.traits.ThermostatMode", {}).get("mode", "?")
    print(f"      Current mode: {mode_before}\n")

    print("[3/4] Setting mode to HEAT...")
    exec_url = f"{url}:executeCommand"
    api_post(exec_url, access, {
        "command": "sdm.devices.commands.ThermostatMode.SetMode",
        "params": {"mode": "HEAT"},
    })
    print("      Command accepted.\n")

    print("[4/4] Re-reading status to confirm...")
    data = api_get(url, access)
    traits = data.get("traits", {})
    mode_after = traits.get("sdm.devices.traits.ThermostatMode", {}).get("mode", "?")
    hvac = traits.get("sdm.devices.traits.ThermostatHvac", {}).get("status", "?")
    ambient = traits.get("sdm.devices.traits.Temperature", {}).get("ambientTemperatureCelsius", "?")
    print(f"      Mode:    {mode_after}")
    print(f"      HVAC:    {hvac}")
    print(f"      Ambient: {ambient} °C")

    if mode_after == "HEAT":
        print("\n✓ Smoke test passed — thermostat is in HEAT mode.")
    else:
        print(f"\n✗ Expected HEAT but got {mode_after}. Check the device.")
    print()


# ---------------------------------------------------------------------------
# CLI dispatch
# ---------------------------------------------------------------------------

COMMANDS = {
    "auth": (cmd_auth, 0),
    "token": (cmd_token, 1),
    "devices": (cmd_devices, 0),
    "status": (cmd_status, 0),
    "set-mode": (cmd_set_mode, 1),
    "set-heat": (cmd_set_heat, 1),
    "set-cool": (cmd_set_cool, 1),
    "smoke-test": (cmd_smoke_test, 0),
}

USAGE = """\
Usage: python3 nest_setup.py <command> [args]

Setup:
  auth                Print the OAuth consent URL
  token CODE          Exchange authorization code for refresh token
  devices             List devices, print DEVICE_ID

Control:
  set-mode MODE       Set thermostat mode (HEAT | COOL | HEATCOOL | OFF)
  set-heat TEMP       Set heat target in Celsius (must be in HEAT mode)
  set-cool TEMP       Set cool target in Celsius (must be in COOL mode)
  status              Read current thermostat state
  smoke-test          Full end-to-end test: refresh → status → HEAT → verify

Config: set NEST_PROJECT_ID, NEST_CLIENT_ID, NEST_CLIENT_SECRET,
        NEST_DEVICE_ID in .env or environment variables.
"""

if __name__ == "__main__":
    if len(sys.argv) < 2 or sys.argv[1] not in COMMANDS:
        print(USAGE)
        sys.exit(0)
    cmd_name = sys.argv[1]
    fn, nargs = COMMANDS[cmd_name]
    if nargs and len(sys.argv) < 3:
        print(f"Usage: python3 nest_setup.py {cmd_name} {'ARG' * nargs}")
        sys.exit(1)
    args = sys.argv[2:2 + nargs]
    fn(*args)
