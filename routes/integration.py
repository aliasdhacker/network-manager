import io

from flask import (Blueprint, render_template, request, redirect, url_for,
                   flash, jsonify, Response)

from db import models
from services.dhcp_parser import parse_isc_dhcp_config, generate_isc_dhcp_config
from services.dhcp_parser import parse_dnsmasq_config, generate_dnsmasq_config
from services.dns_parser import parse_bind_zone, generate_bind_forward_zone, generate_bind_reverse_zone
from services.import_export import parse_csv, generate_csv, validate_import, execute_import

integration_bp = Blueprint('integration', __name__, url_prefix='/integration')


@integration_bp.route('/')
def hub():
    subnets = models.get_all_subnets()
    return render_template('integration/hub.html', subnets=subnets)


@integration_bp.route('/import', methods=['GET'])
def import_page():
    return render_template('integration/import.html')


@integration_bp.route('/import', methods=['POST'])
def import_file():
    file = request.files.get('file')
    format_type = request.form.get('format', 'csv')

    if not file:
        flash('No file uploaded.', 'danger')
        return redirect(url_for('integration.import_page'))

    content = file.read().decode('utf-8-sig', errors='replace')

    try:
        if format_type == 'isc_dhcp':
            parsed = parse_isc_dhcp_config(content)
        elif format_type == 'dnsmasq':
            parsed = parse_dnsmasq_config(content)
        elif format_type == 'bind_zone':
            parsed = parse_bind_zone(content)
        elif format_type == 'csv':
            parsed = parse_csv(content)
        else:
            flash(f'Unknown format: {format_type}', 'danger')
            return redirect(url_for('integration.import_page'))

        # Validate against existing data
        validation = validate_import(parsed)

        return render_template('integration/preview.html',
                               parsed=parsed, validation=validation,
                               format_type=format_type,
                               raw_content=content)
    except Exception as e:
        flash(f'Error parsing file: {e}', 'danger')
        return redirect(url_for('integration.import_page'))


@integration_bp.route('/import/execute', methods=['POST'])
def execute_import_route():
    format_type = request.form.get('format')
    raw_content = request.form.get('raw_content', '')
    conflict_mode = request.form.get('conflict_mode', 'skip')

    try:
        if format_type == 'isc_dhcp':
            parsed = parse_isc_dhcp_config(raw_content)
        elif format_type == 'dnsmasq':
            parsed = parse_dnsmasq_config(raw_content)
        elif format_type == 'bind_zone':
            parsed = parse_bind_zone(raw_content)
        elif format_type == 'csv':
            parsed = parse_csv(raw_content)
        else:
            flash(f'Unknown format: {format_type}', 'danger')
            return redirect(url_for('integration.hub'))

        result = execute_import(parsed, conflict_mode=conflict_mode)
        flash(
            f'Import complete: {result["imported"]} imported, '
            f'{result["skipped"]} skipped, {result["errors"]} errors.',
            'success',
        )
    except Exception as e:
        flash(f'Import failed: {e}', 'danger')

    return redirect(url_for('integration.hub'))


@integration_bp.route('/export/<format_type>')
def export_file(format_type):
    subnet_ids = request.args.getlist('subnet_ids', type=int)
    # The exports add their own dot after the domain, so drop a typed one
    domain = request.args.get('domain', '').strip().rstrip('.') or 'example.test'

    # Gather data
    subnets = []
    all_assignments = []
    if subnet_ids:
        for sid in subnet_ids:
            subnet = models.get_subnet(sid)
            if subnet:
                subnets.append(subnet)
                assignments = models.get_assignments_for_subnet(sid)
                all_assignments.extend(assignments)
    else:
        subnets = models.get_all_subnets()
        for s in subnets:
            assignments = models.get_assignments_for_subnet(s['id'])
            all_assignments.extend(assignments)

    try:
        if format_type == 'isc_dhcp':
            content = generate_isc_dhcp_config(subnets, all_assignments, domain)
            filename = 'dhcpd.conf'
            mimetype = 'text/plain'
        elif format_type == 'dnsmasq':
            content = generate_dnsmasq_config(all_assignments)
            filename = 'dnsmasq-dhcp.conf'
            mimetype = 'text/plain'
        elif format_type == 'bind_forward':
            content = generate_bind_forward_zone(domain, all_assignments)
            filename = f'db.{domain}'
            mimetype = 'text/plain'
        elif format_type == 'bind_reverse':
            if subnets:
                content = generate_bind_reverse_zone(subnets[0], all_assignments, domain)
                filename = 'db.reverse'
            else:
                flash('No subnets selected for reverse zone.', 'danger')
                return redirect(url_for('integration.hub'))
            mimetype = 'text/plain'
        elif format_type == 'csv':
            content = generate_csv(all_assignments, subnets)
            filename = 'network-export.csv'
            mimetype = 'text/csv'
        else:
            flash(f'Unknown export format: {format_type}', 'danger')
            return redirect(url_for('integration.hub'))

        return Response(
            content,
            mimetype=mimetype,
            headers={'Content-Disposition': f'attachment; filename={filename}'},
        )
    except Exception as e:
        flash(f'Export failed: {e}', 'danger')
        return redirect(url_for('integration.hub'))
