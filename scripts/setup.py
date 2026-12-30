"""Install the workbench into this checkout on macOS or Windows."""
import argparse
import os
from pathlib import Path
import shutil
import subprocess
import sys

import npm_install

ROOT = Path(__file__).resolve().parent.parent


def run(command, directory=ROOT):
    subprocess.run(command, cwd=directory, check=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--models', action='store_true',
                        help='Also install CadQuery for STEP import and parametric builds')
    parser.add_argument('--workbench-only', action='store_true',
                        help='Defer the independent print-file inspector until you need print checks')
    args = parser.parse_args()
    os.environ['PRINTLAB_ROOT'] = str(ROOT)
    os.environ.pop('PYTHONPATH', None)
    os.environ['PYTHONNOUSERSITE'] = '1'
    if sys.version_info < (3, 11):
        raise SystemExit('Python 3.11 or newer is required.')
    os.environ['PYTHONUTF8'] = '1'
    node = shutil.which('node')
    npm = shutil.which('npm.cmd' if sys.platform == 'win32' else 'npm')
    if not node or not npm:
        raise SystemExit('Install Node.js 22 or newer, including npm, then rerun setup.')
    try:
        run([node, '-e', 'if (Number(process.versions.node.split(".")[0]) < 22) process.exit(1)'])
    except (OSError, subprocess.CalledProcessError) as error:
        raise SystemExit(f'Cannot run {node}. Check node --version and use Node.js 22+ with npm.') from error
    environment = ROOT / 'Runtime/venv'
    python = environment / ('Scripts/python.exe' if sys.platform == 'win32' else 'bin/python')
    if not python.is_file():
        run([sys.executable, '-m', 'venv', str(environment)])
    try:
        run([str(python), '-m', 'pip', 'install', '--require-hashes', '-r', 'scripts/requirements.lock'])
    except subprocess.CalledProcessError:
        raise SystemExit('Python dependencies failed. Check the pip error above, Python version and '
                         'access to your package index (usually PyPI) from this terminal or sandbox.') from None
    if args.models:
        try:
            run([str(python), '-m', 'pip', 'install', '-e', './Harness[models]'])
        except subprocess.CalledProcessError:
            raise SystemExit('CadQuery installation failed. Check the pip error above. '
                             'For the workbench alone, rerun setup without --models.') from None
    else:
        run([str(python), '-m', 'pip', 'install', '--no-deps', '-e', './Harness'])
    run([str(python), '-m', 'pip', 'check'])
    if args.models:
        print('Checking the CadQuery kernel. The first load can take several minutes.', flush=True)
        run([str(python), '-c', 'import cadquery as cq; print("CadQuery", cq.__version__)'])
    npm_command = [os.environ.get('COMSPEC', 'cmd.exe'), '/d', '/c', npm] if sys.platform == 'win32' else [npm]
    npm_install.install(npm_command, ROOT / 'Harness/studio')
    run([*npm_command, 'run', 'build'], ROOT / 'Harness/studio')
    run([str(python), '-X', 'utf8', 'scripts/init_workspace.py'])
    install_inspector = f'{python.relative_to(ROOT).as_posix()} scripts/install_inspector.py'
    if args.workbench_only:
        print(f'Inspector setup skipped. Before print checks, install it if missing: {install_inspector}')
    else:
        try:
            run([str(python), '-X', 'utf8', 'scripts/install_inspector.py'])
        except subprocess.CalledProcessError:
            raise SystemExit('Workbench built. The independent print-file inspector failed to install. '
                             f'Resolve the error above, then retry just this step: {install_inspector}') from None
    if not args.models:
        print('For STEP import and parametric models, rerun setup with --models. Blender is installed separately.')
    print('PrintLab installed. Run scripts/start.ps1 on Windows or bash scripts/start.sh on macOS.')


if __name__ == '__main__':
    main()
