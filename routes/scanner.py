import json
import threading

from flask import Blueprint, render_template, request, jsonify, current_app

from db import models
from db.database import get_standalone_db
from services.network_scanner import NetworkScanner

scanner_bp = Blueprint('scanner', __name__, url_prefix='/scanner')

_scan_threads = {}


@scanner_bp.route('/')
def scan_page():
    subnets = models.get_all_subnets()
    recent_scans = models.get_recent_scans(limit=10)
    return render_template('scanner/scan.html', subnets=subnets,
                           recent_scans=recent_scans)


@scanner_bp.route('/api/start', methods=['POST'])
def start_scan():
    data = request.get_json()
    subnet_id = data.get('subnet_id')
    scan_type = data.get('scan_type', 'combined')

    subnet = models.get_subnet(subnet_id)
    if not subnet:
        return jsonify({'error': 'Subnet not found'}), 404

    import ipaddress
    network = ipaddress.IPv4Network(subnet['cidr'], strict=False)
    total_hosts = sum(1 for _ in network.hosts())

    scan_id = models.create_scan(subnet_id, scan_type, total_hosts)

    db_path = current_app.config['DATABASE_PATH']
    config = {
        'max_workers': current_app.config['SCAN_MAX_WORKERS'],
        'ping_timeout_ms': current_app.config['SCAN_PING_TIMEOUT_MS'],
        'ping_count': current_app.config['SCAN_PING_COUNT'],
    }

    def run_scan():
        conn = get_standalone_db(db_path)
        try:
            scanner = NetworkScanner(
                max_workers=config['max_workers'],
                ping_timeout_ms=config['ping_timeout_ms'],
                ping_count=config['ping_count'],
            )

            def on_progress(completed, total):
                conn.execute(
                    'UPDATE scan_results SET hosts_scanned=?, total_to_scan=? WHERE id=?',
                    (completed, total, scan_id),
                )
                conn.commit()

            deep = scan_type == 'deep'
            results = scanner.scan_subnet(subnet['cidr'], on_progress, deep=deep)

            for host in results:
                # --- Match or create device ---
                device_id = None
                is_new_device = False
                if host.mac:
                    device = conn.execute(
                        'SELECT id FROM devices WHERE mac_address = ? AND is_active = 1',
                        (host.mac,),
                    ).fetchone()
                    if device:
                        device_id = device[0]

                # If no MAC match, check if a device is already linked via IP assignment
                if device_id is None:
                    existing_assign = conn.execute(
                        'SELECT device_id FROM ip_assignments WHERE ip_address = ? AND is_active = 1',
                        (host.ip,),
                    ).fetchone()
                    if existing_assign and existing_assign[0]:
                        device_id = existing_assign[0]

                if device_id is None:
                    cursor = conn.execute(
                        '''INSERT INTO devices
                           (hostname, mac_address, device_type, manufacturer)
                           VALUES (?, ?, ?, ?)''',
                        (host.hostname, host.mac,
                         host.device_class or 'unknown', host.manufacturer),
                    )
                    device_id = cursor.lastrowid
                    is_new_device = True

                # Update device with latest info from scan
                if not is_new_device:
                    updates = []
                    params = []
                    if host.mac:
                        updates.append('mac_address = COALESCE(mac_address, ?)')
                        params.append(host.mac)
                    if host.manufacturer:
                        updates.append('manufacturer = COALESCE(manufacturer, ?)')
                        params.append(host.manufacturer)
                    if host.hostname:
                        updates.append('hostname = ?')
                        params.append(host.hostname)
                    if updates:
                        params.append(device_id)
                        conn.execute(
                            f'UPDATE devices SET {", ".join(updates)} WHERE id = ?',
                            params,
                        )

                # --- Create or update IP assignment ---
                existing = conn.execute(
                    'SELECT id FROM ip_assignments WHERE ip_address = ? AND is_active = 1',
                    (host.ip,),
                ).fetchone()
                if not existing:
                    conn.execute(
                        '''INSERT INTO ip_assignments
                           (ip_address, subnet_id, device_id, assignment_type,
                            dns_hostname)
                           VALUES (?, ?, ?, 'static', ?)''',
                        (host.ip, subnet_id, device_id, host.hostname),
                    )
                else:
                    conn.execute(
                        '''UPDATE ip_assignments
                           SET device_id = ?, dns_hostname = ?,
                               updated_at = datetime('now')
                           WHERE id = ?''',
                        (device_id, host.hostname, existing[0]),
                    )

                # --- Update device_type if we inferred a device class ---
                if host.device_class and device_id:
                    conn.execute(
                        '''UPDATE devices SET device_type = ?
                           WHERE id = ? AND device_type = 'unknown' ''',
                        (host.device_class, device_id),
                    )

                # --- Record in scan_hosts for history ---
                ports_json = json.dumps(host.open_ports) if host.open_ports else ''
                svc_json = json.dumps(host.discovered_services) if host.discovered_services else ''
                conn.execute(
                    '''INSERT INTO scan_hosts
                       (scan_id, ip_address, mac_address, response_ms,
                        hostname_resolved, manufacturer, matched_device_id,
                        is_new_device, open_ports, discovered_services,
                        device_class)
                       VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)''',
                    (scan_id, host.ip, host.mac, host.response_ms,
                     host.hostname, host.manufacturer, device_id,
                     1 if is_new_device else 0, ports_json, svc_json,
                     host.device_class),
                )

            conn.execute(
                '''UPDATE scan_results
                   SET status='completed', total_hosts=?, completed_at=datetime('now')
                   WHERE id=?''',
                (len(results), scan_id),
            )
            conn.commit()
        except Exception as e:
            conn.execute(
                '''UPDATE scan_results
                   SET status='failed', completed_at=datetime('now'), error_message=?
                   WHERE id=?''',
                (str(e), scan_id),
            )
            conn.commit()
        finally:
            conn.close()

    thread = threading.Thread(target=run_scan, daemon=True)
    thread.start()
    _scan_threads[scan_id] = thread

    return jsonify({'scan_id': scan_id})


@scanner_bp.route('/api/status/<int:scan_id>')
def scan_status(scan_id):
    scan = models.get_scan(scan_id)
    if not scan:
        return jsonify({'error': 'Scan not found'}), 404

    total = scan['total_to_scan'] or 100
    scanned = scan['hosts_scanned'] or 0
    # Progress is now reported as percentage directly (scaled/100)
    progress = min(100, int(scanned / total * 100)) if total > 0 else 0

    # Count newly discovered devices in this scan
    new_devices = 0
    if scan['status'] == 'completed':
        new_devices = models.count_new_devices_in_scan(scan_id)

    return jsonify({
        'status': scan['status'],
        'progress_pct': progress,
        'hosts_scanned': scanned,
        'total_to_scan': total,
        'total_hosts_found': scan['total_hosts'],
        'new_devices': new_devices,
        'error_message': scan['error_message'],
    })


@scanner_bp.route('/api/results/<int:scan_id>')
def scan_results(scan_id):
    hosts = models.get_scan_hosts(scan_id)
    return jsonify({
        'hosts': [dict(h) for h in hosts],
    })


@scanner_bp.route('/api/adopt', methods=['POST'])
def adopt_hosts():
    data = request.get_json()
    scan_id = data.get('scan_id')
    host_ids = data.get('host_ids', [])

    adopted = 0
    hosts = models.get_scan_hosts(scan_id)

    for host in hosts:
        if host_ids and host['id'] not in host_ids:
            continue
        if host['matched_device_id']:
            continue  # Already known

        # Create device
        device_id = models.create_device(
            hostname=host['hostname_resolved'],
            mac_address=host['mac_address'],
            manufacturer=host['manufacturer'],
        )

        # Find the subnet for this IP
        scan = models.get_scan(scan_id)
        if scan and scan['subnet_id']:
            try:
                models.create_ip_assignment(
                    host['ip_address'], scan['subnet_id'], device_id, 'static',
                )
            except Exception:
                pass  # IP might already be assigned

        adopted += 1

    return jsonify({'adopted': adopted})
