<p align="center">
  <b>🇬🇧 English</b> | <a href="README.tr.md">🇹🇷 Türkçe</a>
</p>

# Tuya Local Server

A Flask-based local automation server for managing Tuya Smart IR devices (S16 v3.5, `control_type=1`, and compatible models) **completely offline without cloud or internet connectivity**—supporting IR signal learning, scheduling, and live monitoring over your local network.

---

## Key Features

- **Fully Local Control (Offline-First):** Operates entirely on your local network with no external CDN or Tuya Cloud dependencies.
- **Universal IR Learning & Transmission:** Learns and transmits Base64 IR codes for ACs, TVs, and other remotes over a persistent socket (`select.select`).
- **Live Online/Offline Monitoring:** Checks device reachability on port `6668`, disables command buttons for offline devices, and logs errors automatically.
- **Automatic IP & MAC Matching:** Automatically updates device IPs when they change using local UDP broadcasts, port `6668` scans, and the ARP table (`/proc/net/arp`).
- **Scheduling & Holiday/Exception Calendar:** Weekly automation schedules with support for skipping triggers on public or custom holidays.
- **Mobile-Friendly UI & Web Terminal:** Bottom navigation bar for mobile use and a built-in web terminal for server administration (including `systemctl` power controls).

---

## Installation (Linux / Lubuntu)

### 1. Clone the Repository
```bash
git clone https://github.com/ofarukuyduran/tuya-local-server.git
cd tuya-local-server
```

### 2. One-Command Automatic Setup (with `systemd` service)
```bash
chmod +x install.sh start.sh
./install.sh
```

`install.sh` performs the following steps:
1. Checks that `python3` and `python3-venv` are installed.
2. Creates the `venv/` virtual environment and installs dependencies from `requirements.txt` (uses local packages from `wheels/` first if available).
3. Configures `/etc/sudoers.d/tuya-power` permissions for the web UI power buttons.
4. Installs and starts the `tuya-local-gui.service` systemd service.

### Manual Startup (Without Installing a Service)
```bash
python3 -m venv venv
./venv/bin/pip install -r requirements.txt
./start.sh
```

---

## Accessing the Web Interface

Open a browser from any device on the same local network and go to:
```text
http://<server-ip>:5000
```

On first launch, `data/devices.json`, `data/schedules.json`, `data/holidays.json`, and `data/logs.json` are created automatically. See `data/sample_template.json` for an example data structure.

---

## Management Commands

- **Service Status:** `sudo systemctl status tuya-local-gui`
- **Restart Service:** `sudo systemctl restart tuya-local-gui`
- **Stop Service:** `sudo systemctl stop tuya-local-gui`
- **Live Logs:** `journalctl -u tuya-local-gui -f`
