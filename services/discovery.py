"""
Network discovery protocols beyond ping/ARP.

Provides mDNS (Zeroconf), SSDP/UPnP, and TCP port probing to fingerprint
devices on the local network.
"""
import json
import socket
import struct
import time
import concurrent.futures
from dataclasses import dataclass, field
from typing import Optional


# ---------------------------------------------------------------------------
# TCP port probing
# ---------------------------------------------------------------------------

# Well-known ports and what they indicate
SERVICE_PORTS = {
    22:    'ssh',
    80:    'http',
    443:   'https',
    445:   'smb',
    554:   'rtsp',
    631:   'ipp',
    3389:  'rdp',
    5353:  'mdns',
    8080:  'http-alt',
    8443:  'https-alt',
    9100:  'printer-raw',
    62078: 'iphone-sync',
}

# Classify a device based on which ports are open
_DEVICE_CLASS_RULES = [
    # (required_ports, excluded_ports, device_class)
    ({'554'},          set(),         'camera'),
    ({'3389', '445'},  set(),         'windows'),
    ({'3389'},         set(),         'windows'),
    ({'445'},          {'22'},        'windows'),
    ({'22'},           {'445', '3389'}, 'linux'),
    ({'631'},          set(),         'printer'),
    ({'9100'},         set(),         'printer'),
    ({'62078'},        set(),         'mobile'),
]


def tcp_probe_host(ip: str, ports: list[int] = None,
                   timeout: float = 0.5) -> dict[int, str]:
    """Probe a single host for open TCP ports.

    Returns dict of {port: service_name} for ports that are open.
    """
    if ports is None:
        ports = list(SERVICE_PORTS.keys())

    open_ports = {}
    for port in ports:
        try:
            sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            sock.settimeout(timeout)
            result = sock.connect_ex((ip, port))
            if result == 0:
                open_ports[port] = SERVICE_PORTS.get(port, f'port-{port}')
            sock.close()
        except (OSError, socket.error):
            pass
    return open_ports


def tcp_probe_sweep(hosts: list[str], max_workers: int = 30,
                    timeout: float = 0.5,
                    progress_callback=None) -> dict[str, dict[int, str]]:
    """Probe multiple hosts for open ports concurrently.

    Returns {ip: {port: service_name}}.
    """
    results = {}
    total = len(hosts)

    with concurrent.futures.ThreadPoolExecutor(max_workers=max_workers) as executor:
        future_map = {
            executor.submit(tcp_probe_host, ip, None, timeout): ip
            for ip in hosts
        }
        completed = 0
        for future in concurrent.futures.as_completed(future_map):
            ip = future_map[future]
            try:
                open_ports = future.result()
                if open_ports:
                    results[ip] = open_ports
            except Exception:
                pass
            completed += 1
            if progress_callback and completed % 3 == 0:
                progress_callback(completed, total)

    if progress_callback:
        progress_callback(total, total)
    return results


def classify_device(open_ports: dict[int, str]) -> Optional[str]:
    """Infer a device class from its open ports.

    Returns a string like 'windows', 'linux', 'camera', 'printer', 'mobile',
    or None if no confident match.
    """
    port_set = set(open_ports.keys())
    for required, excluded, device_class in _DEVICE_CLASS_RULES:
        if required.issubset(port_set) and not (excluded & port_set):
            return device_class
    return None


# ---------------------------------------------------------------------------
# SSDP / UPnP discovery
# ---------------------------------------------------------------------------

SSDP_ADDR = '239.255.255.250'
SSDP_PORT = 1900

SSDP_MSEARCH = (
    'M-SEARCH * HTTP/1.1\r\n'
    'HOST: 239.255.255.250:1900\r\n'
    'MAN: "ssdp:discover"\r\n'
    'MX: 2\r\n'
    'ST: ssdp:all\r\n'
    '\r\n'
)


@dataclass
class SSDPDevice:
    ip: str
    server: str = ''
    location: str = ''
    usn: str = ''
    st: str = ''


def ssdp_discover(timeout: float = 3.0) -> list[SSDPDevice]:
    """Send an SSDP M-SEARCH and collect responses.

    Returns a list of SSDPDevice with basic info parsed from headers.
    """
    devices = {}

    try:
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM, socket.IPPROTO_UDP)
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        sock.settimeout(timeout)

        # Send M-SEARCH
        sock.sendto(SSDP_MSEARCH.encode(), (SSDP_ADDR, SSDP_PORT))

        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            try:
                data, addr = sock.recvfrom(4096)
                ip = addr[0]
                text = data.decode('utf-8', errors='replace')

                headers = {}
                for line in text.split('\r\n'):
                    if ':' in line:
                        key, _, value = line.partition(':')
                        headers[key.strip().upper()] = value.strip()

                # Deduplicate by IP (keep the first response per IP)
                if ip not in devices:
                    devices[ip] = SSDPDevice(
                        ip=ip,
                        server=headers.get('SERVER', ''),
                        location=headers.get('LOCATION', ''),
                        usn=headers.get('USN', ''),
                        st=headers.get('ST', ''),
                    )
            except socket.timeout:
                break
            except Exception:
                continue
        sock.close()
    except Exception:
        pass

    return list(devices.values())


# ---------------------------------------------------------------------------
# mDNS / DNS-SD discovery
# ---------------------------------------------------------------------------

# Service types that are interesting for network inventory
MDNS_SERVICE_TYPES = [
    '_http._tcp.local.',
    '_https._tcp.local.',
    '_ssh._tcp.local.',
    '_smb._tcp.local.',
    '_printer._tcp.local.',
    '_ipp._tcp.local.',
    '_ipps._tcp.local.',
    '_rtsp._tcp.local.',
    '_raop._tcp.local.',        # AirPlay
    '_airplay._tcp.local.',
    '_googlecast._tcp.local.',
    '_hap._tcp.local.',         # HomeKit
    '_companion-link._tcp.local.',  # Apple device
    '_rdp._tcp.local.',
    '_workstation._tcp.local.',
    '_device-info._tcp.local.',
]


@dataclass
class MDNSService:
    name: str
    service_type: str
    ip: str
    port: int = 0
    properties: dict = field(default_factory=dict)


def mdns_discover(timeout: float = 4.0) -> list[MDNSService]:
    """Browse for mDNS services on the local network.

    Requires the 'zeroconf' package. Returns empty list if not available.
    """
    try:
        from zeroconf import Zeroconf, ServiceBrowser
    except ImportError:
        return []

    services = []
    seen = set()

    class Listener:
        def add_service(self, zc, service_type, name):
            try:
                info = zc.get_service_info(service_type, name, timeout=2000)
                if info and info.parsed_addresses():
                    ip = info.parsed_addresses()[0]
                    key = (ip, service_type, name)
                    if key not in seen:
                        seen.add(key)
                        props = {}
                        if info.properties:
                            for k, v in info.properties.items():
                                try:
                                    props[k.decode()] = v.decode() if v else ''
                                except (UnicodeDecodeError, AttributeError):
                                    pass
                        services.append(MDNSService(
                            name=name,
                            service_type=service_type,
                            ip=ip,
                            port=info.port or 0,
                            properties=props,
                        ))
            except Exception:
                pass

        def remove_service(self, zc, service_type, name):
            pass

        def update_service(self, zc, service_type, name):
            pass

    zc = None
    try:
        zc = Zeroconf()
        listener = Listener()
        browsers = []
        for stype in MDNS_SERVICE_TYPES:
            browsers.append(ServiceBrowser(zc, stype, listener))

        # Let the browsers collect responses
        time.sleep(timeout)
    except Exception:
        pass
    finally:
        if zc:
            try:
                zc.close()
            except Exception:
                pass

    return services


def mdns_services_by_ip(services: list[MDNSService]) -> dict[str, list[str]]:
    """Group mDNS results by IP. Returns {ip: [service_type, ...]}."""
    by_ip = {}
    for svc in services:
        by_ip.setdefault(svc.ip, []).append(svc.service_type)
    return by_ip


def mdns_names_by_ip(services: list[MDNSService]) -> dict[str, str]:
    """Extract friendly device names from mDNS. Returns {ip: name}."""
    names = {}
    for svc in services:
        if svc.ip not in names and svc.name:
            # Clean up service name: "Living Room._googlecast._tcp.local." -> "Living Room"
            clean = svc.name
            for suffix in MDNS_SERVICE_TYPES:
                clean = clean.replace(suffix, '').rstrip('.')
            if clean:
                names[svc.ip] = clean
    return names
