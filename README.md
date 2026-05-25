# Nest Thermostat Geofence Automation

Automatically turn on your Nest thermostat when you arrive home, using iOS Shortcuts and the Google Smart Device Management (SDM) API. No server, no Raspberry Pi, no extra hardware — just your phone and a Python setup script.

## Why this exists

The Nest Learning Thermostat (3rd gen) has a built-in occupancy sensor, but depending on where it's mounted, it can miss motion at the door and take too long to kick in. The Nest app's "Home/Away Assist" relies on this sensor and phone location, but it's slow and inconsistent.

This project bypasses all of that. An iOS Shortcuts "Arrive" automation fires the moment your phone crosses a geofence around your building. It calls the SDM API directly to set the thermostat mode — no cloud functions, no intermediary servers, no delays.

### Why not just use Google Home routines?

The 3rd-gen Nest Learning Thermostat doesn't appear in Google Home automation routines for many users, especially those who migrated from a legacy Nest account. The SDM REST API is the only reliable programmatic control path for these devices.

### Device compatibility

- **Nest Learning Thermostat, 3rd generation** — fully supported by the SDM API.
- **1st and 2nd gen Nest thermostats** lost remote API access on October 25, 2025. This project will not work with those models.

## Architecture

```
iPhone geofence trigger
        |
        v
iOS Shortcuts "Arrive" automation
        |
        v
POST to Google OAuth (refresh token -> access token)
        |
        v
POST to SDM API (executeCommand -> SetMode)
        |
        v
Thermostat turns on
```

The "Arrive" automation handles the "entering, not already inside" logic — it only fires on the boundary transition. The only state needed at runtime is an OAuth refresh token, which Shortcuts exchanges for a short-lived access token on each run.

## Setup

### Prerequisites

- Nest Learning Thermostat (3rd gen) linked to a Google account
- iPhone with the Shortcuts app
- Python 3 (for the one-time setup script)
- A Google Cloud project with the Smart Device Management API enabled

### Step 1: Google Cloud and Device Access setup

1. Go to [Device Access Console](https://console.nest.google.com/device-access), accept terms, pay the one-time $5 fee, and create a project. Save your **Project ID**.

2. In [Google Cloud Console](https://console.cloud.google.com):
   - Enable the **Smart Device Management API**
   - Go to **APIs & Services > Credentials**
   - Create an **OAuth 2.0 Client ID** (type: Web application)
   - Add `https://www.google.com` as an authorized redirect URI
   - Save your **Client ID** and **Client Secret**

3. In **APIs & Services > OAuth consent screen**, add your Google account email as a **test user** (required while the app is in testing mode).

### Step 2: Configure credentials

```bash
cp .env.example .env
```

Fill in your `.env`:

```
NEST_PROJECT_ID=your-project-id
NEST_CLIENT_ID=your-client-id.apps.googleusercontent.com
NEST_CLIENT_SECRET=your-client-secret
```

### Step 3: Authorize and get your device ID

```bash
python3 nest_setup.py auth
# Open the printed URL in your browser, approve access
# Copy the code= value from the redirect URL

python3 nest_setup.py token "THE_CODE"
# Saves refresh token to nest_tokens.json

python3 nest_setup.py devices
# Copy the DEVICE_ID into your .env file
```

### Step 4: Test from the CLI

```bash
python3 nest_setup.py smoke-test
```

This will refresh the token, read the thermostat state, set it to HEAT, and verify the change. If it says "passed", the API is working.

Other useful commands:

```bash
python3 nest_setup.py status           # read current state
python3 nest_setup.py set-mode COOL    # set mode
python3 nest_setup.py set-cool 21.1    # set cool target (Celsius)
python3 nest_setup.py set-heat 22.0    # set heat target (Celsius)
python3 nest_setup.py set-mode OFF     # turn off
```

### Step 5: Create the iOS Shortcuts automation

On your iPhone:

1. Open **Shortcuts** > **Automation** > **+** > **Arrive**
2. Set your home address, enable **Run Immediately**

**Action 1 — Get access token:**
- Add "Get Contents of URL"
- URL: `https://oauth2.googleapis.com/token`
- Method: POST, Request Body: Form
- Add fields: `client_id`, `client_secret`, `refresh_token` (from nest_tokens.json), `grant_type` = `refresh_token`

**Action 2 — Extract token:**
- Add "Get Dictionary Value", key: `access_token`
- Rename the output variable to `access_token`

**Action 3 — Set thermostat mode:**
- Add "Get Contents of URL"
- URL: `https://smartdevicemanagement.googleapis.com/v1/enterprises/YOUR_PROJECT_ID/devices/YOUR_DEVICE_ID:executeCommand`
- Method: POST
- Header: `Authorization` = `Bearer ` + access_token variable
- Request Body: JSON
  - `command`: `sdm.devices.commands.ThermostatMode.SetMode`
  - `params` (Dictionary): `mode` = `COOL` (or `HEAT`)


** Action 3b - Turn off ECO mode
- Duplicate shortcut from step 3
- URL: `https://smartdevicemanagement.googleapis.com/v1/enterprises/YOUR_PROJECT_ID/devices/YOUR_DEVICE_ID:executeCommand`
- Method: POST
- Header: `Authorization` = `Bearer ` + access_token variable
- Request Body: JSON
  - `command`: `sdm.devices.commands.ThermostatEco.SetMode`
  - `params` (Dictionary): `mode` = `OFF`

**Action 4 (optional) — Notification:**
- Add "Show Notification" with a confirmation message

## Gotchas

- **Setpoints are always Celsius** regardless of the thermostat's display units.
- **Mode before setpoint** — you must set the mode (HEAT/COOL) before setting a temperature target.
- **iOS geofence radius** is OS-controlled and often larger than expected (hundreds of meters). Fine for an apartment building — it just fires a bit early.
- **401 after long idle** — the refresh token may expire after extended periods. Re-run `python3 nest_setup.py auth` to get a new one.
- **Shortcuts has no secret store** — your client secret and refresh token sit as plain text in the automation. Acceptable on a personal device.
- **Cloud dependency** — the SDM API requires internet. No connection at home = no control.

## Files

| File | Purpose |
|---|---|
| `nest_setup.py` | Setup helper and CLI control tool (stdlib-only Python) |
| `.env.example` | Template for credentials |
| `.gitignore` | Excludes `.env` and `nest_tokens.json` |
