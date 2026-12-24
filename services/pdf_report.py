import io
import ipaddress
from datetime import datetime

from fpdf import FPDF


# Word processors and phones type these in place of the plain ASCII forms
_PLAIN = str.maketrans({
    '\u2018': "'", '\u2019': "'", '\u201c': '"', '\u201d': '"',
    '\u2013': '-', '\u2014': '-', '\u2026': '...',
})


def _safe(val):
    """Sanitize a value for PDF output: handle None, non-string, and non-latin1 chars."""
    if val is None:
        return ''
    s = str(val).translate(_PLAIN)
    # Replace characters that Helvetica/Courier can't render
    return s.encode('latin-1', errors='replace').decode('latin-1')


class SubnetPDF(FPDF):
    """Custom PDF with header/footer for subnet reports."""

    def __init__(self, subnet_name, subnet_cidr, **kwargs):
        super().__init__(orientation='L', format='letter', **kwargs)
        self.subnet_name = subnet_name
        self.subnet_cidr = subnet_cidr

    def header(self):
        self.set_font('Helvetica', 'B', 14)
        self.cell(0, 8, f'{_safe(self.subnet_name)}  ({self.subnet_cidr})', new_x='LMARGIN', new_y='NEXT')
        self.set_font('Helvetica', '', 8)
        self.set_text_color(120, 120, 120)
        self.cell(0, 4, f'Generated {datetime.now().strftime("%Y-%m-%d %H:%M")}    '
                        f'NetManager Subnet Report', new_x='LMARGIN', new_y='NEXT')
        self.set_text_color(0, 0, 0)
        self.line(self.l_margin, self.get_y() + 1, self.w - self.r_margin, self.get_y() + 1)
        self.ln(4)

    def footer(self):
        self.set_y(-12)
        self.set_font('Helvetica', 'I', 7)
        self.set_text_color(150, 150, 150)
        self.cell(0, 10, f'Page {self.page_no()}/{{nb}}', align='C')


def generate_subnet_pdf(subnet, assignments, allocation, scan_hosts=None,
                        include_free=False):
    """Generate a printable PDF report for a subnet.

    Args:
        subnet: Subnet row (dict-like)
        assignments: List of ip_assignment rows for this subnet
        allocation: Allocation stats dict from calculate_allocation()
        scan_hosts: Optional list of scan_host rows from latest scan
        include_free: If True, the complete IP listing includes unassigned IPs.
                      If False (default), only assigned/alive IPs are listed.

    Returns:
        bytes of the PDF file
    """
    s = dict(subnet)
    pdf = SubnetPDF(s['name'], s['cidr'])
    pdf.alias_nb_pages()
    pdf.set_auto_page_break(auto=True, margin=15)
    pdf.add_page()

    # --- Summary block ---
    pdf.set_font('Helvetica', 'B', 10)
    pdf.cell(0, 6, 'Subnet Summary', new_x='LMARGIN', new_y='NEXT')
    pdf.set_font('Helvetica', '', 9)

    summary_items = [
        ('CIDR', _safe(s['cidr'])),
        ('Name', _safe(s['name'])),
        ('VLAN', str(s['vlan_id']) if s.get('vlan_id') else '-'),
        ('Gateway', _safe(s.get('gateway_ip')) or '-'),
        ('Total Hosts', str(allocation['total'])),
        ('Static', str(allocation.get('assigned', 0))),
        ('DHCP', str(allocation.get('dhcp_reservation', 0))),
        ('Reserved', str(allocation.get('reserved', 0))),
        ('Allocated', str(allocation.get('allocated', 0))),
        ('Used Total', f"{allocation['used']} ({allocation['pct_used']}%)"),
        ('Free', f"{allocation['free']} ({allocation['pct_free']}%)"),
    ]

    col_w = 65
    for i, (label, value) in enumerate(summary_items):
        if i > 0 and i % 4 == 0:
            pdf.ln(5)
        pdf.set_font('Helvetica', 'B', 8)
        pdf.cell(22, 5, f'{label}:')
        pdf.set_font('Helvetica', '', 9)
        pdf.cell(col_w - 22, 5, value)

    pdf.ln(8)

    if s.get('description'):
        pdf.set_font('Helvetica', 'I', 8)
        pdf.multi_cell(0, 4, _safe(s['description']))
        pdf.ln(4)

    # Build scan lookup
    scan_map = {}
    if scan_hosts:
        for h in scan_hosts:
            row = dict(h)
            scan_map[row['ip_address']] = row

    # --- Assignment table ---
    assignments_list = [dict(a) for a in assignments]

    pdf.set_font('Helvetica', 'B', 10)
    pdf.cell(0, 6, f'IP Assignments ({len(assignments_list)} entries)',
             new_x='LMARGIN', new_y='NEXT')
    pdf.ln(2)

    # Table header
    col_widths = [35, 50, 45, 55, 25, 55]
    headers = ['IP Address', 'Hostname', 'MAC Address', 'DNS Name', 'Type', 'Description']

    pdf.set_font('Helvetica', 'B', 8)
    pdf.set_fill_color(60, 60, 60)
    pdf.set_text_color(255, 255, 255)
    for w, h in zip(col_widths, headers):
        pdf.cell(w, 6, h, border=1, fill=True)
    pdf.ln()
    pdf.set_text_color(0, 0, 0)

    # Table rows
    pdf.set_font('Courier', '', 7.5)
    fill = False
    for a in assignments_list:
        if pdf.get_y() > pdf.h - 25:
            pdf.add_page()
            # Re-draw header row
            pdf.set_font('Helvetica', 'B', 8)
            pdf.set_fill_color(60, 60, 60)
            pdf.set_text_color(255, 255, 255)
            for w, h in zip(col_widths, headers):
                pdf.cell(w, 6, h, border=1, fill=True)
            pdf.ln()
            pdf.set_text_color(0, 0, 0)
            pdf.set_font('Courier', '', 7.5)
            fill = False

        if fill:
            pdf.set_fill_color(240, 240, 240)
        else:
            pdf.set_fill_color(255, 255, 255)

        ip = _safe(a.get('ip_address', ''))
        hostname = _safe(a.get('device_hostname'))[:24]
        mac = _safe(a.get('device_mac'))
        dns = _safe(a.get('dns_hostname'))[:26]
        atype = _safe(a.get('assignment_type', ''))
        desc = _safe(a.get('description'))[:26]

        row_data = [ip, hostname, mac, dns, atype, desc]
        for w, val in zip(col_widths, row_data):
            pdf.cell(w, 5, val, border=1, fill=True)
        pdf.ln()
        fill = not fill

    # --- Scan results section (if available) ---
    if scan_map:
        pdf.ln(6)
        pdf.set_font('Helvetica', 'B', 10)
        pdf.cell(0, 6, f'Last Scan Results ({len(scan_map)} hosts alive)',
                 new_x='LMARGIN', new_y='NEXT')
        pdf.ln(2)

        scan_cols = [35, 45, 55, 55, 25]
        scan_headers = ['IP Address', 'MAC Address', 'Hostname', 'Manufacturer', 'Ping (ms)']

        pdf.set_font('Helvetica', 'B', 8)
        pdf.set_fill_color(60, 60, 60)
        pdf.set_text_color(255, 255, 255)
        for w, h in zip(scan_cols, scan_headers):
            pdf.cell(w, 6, h, border=1, fill=True)
        pdf.ln()
        pdf.set_text_color(0, 0, 0)

        pdf.set_font('Courier', '', 7.5)
        fill = False

        sorted_scan = sorted(scan_map.values(),
                             key=lambda x: ipaddress.IPv4Address(x['ip_address']))
        for sh in sorted_scan:
            if pdf.get_y() > pdf.h - 25:
                pdf.add_page()
                pdf.set_font('Helvetica', 'B', 8)
                pdf.set_fill_color(60, 60, 60)
                pdf.set_text_color(255, 255, 255)
                for w, h in zip(scan_cols, scan_headers):
                    pdf.cell(w, 6, h, border=1, fill=True)
                pdf.ln()
                pdf.set_text_color(0, 0, 0)
                pdf.set_font('Courier', '', 7.5)
                fill = False

            if fill:
                pdf.set_fill_color(240, 240, 240)
            else:
                pdf.set_fill_color(255, 255, 255)

            row = [
                _safe(sh.get('ip_address', '')),
                _safe(sh.get('mac_address')),
                _safe(sh.get('hostname_resolved'))[:26],
                _safe(sh.get('manufacturer'))[:26],
                _safe(sh.get('response_ms')),
            ]
            for w, val in zip(scan_cols, row):
                pdf.cell(w, 5, val, border=1, fill=True)
            pdf.ln()
            fill = not fill

    # --- Full IP listing ---
    pdf.add_page()
    network = ipaddress.IPv4Network(s['cidr'], strict=False)
    assignment_map = {a['ip_address']: a for a in assignments_list}

    if include_free:
        title = f'Complete IP Address Listing ({s["cidr"]})'
    else:
        title = f'Assigned / Active IP Addresses ({s["cidr"]})'

    pdf.set_font('Helvetica', 'B', 10)
    pdf.cell(0, 6, title, new_x='LMARGIN', new_y='NEXT')
    if not include_free:
        pdf.set_font('Helvetica', 'I', 7)
        pdf.set_text_color(120, 120, 120)
        pdf.cell(0, 4, 'Showing only assigned or scan-detected IPs. '
                        'Export with "All IPs" to include empty rows.',
                 new_x='LMARGIN', new_y='NEXT')
        pdf.set_text_color(0, 0, 0)
    pdf.ln(2)

    full_cols = [35, 50, 45, 20, 20]
    full_headers = ['IP Address', 'Hostname', 'MAC Address', 'Status', 'Alive']

    def _draw_full_table_header():
        pdf.set_font('Helvetica', 'B', 8)
        pdf.set_fill_color(60, 60, 60)
        pdf.set_text_color(255, 255, 255)
        for w, h in zip(full_cols, full_headers):
            pdf.cell(w, 6, h, border=1, fill=True)
        pdf.ln()
        pdf.set_text_color(0, 0, 0)
        pdf.set_font('Courier', '', 7.5)

    _draw_full_table_header()

    fill = False
    for ip in network.hosts():
        ip_str = str(ip)

        info = assignment_map.get(ip_str)
        scan_info = scan_map.get(ip_str)

        # Skip unassigned/unseen IPs when not including free
        if not include_free and not info and not scan_info:
            continue

        if pdf.get_y() > pdf.h - 25:
            pdf.add_page()
            _draw_full_table_header()
            fill = False

        hostname = ''
        mac = ''
        status = 'free'
        alive = ''

        if info:
            hostname = _safe(info.get('device_hostname'))[:24]
            mac = _safe(info.get('device_mac'))
            status = _safe(info.get('assignment_type', 'static'))
        if scan_info:
            alive = 'yes'
            if not hostname:
                hostname = _safe(scan_info.get('hostname_resolved'))[:24]
            if not mac:
                mac = _safe(scan_info.get('mac_address'))

        if fill:
            pdf.set_fill_color(240, 240, 240)
        else:
            pdf.set_fill_color(255, 255, 255)

        # Color the status text
        if status != 'free' and alive:
            pdf.set_text_color(0, 128, 0)
        elif status != 'free':
            pdf.set_text_color(0, 0, 0)
        elif alive:
            pdf.set_text_color(200, 100, 0)
        else:
            pdf.set_text_color(160, 160, 160)

        row = [ip_str, hostname, mac, status, alive]
        for w, val in zip(full_cols, row):
            pdf.cell(w, 5, val, border=1, fill=True)
        pdf.ln()

        pdf.set_text_color(0, 0, 0)
        fill = not fill

    return pdf.output()
