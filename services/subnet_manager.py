import ipaddress


def calculate_allocation(cidr, assignments):
    """Calculate allocation stats for a subnet.

    Args:
        cidr: Subnet CIDR string (e.g., '192.0.2.0/24')
        assignments: List of ip_assignment rows (sqlite3.Row or dict-like)

    Returns:
        dict with total, assigned, reserved, free counts and percentages.
    """
    network = ipaddress.IPv4Network(cidr, strict=False)
    total = sum(1 for _ in network.hosts())

    assigned = 0
    reserved = 0
    dhcp_reservation = 0
    allocated = 0

    for a in assignments:
        atype = a['assignment_type']
        if atype == 'static':
            assigned += 1
        elif atype == 'reserved':
            reserved += 1
        elif atype == 'dhcp_reservation':
            dhcp_reservation += 1
        elif atype == 'allocated':
            allocated += 1
        else:
            assigned += 1  # dynamic or other

    used = assigned + reserved + dhcp_reservation + allocated
    free = max(0, total - used)

    return {
        'total': total,
        'assigned': assigned,
        'reserved': reserved,
        'dhcp_reservation': dhcp_reservation,
        'allocated': allocated,
        'free': free,
        'used': used,
        'pct_assigned': round(assigned / total * 100, 1) if total > 0 else 0,
        'pct_reserved': round(reserved / total * 100, 1) if total > 0 else 0,
        'pct_dhcp': round(dhcp_reservation / total * 100, 1) if total > 0 else 0,
        'pct_allocated': round(allocated / total * 100, 1) if total > 0 else 0,
        'pct_free': round(free / total * 100, 1) if total > 0 else 0,
        'pct_used': round(used / total * 100, 1) if total > 0 else 0,
    }


def get_free_ips(cidr, assignments, count=10):
    """Find the first N free IPs in a subnet.

    Args:
        cidr: Subnet CIDR string
        assignments: List of active ip_assignment rows
        count: Max number of free IPs to return

    Returns:
        List of IP address strings that are not assigned.
    """
    network = ipaddress.IPv4Network(cidr, strict=False)
    assigned_ips = {a['ip_address'] for a in assignments}

    free = []
    for ip in network.hosts():
        if str(ip) not in assigned_ips:
            free.append(str(ip))
            if len(free) >= count:
                break
    return free


def get_all_host_ips(cidr):
    """Generator that yields all usable host IPs in a subnet."""
    network = ipaddress.IPv4Network(cidr, strict=False)
    for ip in network.hosts():
        yield str(ip)


def validate_ip_in_subnet(ip_address, cidr):
    """Check if an IP address belongs to a subnet."""
    try:
        ip = ipaddress.IPv4Address(ip_address)
        network = ipaddress.IPv4Network(cidr, strict=False)
        return ip in network
    except ValueError:
        return False


def get_subnet_for_ip(ip_address, subnets):
    """Find which subnet an IP belongs to from a list of subnets."""
    try:
        ip = ipaddress.IPv4Address(ip_address)
    except ValueError:
        return None

    for subnet in subnets:
        network = ipaddress.IPv4Network(subnet['cidr'], strict=False)
        if ip in network:
            return subnet
    return None
