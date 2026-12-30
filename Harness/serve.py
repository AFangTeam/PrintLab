#!/usr/bin/env python3
"""One service process, loopback + explicit private Tailscale listeners.

Direct sockets preserve WebSockets/camera streaming. Never binds 0.0.0.0.
"""
import argparse
import ipaddress
import json
import os
import socket
import subprocess
import sys
from pathlib import Path
import uvicorn

ROOT = Path(__file__).resolve().parent.parent


def default_port(service):
    if service != 'studio':
        return 8017
    # Match the existing CLI preview URL. Configuration can change only the
    # port, never the loopback bind address or Tailscale opt-in.
    from urllib.parse import urlsplit
    try:
        config = json.loads((ROOT / 'Runtime/config.json').read_text(encoding='utf-8'))
        url = urlsplit(config.get('studio_url', ''))
        if (url.scheme == 'http' and url.hostname == '127.0.0.1' and url.port
                and not url.username and not url.password and not url.query and not url.fragment
                and url.path in ('', '/')):
            return url.port
    except (OSError, ValueError, TypeError, AttributeError):
        pass
    return 8018


def listening_socket(host, port):
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        # Windows REUSEADDR permits concurrent listeners and ambiguous routing.
        option = socket.SO_EXCLUSIVEADDRUSE if sys.platform == 'win32' else socket.SO_REUSEADDR
        sock.setsockopt(socket.SOL_SOCKET, option, 1)
        sock.bind((host, port))
        sock.listen(2048)
        return sock
    except OSError:
        sock.close()
        raise


def main():
    p = argparse.ArgumentParser()
    p.add_argument('service', choices=['studio', 'bambuddy'])
    p.add_argument('--port', type=int, help='Override the default service port')
    args = p.parse_args()
    port = args.port if args.port is not None else default_port(args.service)
    if not 1 <= port <= 65535:
        p.error('port must be between 1 and 65535')
    if args.service == 'studio':
        os.environ['PRINTLAB_STUDIO_PORT'] = str(port)
    module = 'printlab.api:app' if args.service == 'studio' else 'backend.app.main:app'
    sys.path.insert(0, str(ROOT / ('Harness' if args.service == 'studio' else 'Runtime/vendor/bambuddy')))
    hosts = ['127.0.0.1']
    try:
        # macOS app CLI can be unavailable to launchd even while Tailscale is online.
        # The installer records the observed address; it is not a public bind.
        cfg = json.loads((ROOT/'Runtime/config.json').read_text(encoding="utf-8"))
        ip = cfg.get('tailscale_ip')
        if not ip:
            raise ValueError('No remote listener configured')
        if ipaddress.ip_address(ip) in ipaddress.ip_network('100.64.0.0/10'):
            hosts.append(ip)
    except (OSError, ValueError, subprocess.SubprocessError):
        print('Listening on localhost only.',flush=True)
    sockets=[]
    try:
        for host in hosts:
            try:
                sockets.append(listening_socket(host, port))
            except OSError as error:
                if host == '127.0.0.1':
                    hint = ('Check local network permissions for this process or sandbox. '
                            if isinstance(error, PermissionError) else '')
                    p.exit(1, f'Cannot listen on {host}:{port}: {error}. {hint}'
                           'Check for an existing service or use --port for a separate workspace.\n')
                print('Private Tailscale address not available; restart when network returns.',flush=True)
        config=uvicorn.Config(module,loop='asyncio',host='127.0.0.1',port=port,proxy_headers=False)
        uvicorn.Server(config).run(sockets=sockets)
    finally:
        for sock in sockets:sock.close()


if __name__=='__main__':
    main()
