import os
import secrets
import sys
from pathlib import Path

# When frozen by PyInstaller, __file__ points inside the temp _MEIPASS dir.
# We want paths relative to where the .exe actually lives on disk.
if getattr(sys, 'frozen', False):
    BASE_DIR = Path(sys.executable).parent
else:
    BASE_DIR = Path(__file__).parent


class Config:
    SECRET_KEY = os.environ.get('SECRET_KEY') or secrets.token_hex(32)
    DATABASE_PATH = os.environ.get(
        'DATABASE_PATH', str(BASE_DIR / 'data' / 'netmanager.db')
    )

    # Scanner settings
    SCAN_MAX_WORKERS = int(os.environ.get('SCAN_MAX_WORKERS', '50'))
    SCAN_PING_TIMEOUT_MS = int(os.environ.get('SCAN_PING_TIMEOUT_MS', '1000'))
    SCAN_PING_COUNT = int(os.environ.get('SCAN_PING_COUNT', '1'))

    # Server settings
    HOST = os.environ.get('HOST', '127.0.0.1')
    PORT = int(os.environ.get('PORT', '5000'))
    # Host names accepted besides localhost and IP addresses (comma separated)
    ALLOWED_HOSTS = os.environ.get('ALLOWED_HOSTS', '')
    # Werkzeug debugger runs arbitrary code, so it is opt-in (python app.py only)
    DEBUG_SERVER = os.environ.get('NETMANAGER_DEBUG') == '1'

    # UI settings
    DEVICES_PER_PAGE = 50

    # Supported file formats
    IMPORT_FORMATS = ['isc_dhcp', 'dnsmasq', 'bind_zone', 'csv']
    EXPORT_FORMATS = ['isc_dhcp', 'dnsmasq', 'bind_forward', 'bind_reverse', 'csv']
