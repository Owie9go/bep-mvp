"""
API USAGE EXAMPLES

The Bep REST API allows external systems to control the awake/sleep state
of Bep via HTTP requests. All responses are JSON.

Base URL: http://127.0.0.1:5000 (configurable in triggers.json)

===== ENDPOINTS =====

Base URL can be:
- `http://localhost:5000` (from the same machine)
- `http://<machine-ip>:5000` (from other machines on the network)
  Example: `http://192.168.1.100:5000`

1. GET /health
   Check if API is alive
   
   $ curl http://localhost:5000/health
   {"status": "ok", "service": "bep-api"}


2. GET /api/awake
   Get current awake/sleep state
   
   $ curl http://localhost:5000/api/awake
   {"awake": false, "state": "sleeping"}


3. POST /api/awake
   Set awake state to specific value
   
   Activate (set to awake=true):
   $ curl -X POST http://localhost:5000/api/awake \
     -H "Content-Type: application/json" \
     -d '{"state": true}'
   
   Response:
   {"awake": true, "state": "awake", "changed": true, "previous": false}
   
   Using string notation:
   $ curl -X POST http://localhost:5000/api/awake \
     -H "Content-Type: application/json" \
     -d '{"state": "awake"}'
   
   Deactivate (set to awake=false):
   $ curl -X POST http://localhost:5000/api/awake \
     -H "Content-Type: application/json" \
     -d '{"state": false}'


4. POST /api/awake/toggle
   Toggle awake state (true ↔ false)
   
   $ curl -X POST http://localhost:5000/api/awake/toggle
   
   Response:
   {"awake": true, "state": "awake", "toggled": true, "previous": false}


===== PYTHON EXAMPLES =====

import requests

BASE_URL = "http://localhost:5000"

# Get current state
response = requests.get(f"{BASE_URL}/api/awake")
state = response.json()["awake"]
print(f"Bep is {'awake' if state else 'sleeping'}")

# Wake up Bep
response = requests.post(f"{BASE_URL}/api/awake", json={"state": True})
print(f"Bep awakened: {response.json()['changed']}")

# Put Bep to sleep
response = requests.post(f"{BASE_URL}/api/awake", json={"state": False})

# Toggle state
response = requests.post(f"{BASE_URL}/api/awake/toggle")
print(f"New state after toggle: {response.json()['state']}")


===== JAVASCRIPT/FETCH EXAMPLES =====

const BASE_URL = "http://localhost:5000";

// Get state
fetch(`${BASE_URL}/api/awake`)
  .then(r => r.json())
  .then(data => console.log(`Bep is ${data.state}`));

// Set awake
fetch(`${BASE_URL}/api/awake`, {
  method: "POST",
  headers: { "Content-Type": "application/json" },
  body: JSON.stringify({ state: true })
})
  .then(r => r.json())
  .then(data => console.log(`Changed: ${data.changed}`));

// Toggle
fetch(`${BASE_URL}/api/awake/toggle`, { method: "POST" })
  .then(r => r.json())
  .then(data => console.log(`New state: ${data.state}`));


===== CONFIGURATION =====

Configure API port in triggers.json:

{
  "settings": {
    "api_port": 5000
  },
  ...
}

Default: 5000
Must be set before starting Bep

API is accessible on all network interfaces (0.0.0.0), meaning:
- From same machine: http://localhost:5000
- From other machines: http://<bep-machine-ip>:5000

To find Bep machine's IP address:
- macOS/Linux: `ifconfig | grep "inet "`
- Windows: `ipconfig`
- Look for 192.168.x.x or 10.x.x.x


===== SECURITY NOTE =====

The API currently listens on all network interfaces (0.0.0.0), making it accessible
from any machine on your local network. This is suitable for a local home network
but consider these points:

- Only accessible on your local network (not over the internet)
- No authentication required (add if needed for security)
- Best practice: Keep Bep on a trusted network only
- If security is a concern, consider implementing:
  - API key/token authentication
  - IP whitelist
  - Firewall rules


===== USE CASES =====

1. External Controller
   - Home automation system waking/sleeping Bep on schedule
   - Smart home app to control Bep from phone

2. Health/Care Systems
   - Caregiver system to put Bep in sleep mode at night
   - Monitoring dashboard showing Bep's current state

3. Development/Testing
   - Unit tests controlling Bep state
   - Debugging by manually toggling awake state

4. Multi-Device Scenarios
   - Other services checking if Bep is available
   - Coordinating multiple assistants
"""
