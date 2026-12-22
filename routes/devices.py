from flask import Blueprint, render_template, request, redirect, url_for, flash, jsonify

from db import models
from services.ip_registry import normalize_mac

devices_bp = Blueprint('devices', __name__, url_prefix='/devices')


@devices_bp.route('/')
def list_devices():
    search = request.args.get('search', '')
    subnet_id = request.args.get('subnet_id', type=int)
    tag = request.args.get('tag', '')
    device_type = request.args.get('device_type', '')
    page = request.args.get('page', 1, type=int)

    devices, total = models.get_all_devices(
        search=search or None,
        subnet_id=subnet_id,
        tag=tag or None,
        device_type=device_type or None,
        page=page,
    )

    # Get IPs for each device
    device_list = []
    for d in devices:
        assignments = models.get_assignments_for_device(d['id'])
        tags = models.get_tags_for_device(d['id'])
        device_list.append({
            **dict(d),
            'ips': [dict(a) for a in assignments],
            'tags': [dict(t) for t in tags],
        })

    all_subnets = models.get_all_subnets()
    all_tags = models.get_all_tags()
    device_types = ['server', 'workstation', 'printer', 'switch', 'router',
                    'access_point', 'firewall', 'iot', 'phone', 'unknown']
    total_pages = max(1, (total + 49) // 50)

    # Get IDs of newly discovered devices from the latest scan
    new_device_ids = models.get_new_device_ids_from_latest_scan()

    return render_template('devices/list.html', devices=device_list, total=total,
                           page=page, total_pages=total_pages, search=search,
                           subnet_id=subnet_id, tag=tag, device_type=device_type,
                           subnets=all_subnets, tags=all_tags,
                           device_types=device_types,
                           new_device_ids=new_device_ids)


@devices_bp.route('/new')
def new_device():
    subnets = models.get_all_subnets()
    all_tags = models.get_all_tags()
    device_types = ['server', 'workstation', 'printer', 'switch', 'router',
                    'access_point', 'firewall', 'iot', 'phone', 'unknown']
    return render_template('devices/form.html', device=None, subnets=subnets,
                           tags=all_tags, device_types=device_types,
                           assignments=[], device_tags=[])


@devices_bp.route('/', methods=['POST'])
def create_device():
    hostname = request.form.get('hostname', '').strip() or None
    mac_address = request.form.get('mac_address', '').strip() or None
    device_type = request.form.get('device_type', 'unknown')
    manufacturer = request.form.get('manufacturer', '').strip() or None
    os_info = request.form.get('os_info', '').strip() or None
    location = request.form.get('location', '').strip() or None
    notes = request.form.get('notes', '').strip()

    if mac_address:
        mac_address = normalize_mac(mac_address)

    device_id = models.create_device(hostname, mac_address, device_type,
                                     manufacturer, os_info, location, notes)

    # Handle IP assignment if provided
    ip_address = request.form.get('ip_address', '').strip()
    subnet_id = request.form.get('subnet_id', type=int)
    assignment_type = request.form.get('assignment_type', 'static')
    dns_hostname = request.form.get('dns_hostname', '').strip() or None

    if ip_address and subnet_id:
        try:
            models.create_ip_assignment(ip_address, subnet_id, device_id,
                                        assignment_type, dns_hostname)
        except Exception as e:
            flash(f'Device created but IP assignment failed: {e}', 'warning')
            return redirect(url_for('devices.view_device', device_id=device_id))

    # Handle tags
    tag_ids = request.form.getlist('tags')
    for tag_id in tag_ids:
        models.add_tag_to_device(device_id, int(tag_id))

    flash(f'Device "{hostname or "Unnamed"}" created.', 'success')
    return redirect(url_for('devices.view_device', device_id=device_id))


@devices_bp.route('/<int:device_id>')
def view_device(device_id):
    device = models.get_device(device_id)
    if not device:
        flash('Device not found.', 'danger')
        return redirect(url_for('devices.list_devices'))

    assignments = models.get_assignments_for_device(device_id)
    tags = models.get_tags_for_device(device_id)
    subnets = models.get_all_subnets()
    return render_template('devices/detail.html', device=device,
                           assignments=assignments, tags=tags, subnets=subnets)


@devices_bp.route('/<int:device_id>/edit')
def edit_device(device_id):
    device = models.get_device(device_id)
    if not device:
        flash('Device not found.', 'danger')
        return redirect(url_for('devices.list_devices'))

    subnets = models.get_all_subnets()
    all_tags = models.get_all_tags()
    assignments = models.get_assignments_for_device(device_id)
    device_tags = models.get_tags_for_device(device_id)
    device_types = ['server', 'workstation', 'printer', 'switch', 'router',
                    'access_point', 'firewall', 'iot', 'phone', 'unknown']
    return render_template('devices/form.html', device=device, subnets=subnets,
                           tags=all_tags, device_types=device_types,
                           assignments=assignments, device_tags=device_tags)


@devices_bp.route('/<int:device_id>', methods=['POST'])
def update_device(device_id):
    hostname = request.form.get('hostname', '').strip() or None
    mac_address = request.form.get('mac_address', '').strip() or None
    device_type = request.form.get('device_type', 'unknown')
    manufacturer = request.form.get('manufacturer', '').strip() or None
    os_info = request.form.get('os_info', '').strip() or None
    location = request.form.get('location', '').strip() or None
    notes = request.form.get('notes', '').strip()

    if mac_address:
        mac_address = normalize_mac(mac_address)

    models.update_device(device_id, hostname, mac_address, device_type,
                         manufacturer, os_info, location, notes)

    # Update tags
    device_tags = models.get_tags_for_device(device_id)
    existing_tag_ids = {t['id'] for t in device_tags}
    new_tag_ids = set(int(tid) for tid in request.form.getlist('tags'))

    for tid in existing_tag_ids - new_tag_ids:
        models.remove_tag_from_device(device_id, tid)
    for tid in new_tag_ids - existing_tag_ids:
        models.add_tag_to_device(device_id, tid)

    flash(f'Device "{hostname or "Unnamed"}" updated.', 'success')
    return redirect(url_for('devices.view_device', device_id=device_id))


@devices_bp.route('/<int:device_id>/delete', methods=['POST'])
def delete_device(device_id):
    device = models.get_device(device_id)
    if device:
        models.delete_device(device_id)
        flash(f'Device "{device["hostname"] or "Unnamed"}" deactivated.', 'success')
    return redirect(url_for('devices.list_devices'))


@devices_bp.route('/<int:device_id>/add-ip', methods=['POST'])
def add_ip(device_id):
    ip_address = request.form.get('ip_address', '').strip()
    subnet_id = request.form.get('subnet_id', type=int)
    assignment_type = request.form.get('assignment_type', 'static')
    dns_hostname = request.form.get('dns_hostname', '').strip() or None

    if not ip_address or not subnet_id:
        flash('IP address and subnet are required.', 'danger')
        return redirect(url_for('devices.view_device', device_id=device_id))

    try:
        models.create_ip_assignment(ip_address, subnet_id, device_id,
                                    assignment_type, dns_hostname)
        flash(f'IP {ip_address} assigned.', 'success')
    except Exception as e:
        flash(f'Failed to assign IP: {e}', 'danger')

    return redirect(url_for('devices.view_device', device_id=device_id))


@devices_bp.route('/<int:device_id>/release-ip/<int:assignment_id>', methods=['POST'])
def release_ip(device_id, assignment_id):
    models.release_ip_assignment(assignment_id)
    flash('IP released.', 'success')
    return redirect(url_for('devices.view_device', device_id=device_id))


# ---------------------------------------------------------------------------
# Tags API
# ---------------------------------------------------------------------------

@devices_bp.route('/api/tags', methods=['POST'])
def api_create_tag():
    data = request.get_json()
    name = data.get('name', '').strip()
    color = data.get('color', '#6c757d')
    if not name:
        return jsonify({'error': 'Name required'}), 400
    try:
        tag_id = models.create_tag(name, color)
        return jsonify({'id': tag_id, 'name': name, 'color': color})
    except Exception as e:
        return jsonify({'error': str(e)}), 400
