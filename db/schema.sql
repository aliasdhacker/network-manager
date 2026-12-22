PRAGMA foreign_keys = ON;
PRAGMA journal_mode = WAL;

-- Subnets
CREATE TABLE IF NOT EXISTS subnets (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    cidr            TEXT NOT NULL UNIQUE,
    name            TEXT NOT NULL,
    vlan_id         INTEGER,
    gateway_ip      TEXT,
    description     TEXT DEFAULT '',
    created_at      TEXT NOT NULL DEFAULT (datetime('now')),
    updated_at      TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE UNIQUE INDEX IF NOT EXISTS idx_subnets_cidr ON subnets(cidr);

-- Devices
CREATE TABLE IF NOT EXISTS devices (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    hostname        TEXT,
    mac_address     TEXT,
    device_type     TEXT DEFAULT 'unknown',
    manufacturer    TEXT,
    os_info         TEXT,
    location        TEXT,
    notes           TEXT DEFAULT '',
    is_active       INTEGER DEFAULT 1,
    created_at      TEXT NOT NULL DEFAULT (datetime('now')),
    updated_at      TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE INDEX IF NOT EXISTS idx_devices_mac ON devices(mac_address);
CREATE INDEX IF NOT EXISTS idx_devices_hostname ON devices(hostname);

-- IP Assignments
CREATE TABLE IF NOT EXISTS ip_assignments (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    ip_address      TEXT NOT NULL,
    subnet_id       INTEGER NOT NULL,
    device_id       INTEGER,
    assignment_type TEXT NOT NULL DEFAULT 'static',
    dns_hostname    TEXT,
    description     TEXT DEFAULT '',
    is_active       INTEGER DEFAULT 1,
    created_at      TEXT NOT NULL DEFAULT (datetime('now')),
    updated_at      TEXT NOT NULL DEFAULT (datetime('now')),
    FOREIGN KEY (subnet_id) REFERENCES subnets(id) ON DELETE CASCADE,
    FOREIGN KEY (device_id) REFERENCES devices(id) ON DELETE SET NULL
);

CREATE UNIQUE INDEX IF NOT EXISTS idx_ip_unique_active
    ON ip_assignments(ip_address) WHERE is_active = 1;
CREATE INDEX IF NOT EXISTS idx_ip_subnet ON ip_assignments(subnet_id);
CREATE INDEX IF NOT EXISTS idx_ip_device ON ip_assignments(device_id);

-- Tags
CREATE TABLE IF NOT EXISTS tags (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    name            TEXT NOT NULL UNIQUE,
    color           TEXT DEFAULT '#6c757d'
);

CREATE TABLE IF NOT EXISTS device_tags (
    device_id       INTEGER NOT NULL,
    tag_id          INTEGER NOT NULL,
    PRIMARY KEY (device_id, tag_id),
    FOREIGN KEY (device_id) REFERENCES devices(id) ON DELETE CASCADE,
    FOREIGN KEY (tag_id) REFERENCES tags(id) ON DELETE CASCADE
);

-- Scan Results
CREATE TABLE IF NOT EXISTS scan_results (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    subnet_id       INTEGER,
    scan_type       TEXT NOT NULL,
    started_at      TEXT NOT NULL DEFAULT (datetime('now')),
    completed_at    TEXT,
    total_hosts     INTEGER DEFAULT 0,
    hosts_scanned   INTEGER DEFAULT 0,
    total_to_scan   INTEGER DEFAULT 0,
    status          TEXT DEFAULT 'running',
    error_message   TEXT,
    FOREIGN KEY (subnet_id) REFERENCES subnets(id) ON DELETE SET NULL
);

CREATE TABLE IF NOT EXISTS scan_hosts (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    scan_id         INTEGER NOT NULL,
    ip_address      TEXT NOT NULL,
    mac_address     TEXT,
    response_ms     REAL,
    hostname_resolved TEXT,
    manufacturer    TEXT,
    matched_device_id INTEGER,
    is_new_device   INTEGER DEFAULT 0,
    open_ports      TEXT DEFAULT '',
    discovered_services TEXT DEFAULT '',
    device_class    TEXT,
    discovered_at   TEXT NOT NULL DEFAULT (datetime('now')),
    FOREIGN KEY (scan_id) REFERENCES scan_results(id) ON DELETE CASCADE,
    FOREIGN KEY (matched_device_id) REFERENCES devices(id) ON DELETE SET NULL
);

CREATE INDEX IF NOT EXISTS idx_scan_hosts_scan ON scan_hosts(scan_id);
CREATE INDEX IF NOT EXISTS idx_scan_hosts_ip ON scan_hosts(ip_address);
