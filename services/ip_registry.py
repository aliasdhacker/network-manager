import re


def normalize_mac(mac_string):
    """Normalize any MAC address format to uppercase colon-separated.

    Handles:
        - AA:BB:CC:DD:EE:FF (already standard)
        - aa-bb-cc-dd-ee-ff (Windows format)
        - aabb.ccdd.eeff (Cisco format)
        - AABBCCDDEEFF (bare hex)

    Returns:
        Normalized MAC string like 'AA:BB:CC:DD:EE:FF', or None if invalid.
    """
    if not mac_string:
        return None

    # Strip whitespace
    mac = mac_string.strip()

    # Remove common separators and get bare hex
    bare = re.sub(r'[:\-.]', '', mac)

    if len(bare) != 12:
        return None

    if not re.match(r'^[0-9a-fA-F]{12}$', bare):
        return None

    # Format as AA:BB:CC:DD:EE:FF
    upper = bare.upper()
    return ':'.join(upper[i:i+2] for i in range(0, 12, 2))


def validate_mac(mac_string):
    """Check if a string is a valid MAC address."""
    return normalize_mac(mac_string) is not None
