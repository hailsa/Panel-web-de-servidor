#!/usr/bin/python3
"""Guest-side adapter for the same reviewed Debian update workflow."""
import json
import os
from pathlib import Path
import sys

from shc_updates import CACHE, STATE, handle


def execute():
    if os.geteuid() != 0 or len(sys.argv) != 2 or len(sys.argv[1]) > 16000:
        raise ValueError('Solicitud del agente inválida.')
    release = Path('/etc/os-release').read_text().splitlines()
    if 'ID=debian' not in release and 'ID="debian"' not in release:
        raise ValueError('El flujo de actualizaciones está habilitado para Debian.')
    request = json.loads(sys.argv[1])
    os.umask(0o077)
    for directory in (STATE, CACHE, STATE / 'plans', STATE / 'jobs', STATE / 'backups'):
        directory.mkdir(mode=0o700, exist_ok=True)
    return handle(request)


if __name__ == '__main__':
    try:
        print(json.dumps(execute(), ensure_ascii=True))
    except Exception as error:
        print(json.dumps({'error': str(error)[:1000]}, ensure_ascii=True))
