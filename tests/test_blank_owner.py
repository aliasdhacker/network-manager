from services.dns_parser import parse_bind_zone


def _records(zone):
    return [(h['name'], h['ip']) for h in parse_bind_zone(zone)['hosts']]


def test_blank_owner_means_the_name_above():
    zone = (
        'alpha    IN  A  192.0.2.10\n'
        '         IN  A  192.0.2.11\n'
        '; a comment does not change the owner\n'
        '\t3600 IN A 192.0.2.12\n'
        '         A      192.0.2.13\n'
        'bravo    IN  MX 10 mail.example.test.\n'
        '         IN  A  192.0.2.20\n'
    )
    assert _records(zone) == [
        ('alpha', '192.0.2.10'), ('alpha', '192.0.2.11'),
        ('alpha', '192.0.2.12'), ('alpha', '192.0.2.13'),
        ('bravo', '192.0.2.20'),
    ]


def test_blank_owner_after_a_multi_line_record():
    zone = (
        '$TTL 86400\n'
        '@ IN SOA ns1.example.test. admin.example.test. (\n'
        '2026122901 ; serial (unbalanced in a comment\n'
        '3600 1800 604800 86400\n'
        ')\n'
        '    IN  A  192.0.2.1\n'
    )
    assert _records(zone) == [('@', '192.0.2.1')]


def test_indented_line_that_names_its_host_still_imports():
    assert _records('    alpha IN A 192.0.2.10\n') == [('alpha', '192.0.2.10')]
