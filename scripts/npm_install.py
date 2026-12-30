"""Install a locked dependency set, retrying only a failed network transfer."""
import os
import re
import subprocess
import sys


NETWORK_ERROR = re.compile(r'^npm (?:error|ERR!) code (?:EIDLETIMEOUT|ETIMEDOUT|ECONNRESET|EAI_AGAIN)\s*$', re.M)


def install(command, directory):
    env = os.environ.copy()
    # Keep an explicit user timeout. npm's default can leave a single transfer
    # idle for five minutes even when every other dependency has arrived.
    if not any(key.lower() == 'npm_config_fetch_timeout' for key in env):
        env['npm_config_fetch_timeout'] = '60000'
    for attempt in range(2):
        result = subprocess.run([*command, 'ci', '--prefer-offline'], cwd=directory, env=env,
                                stderr=subprocess.PIPE, encoding='utf-8', errors='replace')
        if result.stderr:
            sys.stderr.write(result.stderr)
        if result.returncode == 0:
            return
        if attempt or not NETWORK_ERROR.search(result.stderr):
            raise SystemExit(f'npm ci failed in {directory}. Resolve the npm error above and retry this step.')
        print('npm download interrupted. Retrying once using the same lock and verified cache.', flush=True)
