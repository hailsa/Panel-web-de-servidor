"""Run the fixed updates adapter in a configured guest over QEMU Guest Agent."""
import base64
import json
import subprocess
import time


def guest_updates(virsh, domain, payload):
    def agent(execute, arguments):
        command = json.dumps({'execute': execute, 'arguments': arguments})
        return json.loads(virsh('qemu-agent-command', '--domain', domain, '--timeout', '3',
                                command, timeout=4))['return']

    allowed = {'inventory': (), 'refresh': ('confirm',), 'preview': ('scope',),
               'apply': ('plan_id', 'confirm', 'acknowledge'), 'logs': ('job_id',),
               'changelog': ('package',)}
    action = payload.get('operation')
    if not isinstance(action, str) or action not in allowed:
        raise ValueError('Operación de actualizaciones inválida.')
    request = json.dumps({'action': action, **{key: payload.get(key) for key in allowed[action]}})
    if len(request) > 16000:
        raise ValueError('Solicitud demasiado grande.')
    try:
        job = agent('guest-exec', {'path': '/usr/local/libexec/shc-guest-updates',
                                  'arg': [request], 'capture-output': True})
    except (ValueError, KeyError, subprocess.TimeoutExpired):
        return {'configured': False, 'reason': 'Se requiere un invitado Debian encendido con QEMU Guest Agent y el adaptador de actualizaciones instalado.'}

    deadline = time.monotonic() + 85
    while time.monotonic() < deadline:
        status = agent('guest-exec-status', {'pid': job['pid']})
        if status.get('exited'):
            if status.get('exitcode') != 0 or status.get('out-truncated'):
                raise ValueError('El invitado no pudo completar la consulta.')
            data = json.loads(base64.b64decode(status['out-data']))
            if 'error' in data:
                raise ValueError(data['error'])
            return {'configured': True, **data}
        time.sleep(0.4)
    raise ValueError('El invitado no respondió a tiempo.')
