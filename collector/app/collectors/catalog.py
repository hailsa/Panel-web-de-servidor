"""Read-only systemd, storage and locally curated application inventories."""
import ipaddress
import json
import os
from pathlib import Path
import socket
import subprocess
import time
from functools import lru_cache
from uuid import UUID
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import urlsplit


def output(*args):
    return subprocess.run(args, check=True, capture_output=True, text=True, timeout=4,
                          env={**os.environ, 'LC_ALL': 'C'}).stdout


def services():
    active = {}
    for line in output('systemctl', 'list-units', '--type=service', '--all', '--no-pager',
                       '--no-legend', '--plain', '--full').splitlines():
        parts = line.split(None, 4)
        if len(parts) >= 4:
            active[parts[0]] = dict(zip(('unit', 'load', 'active', 'sub', 'description'), parts))
    for line in output('systemctl', 'list-unit-files', '--type=service', '--no-pager',
                       '--no-legend', '--full').splitlines():
        parts = line.split()
        if len(parts) >= 2:
            item = active.setdefault(parts[0], {'unit': parts[0], 'active': 'inactive', 'sub': '—'})
            item['enabled'] = parts[1]
    return {'services': sorted(active.values(), key=lambda item: item['unit'])}


def storage():
    data = json.loads(output('lsblk', '--json', '--bytes', '--output',
                             'NAME,TYPE,SIZE,FSTYPE,LABEL,MOUNTPOINTS,FSAVAIL,FSUSE%,MODEL,TRAN,RO'))
    try:
        data['raid'] = Path('/proc/mdstat').read_text().splitlines()
    except OSError:
        data['raid'] = []
    return data


@lru_cache(maxsize=48)
def guest_listeners(guest, interval):
    from ..vm_management import vm_request
    from fastapi import HTTPException
    try:
        data = vm_request({'action': 'guest-ports', 'id': guest})
        return data.get('ports', []) if data.get('available') else None
    except HTTPException:
        return None


def application_status(app):
    try:
        url = urlsplit(app['url'])
        host = ipaddress.ip_address(url.hostname)
        port = url.port or (443 if url.scheme == 'https' else 80)
        if url.scheme not in {'http', 'https'} or url.username or url.password:
            return None
        if not (host.is_private or host.is_loopback) or host.is_unspecified or host.is_link_local:
            return None
        guest = app.get('guest')
        if guest:
            listeners = guest_listeners(str(UUID(guest)), int(time.monotonic() // 15))
            online = None if listeners is None else any(
                entry.get('protocol') == 'tcp' and entry.get('port') == port
                and entry.get('address', '').strip('[]') in {'*', '0.0.0.0', '::', str(host)}
                for entry in listeners
            )
        else:
            with socket.create_connection((str(host), port), timeout=0.6):
                online = True
    except (KeyError, TypeError, ValueError):
        return None
    except OSError:
        online = False
    return {'name': app.get('name', str(host)), 'location': app.get('location', 'Servidor'),
            'url': app['url'], 'online': online}


def applications():
    path = Path('/etc/shc-monitor/applications.json')
    try:
        entries = json.loads(path.read_text()) if path.stat().st_size <= 32768 else []
    except FileNotFoundError:
        entries = []
    if not isinstance(entries, list):
        raise ValueError('Catálogo inválido')
    with ThreadPoolExecutor(max_workers=8) as pool:
        rows = list(pool.map(application_status, [item for item in entries[:24] if isinstance(item, dict)]))
    return {'applications': [item for item in rows if item]}
