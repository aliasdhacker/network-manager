# NetManager

A local network management tool for tracking subnets, IP assignments and
devices. Built with Python, Flask, SQLite and Bootstrap 5.

## Features

- Subnets with an IP address map, allocation summary and PDF report
- Device inventory with tags
- Network discovery: ping and ARP, plus optional mDNS, SSDP and TCP port probing
- Import from ISC DHCP, dnsmasq, BIND zone and CSV files
- Export to ISC DHCP, dnsmasq, BIND forward and reverse zones, and CSV

Scan only networks you own or have permission to scan.

The scanner was written for Windows: it calls `ping` with Windows options.

## Quick start

```bash
pip install -r requirements.txt
python run_server.py
```

This starts the [Waitress](https://docs.pylonsproject.org/projects/waitress/)
server and opens a browser at http://127.0.0.1:5000. For the Flask development
server, run `python app.py` instead.

The database is created empty on first run.

## Configuration

Settings are read from environment variables.

| Variable               | Default              | Description                          |
|------------------------|----------------------|--------------------------------------|
| `HOST`                 | `127.0.0.1`          | Bind address                         |
| `PORT`                 | `5000`               | Bind port                            |
| `DATABASE_PATH`        | `data/netmanager.db` | SQLite database location             |
| `SECRET_KEY`           | random per start     | Flask secret key                     |
| `ALLOWED_HOSTS`        | none                 | Extra host names, comma separated    |
| `NETMANAGER_DEBUG`     | off                  | `1` enables the debugger (`app.py`)  |
| `SCAN_MAX_WORKERS`     | `50`                 | Concurrent ping threads              |
| `SCAN_PING_TIMEOUT_MS` | `1000`               | Ping timeout in milliseconds         |
| `SCAN_PING_COUNT`      | `1`                  | Pings per host                       |

## Security

NetManager has no login. It accepts connections only from this computer by
default; set `HOST=0.0.0.0` only on a network where you trust every device.
Forms and JSON requests are protected against cross-site request forgery.

To prevent DNS rebinding, requests are accepted only when the `Host` header is
`localhost`, an IP address, or a name listed in `ALLOWED_HOSTS`.

The database holds a map of your network. Do not commit it.

## Tests

```bash
pytest
```

## Layout

```
app.py          Flask app factory
run_server.py   Waitress launcher
config.py       Settings
db/             Schema and queries
routes/         Flask blueprints
services/       Scanning, discovery, reports, import/export
templates/      Jinja2 templates
static/         CSS, JavaScript and vendored Bootstrap (MIT)
tests/          Tests
```
