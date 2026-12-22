let currentScanId = null;
let pollInterval = null;
let currentSubnetId = null;

async function startScan() {
    const subnetId = document.getElementById('subnetSelect').value;
    const scanType = document.getElementById('scanType').value;

    if (!subnetId) {
        alert('Please select a subnet.');
        return;
    }

    currentSubnetId = subnetId;

    // Disable button
    const btn = document.getElementById('startScanBtn');
    btn.disabled = true;
    btn.innerHTML = '<i class="bi bi-hourglass-split"></i> Scanning...';

    // Show progress, reset color
    document.getElementById('progressCard').style.display = 'block';
    const bar = document.getElementById('progressBar');
    bar.style.width = '0%';
    bar.textContent = '0%';
    bar.classList.remove('bg-success', 'bg-danger');
    bar.classList.add('bg-info');
    document.getElementById('progressText').textContent = 'Starting scan...';

    // Clear results
    document.getElementById('resultsBody').innerHTML =
        '<tr><td colspan="8" class="text-center text-muted py-4"><div class="spinner-border spinner-border-sm"></div> Scanning...</td></tr>';
    document.getElementById('resultCount').textContent = '0';
    document.getElementById('viewSubnetBtn').style.display = 'none';

    try {
        const response = await apiCall('/scanner/api/start', 'POST', {
            subnet_id: parseInt(subnetId),
            scan_type: scanType,
        });

        currentScanId = response.scan_id;
        pollInterval = setInterval(pollStatus, 500);
    } catch (err) {
        btn.disabled = false;
        btn.innerHTML = '<i class="bi bi-play-fill"></i> Start Scan';
        alert('Failed to start scan: ' + err.message);
    }
}

function getPhaseText(pct, scanType) {
    if (scanType === 'deep') {
        if (pct < 45)  return 'Pinging hosts...';
        if (pct < 50)  return 'Collecting ARP table...';
        if (pct < 60)  return 'mDNS & SSDP discovery...';
        if (pct < 85)  return 'TCP port scanning...';
        if (pct < 100) return 'Resolving hostnames & manufacturers...';
        return 'Finalizing...';
    }
    // Quick / ping-only
    if (pct < 70)  return 'Pinging hosts...';
    if (pct < 75)  return 'Collecting ARP table...';
    if (pct < 100) return 'Resolving hostnames & manufacturers...';
    return 'Finalizing...';
}

async function pollStatus() {
    if (!currentScanId) return;

    try {
        const status = await apiCall(`/scanner/api/status/${currentScanId}`);

        // Update progress
        const pct = status.progress_pct;
        document.getElementById('progressBar').style.width = pct + '%';
        document.getElementById('progressBar').textContent = pct + '%';

        const scanType = document.getElementById('scanType').value;
        const phaseText = getPhaseText(pct, scanType);
        document.getElementById('progressText').textContent = `${phaseText} (${pct}%)`;

        if (status.status === 'completed' || status.status === 'failed') {
            clearInterval(pollInterval);
            pollInterval = null;

            const btn = document.getElementById('startScanBtn');
            btn.disabled = false;
            btn.innerHTML = '<i class="bi bi-play-fill"></i> Start Scan';

            if (status.status === 'completed') {
                document.getElementById('progressBar').classList.remove('bg-info');
                document.getElementById('progressBar').classList.add('bg-success');
                document.getElementById('progressText').textContent =
                    `Scan complete! Found ${status.total_hosts_found} hosts` +
                    (status.new_devices > 0 ? ` (${status.new_devices} newly discovered)` : '') +
                    `. Devices and IPs have been added to the registry.`;
                loadResults();
            } else {
                document.getElementById('progressBar').classList.remove('bg-info');
                document.getElementById('progressBar').classList.add('bg-danger');
                document.getElementById('progressText').textContent =
                    'Scan failed: ' + (status.error_message || 'Unknown error');
            }
        }
    } catch (err) {
        // Silently retry
    }
}

// Icons for device classes
const DEVICE_CLASS_ICONS = {
    windows: '<i class="bi bi-windows text-info"></i> Windows',
    linux:   '<i class="bi bi-terminal text-success"></i> Linux',
    camera:  '<i class="bi bi-camera-video text-warning"></i> Camera',
    printer: '<i class="bi bi-printer text-secondary"></i> Printer',
    mobile:  '<i class="bi bi-phone text-primary"></i> Mobile',
};

// Names and banners come from devices on the network: never trust them as HTML
function escapeHtml(value) {
    return String(value).replace(/[&<>"']/g, c => ({
        '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;',
    }[c]));
}

function formatPorts(host) {
    let parts = [];

    // Open ports
    let ports = {};
    if (host.open_ports) {
        try { ports = typeof host.open_ports === 'string' ? JSON.parse(host.open_ports) : host.open_ports; }
        catch(e) { ports = {}; }
    }
    const portKeys = Object.keys(ports);
    if (portKeys.length > 0) {
        const portBadges = portKeys.map(p => {
            const svc = ports[p];
            return `<span class="badge bg-secondary me-1" title="Port ${escapeHtml(p)}">${escapeHtml(svc)}</span>`;
        }).join('');
        parts.push(portBadges);
    }

    // Discovered services (mDNS/SSDP)
    let services = [];
    if (host.discovered_services) {
        try { services = typeof host.discovered_services === 'string' ? JSON.parse(host.discovered_services) : host.discovered_services; }
        catch(e) { services = []; }
    }
    if (services.length > 0) {
        const svcBadges = services.slice(0, 3).map(s => {
            // Clean up mDNS service type for display
            let label = s.replace('._tcp.local.', '').replace('_', '');
            if (label.length > 16) label = label.substring(0, 14) + '..';
            return `<span class="badge bg-info text-dark me-1" title="${escapeHtml(s)}">${escapeHtml(label)}</span>`;
        }).join('');
        parts.push(svcBadges);
        if (services.length > 3) {
            parts.push(`<span class="text-muted">+${services.length - 3} more</span>`);
        }
    }

    return parts.join(' ') || '-';
}

async function loadResults() {
    if (!currentScanId) return;

    const data = await apiCall(`/scanner/api/results/${currentScanId}`);
    const tbody = document.getElementById('resultsBody');
    document.getElementById('resultCount').textContent = data.hosts.length;

    if (data.hosts.length === 0) {
        tbody.innerHTML = '<tr><td colspan="8" class="text-center text-muted py-4">No hosts found.</td></tr>';
        return;
    }

    const newCount = data.hosts.filter(h => h.is_new_device).length;

    tbody.innerHTML = data.hosts.map(h => {
        let statusBadge;
        if (h.is_new_device) {
            statusBadge = `<a href="/devices/${h.matched_device_id}" class="badge bg-warning text-dark text-decoration-none new-device-badge"><i class="bi bi-stars"></i> NEW</a>`;
        } else if (h.matched_device_id) {
            statusBadge = `<a href="/devices/${h.matched_device_id}" class="badge bg-success text-decoration-none"><i class="bi bi-check"></i> Known</a>`;
        } else {
            statusBadge = '<span class="badge bg-secondary">Unknown</span>';
        }

        const rowClass = h.is_new_device ? 'class="new-device-row"' : '';
        const deviceClass = h.device_class
            ? (DEVICE_CLASS_ICONS[h.device_class] || escapeHtml(h.device_class))
            : '-';

        return `<tr ${rowClass}>
            <td><code class="mono">${escapeHtml(h.ip_address)}</code></td>
            <td><code class="mono">${escapeHtml(h.mac_address || '-')}</code></td>
            <td>${escapeHtml(h.hostname_resolved || '-')}</td>
            <td>${escapeHtml(h.manufacturer || '-')}</td>
            <td>${deviceClass}</td>
            <td>${formatPorts(h)}</td>
            <td>${h.response_ms !== null ? h.response_ms + 'ms' : '-'}</td>
            <td>${statusBadge}</td>
        </tr>`;
    }).join('');

    // Update count badge to show new device count
    const countBadge = document.getElementById('resultCount');
    if (newCount > 0) {
        countBadge.innerHTML = `${data.hosts.length} <span class="badge bg-warning text-dark ms-1">${newCount} new</span>`;
    } else {
        countBadge.textContent = data.hosts.length;
    }

    // Show "View Subnet" link
    if (currentSubnetId) {
        const viewBtn = document.getElementById('viewSubnetBtn');
        viewBtn.href = `/subnets/${currentSubnetId}`;
        viewBtn.style.display = 'inline-block';
    }
}
