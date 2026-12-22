import json
import re
import socket
import subprocess
import concurrent.futures
import ipaddress
from dataclasses import dataclass, field
from typing import Optional, Callable

try:
    from mac_vendor_lookup import MacLookup
    _mac_lookup = MacLookup()
    MAC_LOOKUP_AVAILABLE = True
except ImportError:
    MAC_LOOKUP_AVAILABLE = False

from services.ip_registry import normalize_mac


@dataclass
class ScanHost:
    ip: str
    mac: Optional[str] = None
    hostname: Optional[str] = None
    response_ms: Optional[float] = None
    manufacturer: Optional[str] = None
    is_alive: bool = False
    open_ports: dict = field(default_factory=dict)       # {port: service_name}
    discovered_services: list = field(default_factory=list)  # mDNS/SSDP service types
    device_class: Optional[str] = None                   # inferred: windows, linux, camera, etc.


class NetworkScanner:
    """Network scanner: ping, ARP, mDNS, SSDP, and TCP port probing."""

    def __init__(self, max_workers=50, ping_timeout_ms=1000, ping_count=1):
        self.max_workers = max_workers
        self.ping_timeout_ms = ping_timeout_ms
        self.ping_count = ping_count

    def ping_host(self, ip: str) -> tuple:
        """Ping a single host. Returns (ip, is_alive, response_ms)."""
        try:
            result = subprocess.run(
                ['ping', '-n', str(self.ping_count),
                 '-w', str(self.ping_timeout_ms), ip],
                capture_output=True, text=True, timeout=self.ping_timeout_ms / 1000 + 4,
            )
            # Check for reply (works for both Windows and MSYS)
            if result.returncode == 0 and ('Reply from' in result.stdout or
                                            'bytes from' in result.stdout):
                match = re.search(r'time[<=](\d+)\s*ms', result.stdout)
                ms = float(match.group(1)) if match else 0.0
                return (ip, True, ms)
            return (ip, False, None)
        except (subprocess.TimeoutExpired, Exception):
            return (ip, False, None)

    def ping_sweep(self, cidr: str,
                   progress_callback: Optional[Callable] = None) -> list:
        """Ping all hosts in a subnet concurrently."""
        network = ipaddress.IPv4Network(cidr, strict=False)
        hosts = [str(ip) for ip in network.hosts()]
        results = []

        with concurrent.futures.ThreadPoolExecutor(
            max_workers=self.max_workers
        ) as executor:
            futures = {executor.submit(self.ping_host, ip): ip for ip in hosts}
            completed = 0
            for future in concurrent.futures.as_completed(futures):
                result = future.result()
                results.append(result)
                completed += 1
                if progress_callback and completed % 5 == 0:
                    progress_callback(completed, len(hosts))

            # Final progress update
            if progress_callback:
                progress_callback(len(hosts), len(hosts))

        return results

    def harvest_arp_table(self) -> dict:
        """Parse the OS ARP table. Returns {ip: mac} dict."""
        try:
            result = subprocess.run(
                ['arp', '-a'], capture_output=True, text=True, timeout=10,
            )
        except (subprocess.TimeoutExpired, FileNotFoundError):
            return {}

        arp_map = {}
        # Windows format: "  192.0.2.5       aa-bb-cc-dd-ee-ff     dynamic"
        win_pattern = re.compile(
            r'^\s*([\d.]+)\s+([0-9a-fA-F]{2}-[0-9a-fA-F]{2}-[0-9a-fA-F]{2}-'
            r'[0-9a-fA-F]{2}-[0-9a-fA-F]{2}-[0-9a-fA-F]{2})\s+\w+',
        )
        # Linux format: "host (192.0.2.5) at aa:bb:cc:dd:ee:ff [ether] on eth0"
        linux_pattern = re.compile(
            r'\(?([\d.]+)\)?\s+at\s+([0-9a-fA-F:]{17})',
        )

        for line in result.stdout.splitlines():
            match = win_pattern.match(line) or linux_pattern.search(line)
            if match:
                ip = match.group(1)
                mac = normalize_mac(match.group(2))
                if mac and not ip.endswith('.255') and mac != 'FF:FF:FF:FF:FF:FF':
                    arp_map[ip] = mac

        return arp_map

    def resolve_hostname(self, ip: str) -> Optional[str]:
        """Reverse DNS lookup."""
        try:
            hostname, _, _ = socket.gethostbyaddr(ip)
            return hostname
        except (socket.herror, socket.gaierror, OSError):
            return None

    def lookup_manufacturer(self, mac: str) -> Optional[str]:
        """Resolve MAC prefix to manufacturer name."""
        if not MAC_LOOKUP_AVAILABLE or not mac:
            return None
        try:
            return _mac_lookup.lookup(mac)
        except Exception:
            return None

    def scan_subnet(self, cidr: str,
                    progress_callback: Optional[Callable] = None,
                    deep: bool = False) -> list:
        """Full scan: ping sweep -> ARP harvest -> DNS/OUI -> discovery.

        Progress phases:
          Quick scan:  ping 0-70%, ARP 70-75%, DNS/OUI 75-100%
          Deep scan:   ping 0-45%, ARP 45-50%, mDNS+SSDP 50-60%,
                       port probe 60-85%, DNS/OUI 85-100%

        Returns list of ScanHost for all alive hosts (plus any
        hosts found only via mDNS/SSDP in deep mode).
        """
        network = ipaddress.IPv4Network(cidr, strict=False)
        subnet_ips = set(str(ip) for ip in network.hosts())

        # --- Phase 1: Ping sweep ---
        ping_end = 45 if deep else 70

        def ping_progress(completed, total):
            if progress_callback:
                scaled = int(completed / total * ping_end) if total > 0 else 0
                progress_callback(scaled, 100)

        ping_results = self.ping_sweep(cidr, ping_progress)

        # --- Phase 2: ARP harvest ---
        arp_pct = 50 if deep else 75
        if progress_callback:
            progress_callback(arp_pct - 3, 100)
        arp_map = self.harvest_arp_table()

        if progress_callback:
            progress_callback(arp_pct, 100)

        # Build alive set
        alive_map = {}  # ip -> response_ms
        for ip, is_alive, ms in ping_results:
            if is_alive:
                alive_map[ip] = ms

        # --- Phase 3 (deep only): mDNS + SSDP discovery ---
        mdns_svc_by_ip = {}   # {ip: [service_type, ...]}
        mdns_names = {}        # {ip: friendly_name}
        ssdp_by_ip = {}        # {ip: SSDPDevice}
        port_scan_results = {} # {ip: {port: service_name}}

        if deep:
            if progress_callback:
                progress_callback(51, 100)

            from services.discovery import (
                mdns_discover, mdns_services_by_ip, mdns_names_by_ip,
                ssdp_discover, tcp_probe_sweep, classify_device,
            )

            # Run mDNS and SSDP concurrently using threads
            mdns_services = []
            ssdp_devices = []

            with concurrent.futures.ThreadPoolExecutor(max_workers=2) as executor:
                mdns_future = executor.submit(mdns_discover, 4.0)
                ssdp_future = executor.submit(ssdp_discover, 3.0)
                mdns_services = mdns_future.result()
                ssdp_devices = ssdp_future.result()

            mdns_svc_by_ip = mdns_services_by_ip(mdns_services)
            mdns_names = mdns_names_by_ip(mdns_services)

            for dev in ssdp_devices:
                ssdp_by_ip[dev.ip] = dev

            # Add mDNS/SSDP-discovered IPs that are in this subnet but didn't respond to ping
            for ip in list(mdns_svc_by_ip.keys()) + list(ssdp_by_ip.keys()):
                if ip in subnet_ips and ip not in alive_map:
                    alive_map[ip] = None  # no ping response, but discovered

            if progress_callback:
                progress_callback(60, 100)

            # --- Phase 4 (deep only): TCP port probe ---
            alive_ips = list(alive_map.keys())

            def port_progress(completed, total):
                if progress_callback:
                    scaled = 60 + int(completed / total * 25) if total > 0 else 60
                    progress_callback(scaled, 100)

            port_scan_results = tcp_probe_sweep(
                alive_ips, max_workers=min(30, self.max_workers),
                timeout=0.5, progress_callback=port_progress,
            )

            if progress_callback:
                progress_callback(85, 100)

        # --- Final phase: DNS resolve + OUI lookup ---
        dns_start = 85 if deep else 75
        alive_items = list(alive_map.items())
        alive_count = len(alive_items)

        results = []
        for i, (ip, response_ms) in enumerate(alive_items):
            mac = arp_map.get(ip)
            hostname = self.resolve_hostname(ip)
            manufacturer = self.lookup_manufacturer(mac) if mac else None

            # Use mDNS name as fallback hostname
            if not hostname and ip in mdns_names:
                hostname = mdns_names[ip]

            open_ports = port_scan_results.get(ip, {})

            # Collect discovered services
            services = list(mdns_svc_by_ip.get(ip, []))
            if ip in ssdp_by_ip:
                ssdp = ssdp_by_ip[ip]
                ssdp_label = f'ssdp:{ssdp.server}' if ssdp.server else 'ssdp'
                services.append(ssdp_label)

            # Infer device class from ports
            device_class = None
            if deep and open_ports:
                from services.discovery import classify_device
                device_class = classify_device(open_ports)

            results.append(ScanHost(
                ip=ip,
                mac=mac,
                hostname=hostname,
                response_ms=response_ms,
                manufacturer=manufacturer,
                is_alive=response_ms is not None,
                open_ports=open_ports,
                discovered_services=services,
                device_class=device_class,
            ))

            if progress_callback and alive_count > 0 and (i + 1) % 3 == 0:
                scaled = dns_start + int((i + 1) / alive_count * (100 - dns_start))
                progress_callback(scaled, 100)

        if progress_callback:
            progress_callback(100, 100)

        # Sort by IP
        results.sort(key=lambda h: ipaddress.IPv4Address(h.ip))
        return results
