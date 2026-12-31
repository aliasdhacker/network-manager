import csv
import io
import ipaddress

from db import models
from services.ip_registry import normalize_mac
from services.subnet_manager import get_subnet_for_ip


def parse_csv(content):
    """Parse CSV content for network device import.

    Expected columns: ip_address, mac_address, hostname, dns_name,
                      subnet_cidr, assignment_type, device_type, location, notes, tags

    Returns:
        dict with 'hosts' list
    """
    # Excel writes semicolons where the comma is the decimal separator
    header = content.split('\n', 1)[0]
    delimiter = ';' if ';' in header and ',' not in header else ','
    reader = csv.DictReader(io.StringIO(content), delimiter=delimiter)
    hosts = []

    for row in reader:
        # A short row has None in the missing columns; an empty cell has ''
        row = {key: value for key, value in row.items() if value}
        host = {
            'ip': row.get('ip_address', '').strip(),
            'mac': normalize_mac(row.get('mac_address', '')) or row.get('mac_address', '').strip(),
            'name': row.get('hostname', '').strip(),
            'hostname': row.get('hostname', '').strip(),
            'dns_name': row.get('dns_name', '').strip(),
            'subnet_cidr': row.get('subnet_cidr', '').strip(),
            'assignment_type': row.get('assignment_type', 'static').strip(),
            'device_type': row.get('device_type', 'unknown').strip(),
            'location': row.get('location', '').strip(),
            'notes': row.get('notes', '').strip(),
            'tags': [t.strip() for t in row.get('tags', '').split(',') if t.strip()],
        }
        if host['ip']:
            hosts.append(host)

    return {'subnets': [], 'hosts': hosts}


def generate_csv(assignments, subnets=None):
    """Generate CSV export content.

    Args:
        assignments: List of ip_assignment rows
        subnets: Optional list of subnet rows for CIDR lookup

    Returns:
        CSV string content
    """
    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow([
        'ip_address', 'mac_address', 'hostname', 'dns_name',
        'subnet_cidr', 'assignment_type', 'device_type', 'location', 'notes',
        'tags',
    ])

    # Build subnet lookup
    subnet_map = {}
    if subnets:
        for s in subnets:
            subnet_map[s['id']] = s['cidr']

    for a in assignments:
        row = dict(a)
        subnet_cidr = subnet_map.get(row.get('subnet_id'), '')
        if not subnet_cidr:
            subnet_cidr = row.get('subnet_cidr', '')

        device_id = row.get('device_id')
        tags = models.get_tags_for_device(device_id) if device_id else []

        writer.writerow([
            row.get('ip_address', ''),
            row.get('device_mac') or row.get('mac_address', ''),
            row.get('device_hostname') or row.get('hostname', ''),
            row.get('dns_hostname', ''),
            subnet_cidr,
            row.get('assignment_type', 'static'),
            row.get('device_device_type') or row.get('device_type', ''),
            row.get('device_location', ''),
            row.get('device_notes') or row.get('description', ''),
            ','.join(t['name'] for t in tags),
        ])

    return output.getvalue()


def validate_import(parsed):
    """Validate parsed import data against existing database records.

    Returns:
        dict with 'total', 'new', 'conflicts', 'warnings' lists.
    """
    hosts = parsed.get('hosts', [])
    validation = {
        'total': len(hosts),
        'new': 0,
        'conflicts': [],
        'warnings': [],
    }

    for host in hosts:
        ip = host.get('ip', '')

        if not ip:
            validation['warnings'].append(f'Host "{host.get("name", "?")}" has no IP address.')
            continue

        # Check for existing assignment
        existing = models.get_active_ip_by_address(ip)
        if existing:
            validation['conflicts'].append({
                'ip': ip,
                'new_host': host.get('name', ''),
                'existing_device_id': existing['device_id'],
            })
        else:
            validation['new'] += 1

    return validation


def execute_import(parsed, conflict_mode='skip'):
    """Execute the import, creating devices and assignments.

    Args:
        parsed: Parsed import data (dict with 'subnets' and 'hosts')
        conflict_mode: 'skip' to skip conflicts, 'overwrite' to replace

    Returns:
        dict with 'imported', 'skipped', 'errors' counts.
    """
    result = {'imported': 0, 'skipped': 0, 'errors': 0}

    # Import subnets first
    for subnet_info in parsed.get('subnets', []):
        cidr = subnet_info.get('cidr', '')
        if not cidr:
            continue
        existing = None
        for s in models.get_all_subnets():
            if s['cidr'] == cidr:
                existing = s
                break
        if not existing:
            name = subnet_info.get('name', cidr)
            gateway = subnet_info.get('gateway', '')
            try:
                models.create_subnet(cidr, name, gateway_ip=gateway or None)
            except Exception:
                pass

    # Import hosts
    all_subnets = models.get_all_subnets()

    for host in parsed.get('hosts', []):
        ip = host.get('ip', '')
        mac = normalize_mac(host.get('mac', ''))
        hostname = host.get('hostname') or host.get('name', '')
        dns_name = host.get('dns_name', '')
        device_type = host.get('device_type', 'unknown')
        location = host.get('location', '')
        notes = host.get('notes', '')
        assignment_type = host.get('assignment_type', 'static')

        if not ip:
            result['skipped'] += 1
            continue

        # Check for conflict
        existing = models.get_active_ip_by_address(ip)
        if existing:
            if conflict_mode == 'skip':
                result['skipped'] += 1
                continue
            elif conflict_mode == 'overwrite':
                models.release_ip_assignment(existing['id'])

        # Find or create device
        device_id = None
        if mac:
            existing_device = models.find_device_by_mac(mac)
            if existing_device:
                device_id = existing_device['id']

        if device_id is None:
            try:
                device_id = models.create_device(
                    hostname=hostname, mac_address=mac,
                    device_type=device_type, location=location, notes=notes,
                )
            except Exception:
                result['errors'] += 1
                continue
        host['device_id'] = device_id  # for tagging devices without a MAC

        # Find subnet for this IP
        subnet = None
        subnet_cidr = host.get('subnet_cidr', '')
        if subnet_cidr:
            for s in all_subnets:
                if s['cidr'] == subnet_cidr:
                    subnet = s
                    break
        if not subnet:
            subnet = get_subnet_for_ip(ip, all_subnets)

        if not subnet:
            # Auto-create a /24 subnet
            try:
                ip_obj = ipaddress.IPv4Address(ip)
                network = ipaddress.IPv4Network(f'{ip}/24', strict=False)
                cidr = str(network)
                subnet_id = models.create_subnet(cidr, f'Auto: {cidr}')
                all_subnets = models.get_all_subnets()  # Refresh
                subnet = models.get_subnet(subnet_id)
            except Exception:
                result['errors'] += 1
                continue

        # Create IP assignment
        try:
            models.create_ip_assignment(
                ip, subnet['id'], device_id, assignment_type,
                dns_hostname=dns_name or None,
            )
            result['imported'] += 1
        except Exception:
            result['errors'] += 1

    # Handle tags
    for host in parsed.get('hosts', []):
        tags = host.get('tags', [])
        if not tags:
            continue
        mac = normalize_mac(host.get('mac', ''))
        device = models.find_device_by_mac(mac) if mac else None
        device_id = device['id'] if device else host.get('device_id')
        if device_id:
            for tag_name in tags:
                tag = models.get_tag_by_name(tag_name)
                if not tag:
                    tag_id = models.create_tag(tag_name)
                else:
                    tag_id = tag['id']
                models.add_tag_to_device(device_id, tag_id)

    return result
