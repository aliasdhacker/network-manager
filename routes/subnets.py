import ipaddress

from flask import Blueprint, render_template, request, redirect, url_for, flash, jsonify, make_response

from db import models
from services.subnet_manager import calculate_allocation, get_free_ips, get_all_host_ips
from services.pdf_report import generate_subnet_pdf

subnets_bp = Blueprint('subnets', __name__, url_prefix='/subnets')


@subnets_bp.route('/')
def list_subnets():
    subnets = models.get_all_subnets()
    subnet_data = []
    for s in subnets:
        assignments = models.get_assignments_for_subnet(s['id'])
        alloc = calculate_allocation(s['cidr'], assignments)
        subnet_data.append({**dict(s), 'allocation': alloc})
    return render_template('subnets/list.html', subnets=subnet_data)


@subnets_bp.route('/new')
def new_subnet():
    return render_template('subnets/form.html', subnet=None)


@subnets_bp.route('/', methods=['POST'])
def create_subnet():
    cidr = request.form.get('cidr', '').strip()
    name = request.form.get('name', '').strip()
    vlan_id = request.form.get('vlan_id', '').strip() or None
    gateway_ip = request.form.get('gateway_ip', '').strip() or None
    description = request.form.get('description', '').strip()

    # Validate CIDR
    try:
        network = ipaddress.IPv4Network(cidr, strict=False)
        cidr = str(network)  # Normalize
    except ValueError as e:
        flash(f'Invalid CIDR notation: {e}', 'danger')
        return redirect(url_for('subnets.new_subnet'))

    if vlan_id:
        try:
            vlan_id = int(vlan_id)
        except ValueError:
            flash('VLAN ID must be a number.', 'danger')
            return redirect(url_for('subnets.new_subnet'))

    try:
        subnet_id = models.create_subnet(cidr, name, vlan_id, gateway_ip, description)
        flash(f'Subnet "{name}" ({cidr}) created.', 'success')
        return redirect(url_for('subnets.view_subnet', subnet_id=subnet_id))
    except Exception as e:
        flash(f'Error creating subnet: {e}', 'danger')
        return redirect(url_for('subnets.new_subnet'))


@subnets_bp.route('/<int:subnet_id>')
def view_subnet(subnet_id):
    subnet = models.get_subnet(subnet_id)
    if not subnet:
        flash('Subnet not found.', 'danger')
        return redirect(url_for('subnets.list_subnets'))

    assignments = models.get_assignments_for_subnet(subnet_id)
    alloc = calculate_allocation(subnet['cidr'], assignments)

    # Get latest scan data for "last seen" overlay
    scan_hosts = models.get_latest_scan_hosts_for_subnet(subnet_id)
    scan_map = {h['ip_address']: dict(h) for h in scan_hosts}

    # Build IP grid data
    network = ipaddress.IPv4Network(subnet['cidr'], strict=False)
    assignment_map = {a['ip_address']: dict(a) for a in assignments}

    ip_grid = []
    for ip in network.hosts():
        ip_str = str(ip)
        info = assignment_map.get(ip_str)
        scan_info = scan_map.get(ip_str)

        if info:
            status = info['assignment_type']
        else:
            status = 'free'

        ip_grid.append({
            'ip': ip_str,
            'status': status,
            'device_hostname': info['device_hostname'] if info else None,
            'device_id': info['device_id'] if info else None,
            'assignment_id': info['id'] if info else None,
            'description': info['description'] if info else None,
            'last_seen': bool(scan_info),
            'is_new': bool(scan_info and scan_info.get('is_new_device')),
            'response_ms': scan_info['response_ms'] if scan_info else None,
            'scan_mac': scan_info['mac_address'] if scan_info else None,
            'scan_hostname': scan_info['hostname_resolved'] if scan_info else None,
        })

    return render_template('subnets/detail.html', subnet=subnet,
                           allocation=alloc, ip_grid=ip_grid,
                           assignments=assignments,
                           has_scan_data=len(scan_hosts) > 0)


@subnets_bp.route('/<int:subnet_id>/edit')
def edit_subnet(subnet_id):
    subnet = models.get_subnet(subnet_id)
    if not subnet:
        flash('Subnet not found.', 'danger')
        return redirect(url_for('subnets.list_subnets'))
    return render_template('subnets/form.html', subnet=subnet)


@subnets_bp.route('/<int:subnet_id>', methods=['POST'])
def update_subnet(subnet_id):
    cidr = request.form.get('cidr', '').strip()
    name = request.form.get('name', '').strip()
    vlan_id = request.form.get('vlan_id', '').strip() or None
    gateway_ip = request.form.get('gateway_ip', '').strip() or None
    description = request.form.get('description', '').strip()

    try:
        network = ipaddress.IPv4Network(cidr, strict=False)
        cidr = str(network)
    except ValueError as e:
        flash(f'Invalid CIDR notation: {e}', 'danger')
        return redirect(url_for('subnets.edit_subnet', subnet_id=subnet_id))

    if vlan_id:
        try:
            vlan_id = int(vlan_id)
        except ValueError:
            flash('VLAN ID must be a number.', 'danger')
            return redirect(url_for('subnets.edit_subnet', subnet_id=subnet_id))

    models.update_subnet(subnet_id, cidr, name, vlan_id, gateway_ip, description)
    flash(f'Subnet "{name}" updated.', 'success')
    return redirect(url_for('subnets.view_subnet', subnet_id=subnet_id))


@subnets_bp.route('/<int:subnet_id>/delete', methods=['POST'])
def delete_subnet(subnet_id):
    subnet = models.get_subnet(subnet_id)
    if subnet:
        models.delete_subnet(subnet_id)
        flash(f'Subnet "{subnet["name"]}" deleted.', 'success')
    return redirect(url_for('subnets.list_subnets'))


@subnets_bp.route('/<int:subnet_id>/free-ips')
def free_ips(subnet_id):
    subnet = models.get_subnet(subnet_id)
    if not subnet:
        return jsonify({'error': 'Subnet not found'}), 404

    count = request.args.get('count', 10, type=int)
    assignments = models.get_assignments_for_subnet(subnet_id)
    free = get_free_ips(subnet['cidr'], assignments, count)
    return jsonify({'free_ips': free, 'count': len(free)})


@subnets_bp.route('/<int:subnet_id>/quick-assign', methods=['POST'])
def quick_assign(subnet_id):
    """API endpoint: create an IP assignment (optionally with a new device) from the grid."""
    subnet = models.get_subnet(subnet_id)
    if not subnet:
        return jsonify({'error': 'Subnet not found'}), 404

    data = request.get_json()
    ip_address = data.get('ip_address', '').strip()
    if not ip_address:
        return jsonify({'error': 'IP address is required'}), 400

    # Validate IP belongs to this subnet
    from services.subnet_manager import validate_ip_in_subnet
    if not validate_ip_in_subnet(ip_address, subnet['cidr']):
        return jsonify({'error': f'{ip_address} is not within {subnet["cidr"]}'}), 400

    # Check if IP is already assigned
    existing = models.get_active_ip_by_address(ip_address)
    if existing:
        return jsonify({'error': f'{ip_address} is already assigned'}), 409

    hostname = data.get('hostname') or None
    mac_address = data.get('mac_address') or None
    assignment_type = data.get('assignment_type', 'allocated')
    dns_hostname = data.get('dns_hostname') or None
    description = data.get('description') or ''

    if mac_address:
        from services.ip_registry import normalize_mac
        mac_address = normalize_mac(mac_address)

    # Create or find device if hostname or MAC provided
    device_id = None
    if hostname or mac_address:
        if mac_address:
            existing_device = models.find_device_by_mac(mac_address)
            if existing_device:
                device_id = existing_device['id']

        if not device_id:
            device_id = models.create_device(
                hostname=hostname,
                mac_address=mac_address,
                device_type='unknown',
            )

    try:
        assignment_id = models.create_ip_assignment(
            ip_address, subnet_id, device_id,
            assignment_type, dns_hostname, description,
        )
        return jsonify({
            'ok': True,
            'assignment_id': assignment_id,
            'device_id': device_id,
            'ip_address': ip_address,
        })
    except Exception as e:
        return jsonify({'error': f'Failed to create assignment: {e}'}), 500


@subnets_bp.route('/<int:subnet_id>/pdf')
def export_pdf(subnet_id):
    subnet = models.get_subnet(subnet_id)
    if not subnet:
        flash('Subnet not found.', 'danger')
        return redirect(url_for('subnets.list_subnets'))

    try:
        assignments = models.get_assignments_for_subnet(subnet_id)
        alloc = calculate_allocation(subnet['cidr'], assignments)
        scan_hosts = models.get_latest_scan_hosts_for_subnet(subnet_id)

        include_free = request.args.get('include_free', '0') == '1'
        pdf_bytes = bytes(generate_subnet_pdf(
            subnet, assignments, alloc, scan_hosts,
            include_free=include_free,
        ))

        safe_name = subnet['name'].replace(' ', '_').replace('/', '-')
        filename = f'{safe_name}_{subnet["cidr"].replace("/", "-")}.pdf'

        response = make_response(pdf_bytes)
        response.headers['Content-Type'] = 'application/pdf'
        response.headers['Content-Length'] = len(pdf_bytes)
        response.headers['Content-Disposition'] = f'attachment; filename="{filename}"'
        response.headers['Cache-Control'] = 'no-cache'
        return response
    except Exception as e:
        flash(f'PDF generation failed: {e}', 'danger')
        return redirect(url_for('subnets.view_subnet', subnet_id=subnet_id))
