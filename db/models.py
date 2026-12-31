from datetime import datetime

from db.database import get_db


# ---------------------------------------------------------------------------
# Subnets
# ---------------------------------------------------------------------------

def create_subnet(cidr, name, vlan_id=None, gateway_ip=None, description=''):
    db = get_db()
    cursor = db.execute(
        '''INSERT INTO subnets (cidr, name, vlan_id, gateway_ip, description)
           VALUES (?, ?, ?, ?, ?)''',
        (cidr, name, vlan_id, gateway_ip, description),
    )
    db.commit()
    return cursor.lastrowid


def get_subnet(subnet_id):
    db = get_db()
    return db.execute('SELECT * FROM subnets WHERE id = ?', (subnet_id,)).fetchone()


def get_all_subnets():
    db = get_db()
    return db.execute('SELECT * FROM subnets ORDER BY cidr').fetchall()


def update_subnet(subnet_id, cidr, name, vlan_id=None, gateway_ip=None, description=''):
    db = get_db()
    db.execute(
        '''UPDATE subnets
           SET cidr=?, name=?, vlan_id=?, gateway_ip=?, description=?,
               updated_at=datetime('now')
           WHERE id=?''',
        (cidr, name, vlan_id, gateway_ip, description, subnet_id),
    )
    db.commit()


def delete_subnet(subnet_id):
    db = get_db()
    db.execute('DELETE FROM subnets WHERE id = ?', (subnet_id,))
    db.commit()


# ---------------------------------------------------------------------------
# Devices
# ---------------------------------------------------------------------------

def create_device(hostname=None, mac_address=None, device_type='unknown',
                  manufacturer=None, os_info=None, location=None, notes=''):
    db = get_db()
    cursor = db.execute(
        '''INSERT INTO devices (hostname, mac_address, device_type, manufacturer,
                                os_info, location, notes)
           VALUES (?, ?, ?, ?, ?, ?, ?)''',
        (hostname, mac_address, device_type, manufacturer, os_info, location, notes),
    )
    db.commit()
    return cursor.lastrowid


def get_device(device_id):
    db = get_db()
    return db.execute('SELECT * FROM devices WHERE id = ?', (device_id,)).fetchone()


def get_all_devices(search=None, subnet_id=None, tag=None, device_type=None,
                    active_only=True, page=1, per_page=50):
    db = get_db()
    query = 'SELECT DISTINCT d.* FROM devices d'
    joins = []
    conditions = []
    params = []

    if subnet_id:
        joins.append('JOIN ip_assignments ia ON ia.device_id = d.id')
        conditions.append('ia.subnet_id = ? AND ia.is_active = 1')
        params.append(subnet_id)

    if tag:
        joins.append('JOIN device_tags dt ON dt.device_id = d.id')
        joins.append('JOIN tags t ON t.id = dt.tag_id')
        conditions.append('t.name = ?')
        params.append(tag)

    if active_only:
        conditions.append('d.is_active = 1')

    if device_type:
        conditions.append('d.device_type = ?')
        params.append(device_type)

    if search:
        conditions.append(
            '''(d.hostname LIKE ? OR d.mac_address LIKE ? OR d.notes LIKE ?
               OR d.id IN (SELECT device_id FROM ip_assignments WHERE ip_address LIKE ? AND is_active=1))'''
        )
        like = f'%{search}%'
        params.extend([like, like, like, like])

    query += ' ' + ' '.join(joins)
    if conditions:
        query += ' WHERE ' + ' AND '.join(conditions)
    query += ' ORDER BY d.hostname'

    # Count total
    count_query = query.replace('SELECT DISTINCT d.*', 'SELECT COUNT(DISTINCT d.id)', 1)
    total = db.execute(count_query, params).fetchone()[0]

    # Paginate
    query += ' LIMIT ? OFFSET ?'
    params.extend([per_page, (page - 1) * per_page])

    devices = db.execute(query, params).fetchall()
    return devices, total


def update_device(device_id, hostname=None, mac_address=None, device_type='unknown',
                  manufacturer=None, os_info=None, location=None, notes=''):
    db = get_db()
    db.execute(
        '''UPDATE devices
           SET hostname=?, mac_address=?, device_type=?, manufacturer=?,
               os_info=?, location=?, notes=?, updated_at=datetime('now')
           WHERE id=?''',
        (hostname, mac_address, device_type, manufacturer, os_info, location, notes, device_id),
    )
    db.commit()


def delete_device(device_id):
    db = get_db()
    db.execute('UPDATE devices SET is_active=0, updated_at=datetime("now") WHERE id=?',
               (device_id,))
    db.commit()


def find_device_by_mac(mac_address):
    db = get_db()
    return db.execute(
        'SELECT * FROM devices WHERE mac_address = ? AND is_active = 1',
        (mac_address,),
    ).fetchone()


# ---------------------------------------------------------------------------
# IP Assignments
# ---------------------------------------------------------------------------

def create_ip_assignment(ip_address, subnet_id, device_id=None,
                         assignment_type='static', dns_hostname=None, description=''):
    db = get_db()
    cursor = db.execute(
        '''INSERT INTO ip_assignments
           (ip_address, subnet_id, device_id, assignment_type, dns_hostname, description)
           VALUES (?, ?, ?, ?, ?, ?)''',
        (ip_address, subnet_id, device_id, assignment_type, dns_hostname, description),
    )
    db.commit()
    return cursor.lastrowid


def get_ip_assignment(assignment_id):
    db = get_db()
    return db.execute('SELECT * FROM ip_assignments WHERE id = ?',
                      (assignment_id,)).fetchone()


def get_assignments_for_subnet(subnet_id, active_only=True):
    db = get_db()
    query = '''SELECT ia.*, d.hostname as device_hostname, d.mac_address as device_mac,
                      d.device_type as device_device_type,
                      d.location as device_location, d.notes as device_notes
               FROM ip_assignments ia
               LEFT JOIN devices d ON d.id = ia.device_id'''
    if active_only:
        query += ' WHERE ia.subnet_id = ? AND ia.is_active = 1'
    else:
        query += ' WHERE ia.subnet_id = ?'
    query += ' ORDER BY ia.ip_address'
    return db.execute(query, (subnet_id,)).fetchall()


def get_assignments_for_device(device_id, active_only=True):
    db = get_db()
    query = '''SELECT ia.*, s.cidr as subnet_cidr, s.name as subnet_name
               FROM ip_assignments ia
               JOIN subnets s ON s.id = ia.subnet_id
               WHERE ia.device_id = ?'''
    if active_only:
        query += ' AND ia.is_active = 1'
    query += ' ORDER BY ia.ip_address'
    return db.execute(query, (device_id,)).fetchall()


def update_ip_assignment(assignment_id, ip_address=None, device_id=None,
                         assignment_type=None, dns_hostname=None, description=None):
    db = get_db()
    current = get_ip_assignment(assignment_id)
    if not current:
        return
    db.execute(
        '''UPDATE ip_assignments
           SET ip_address=?, device_id=?, assignment_type=?, dns_hostname=?,
               description=?, updated_at=datetime('now')
           WHERE id=?''',
        (
            ip_address or current['ip_address'],
            device_id if device_id is not None else current['device_id'],
            assignment_type or current['assignment_type'],
            dns_hostname if dns_hostname is not None else current['dns_hostname'],
            description if description is not None else current['description'],
            assignment_id,
        ),
    )
    db.commit()


def release_ip_assignment(assignment_id):
    db = get_db()
    db.execute(
        '''UPDATE ip_assignments SET is_active=0, updated_at=datetime('now')
           WHERE id=?''',
        (assignment_id,),
    )
    db.commit()


def get_active_ip_by_address(ip_address):
    db = get_db()
    return db.execute(
        'SELECT * FROM ip_assignments WHERE ip_address = ? AND is_active = 1',
        (ip_address,),
    ).fetchone()


# ---------------------------------------------------------------------------
# Tags
# ---------------------------------------------------------------------------

def create_tag(name, color='#6c757d'):
    db = get_db()
    cursor = db.execute('INSERT INTO tags (name, color) VALUES (?, ?)', (name, color))
    db.commit()
    return cursor.lastrowid


def get_all_tags():
    db = get_db()
    return db.execute('SELECT * FROM tags ORDER BY name').fetchall()


def get_tag_by_name(name):
    db = get_db()
    return db.execute('SELECT * FROM tags WHERE name = ?', (name,)).fetchone()


def get_tags_for_device(device_id):
    db = get_db()
    return db.execute(
        '''SELECT t.* FROM tags t
           JOIN device_tags dt ON dt.tag_id = t.id
           WHERE dt.device_id = ?
           ORDER BY t.name''',
        (device_id,),
    ).fetchall()


def add_tag_to_device(device_id, tag_id):
    db = get_db()
    db.execute(
        'INSERT OR IGNORE INTO device_tags (device_id, tag_id) VALUES (?, ?)',
        (device_id, tag_id),
    )
    db.commit()


def remove_tag_from_device(device_id, tag_id):
    db = get_db()
    db.execute(
        'DELETE FROM device_tags WHERE device_id = ? AND tag_id = ?',
        (device_id, tag_id),
    )
    db.commit()


# ---------------------------------------------------------------------------
# Scan Results
# ---------------------------------------------------------------------------

def create_scan(subnet_id, scan_type, total_to_scan=0):
    db = get_db()
    cursor = db.execute(
        '''INSERT INTO scan_results (subnet_id, scan_type, total_to_scan)
           VALUES (?, ?, ?)''',
        (subnet_id, scan_type, total_to_scan),
    )
    db.commit()
    return cursor.lastrowid


def get_scan(scan_id):
    db = get_db()
    return db.execute('SELECT * FROM scan_results WHERE id = ?', (scan_id,)).fetchone()


def get_recent_scans(limit=10):
    db = get_db()
    return db.execute(
        '''SELECT sr.*, s.name as subnet_name, s.cidr as subnet_cidr
           FROM scan_results sr
           LEFT JOIN subnets s ON s.id = sr.subnet_id
           ORDER BY sr.started_at DESC LIMIT ?''',
        (limit,),
    ).fetchall()


def update_scan_progress(scan_id, hosts_scanned, total_to_scan, db_conn=None):
    conn = db_conn or get_db()
    conn.execute(
        'UPDATE scan_results SET hosts_scanned=?, total_to_scan=? WHERE id=?',
        (hosts_scanned, total_to_scan, scan_id),
    )
    conn.commit()


def update_scan_status(scan_id, status, total_hosts=0, error=None, db_conn=None):
    conn = db_conn or get_db()
    conn.execute(
        '''UPDATE scan_results
           SET status=?, total_hosts=?, completed_at=datetime('now'), error_message=?
           WHERE id=?''',
        (status, total_hosts, error, scan_id),
    )
    conn.commit()


def add_scan_host(scan_id, ip_address, mac_address=None, response_ms=None,
                  hostname_resolved=None, manufacturer=None, matched_device_id=None,
                  db_conn=None):
    conn = db_conn or get_db()
    conn.execute(
        '''INSERT INTO scan_hosts
           (scan_id, ip_address, mac_address, response_ms, hostname_resolved,
            manufacturer, matched_device_id)
           VALUES (?, ?, ?, ?, ?, ?, ?)''',
        (scan_id, ip_address, mac_address, response_ms, hostname_resolved,
         manufacturer, matched_device_id),
    )
    conn.commit()


def get_scan_hosts(scan_id):
    db = get_db()
    return db.execute(
        'SELECT * FROM scan_hosts WHERE scan_id = ? ORDER BY ip_address',
        (scan_id,),
    ).fetchall()


def get_latest_scan_hosts_for_subnet(subnet_id):
    """Get hosts from the most recent completed scan for a subnet."""
    db = get_db()
    latest_scan = db.execute(
        '''SELECT id FROM scan_results
           WHERE subnet_id = ? AND status = 'completed'
           ORDER BY completed_at DESC LIMIT 1''',
        (subnet_id,),
    ).fetchone()
    if not latest_scan:
        return []
    return db.execute(
        'SELECT * FROM scan_hosts WHERE scan_id = ? ORDER BY ip_address',
        (latest_scan[0],),
    ).fetchall()


def count_new_devices_in_scan(scan_id):
    """Count how many hosts in a scan were newly discovered devices."""
    db = get_db()
    row = db.execute(
        'SELECT COUNT(*) FROM scan_hosts WHERE scan_id = ? AND is_new_device = 1',
        (scan_id,),
    ).fetchone()
    return row[0] if row else 0


def get_new_device_ids_from_latest_scan():
    """Get device IDs that were newly discovered in the most recent scan."""
    db = get_db()
    latest_scan = db.execute(
        '''SELECT id FROM scan_results
           WHERE status = 'completed'
           ORDER BY completed_at DESC LIMIT 1'''
    ).fetchone()
    if not latest_scan:
        return set()
    rows = db.execute(
        '''SELECT matched_device_id FROM scan_hosts
           WHERE scan_id = ? AND is_new_device = 1
             AND matched_device_id IS NOT NULL''',
        (latest_scan[0],),
    ).fetchall()
    return {row[0] for row in rows}


# ---------------------------------------------------------------------------
# Dashboard stats
# ---------------------------------------------------------------------------

def get_dashboard_stats():
    db = get_db()
    stats = {}
    stats['total_devices'] = db.execute(
        'SELECT COUNT(*) FROM devices WHERE is_active = 1'
    ).fetchone()[0]
    stats['total_subnets'] = db.execute(
        'SELECT COUNT(*) FROM subnets'
    ).fetchone()[0]
    stats['total_assignments'] = db.execute(
        'SELECT COUNT(*) FROM ip_assignments WHERE is_active = 1'
    ).fetchone()[0]
    last_scan = db.execute(
        'SELECT * FROM scan_results ORDER BY started_at DESC LIMIT 1'
    ).fetchone()
    stats['last_scan'] = dict(last_scan) if last_scan else None

    # Count new devices from the last completed scan
    stats['new_devices'] = 0
    last_completed = db.execute(
        '''SELECT id FROM scan_results
           WHERE status = 'completed'
           ORDER BY completed_at DESC LIMIT 1'''
    ).fetchone()
    if last_completed:
        stats['new_devices'] = db.execute(
            'SELECT COUNT(*) FROM scan_hosts WHERE scan_id = ? AND is_new_device = 1',
            (last_completed[0],),
        ).fetchone()[0]

    return stats
