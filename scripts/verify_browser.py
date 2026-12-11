"""Verify the actual server and browser using a temporary synthetic project."""
import json
import datetime as dt
import io
from PIL import Image
import os
from pathlib import Path
import platform
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import urllib.request

from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parent.parent


def verify_codex_terminal(browser, base, workspace, output):
    page = browser.new_page(viewport={'width': 1100, 'height': 730})
    errors = []
    page.on('pageerror', lambda error: errors.append(str(error)))
    try:
        page.add_init_script("""
            window.printlabCodex = true;
            window.codexActions = [];
            window.signedIn = false;
            window.webkit = {messageHandlers: {
                printlabLanguage: {postMessage: value => window.lastLanguage = value},
                printlabTheme: {postMessage: value => window.lastTheme = value},
                printlabCodex: {postMessage: message => {
                    const {id, action} = message;
                    window.codexActions.push(message);
                    const send = event => window.dispatchEvent(new CustomEvent('printlab:codex',
                        {detail: {id, action, ...event}}));
                    const result = state => queueMicrotask(() => send({type: 'result', state}));
                    if (action === 'status') result(window.signedIn ? 'connected' : 'signed-out');
                    if (action === 'login') window.finishLogin = () => {window.signedIn = true; result('connected')};
                    if (action === 'stop') result('stopped');
                    if (action === 'terminal' || action === 'resume') {
                        const label = action === 'resume' ? 'Session picker' : 'Codex ready';
                        // Codex requests the synchronized-output mode before it draws.
                        queueMicrotask(() => send({type: 'output', data: btoa('\\x1b[?2026$p' + label)}));
                    }
                }},
            }};
        """)
        def button(label):
            return page.get_by_role('button', name=label, exact=True)

        page.goto(base)
        button('New Idea').click()
        dialog = page.get_by_role('dialog')
        name = dialog.get_by_label('What do you want to make?')
        expect(name).to_be_focused()
        expect(button('Create project')).to_be_disabled()
        name.fill('Cable holder 线夹')
        dialog.get_by_label('What should it do?').fill('Route two cables')
        dialog.get_by_label('Known dimensions or references').fill('间距 16 mm')
        button('Create project').click()
        expect(page.get_by_role('heading', name='Cable holder 线夹', exact=True)).to_be_visible()
        expect(page.locator('main')).to_contain_text('间距 16 mm')
        pid = page.url.rsplit('/', 1)[1]
        project, = (workspace / 'Project').glob(pid + '-*')
        assert '间距 16 mm' in (project / 'brief.md').read_text(encoding='utf-8')
        assert not list((project / 'Print').iterdir())
        page.set_viewport_size({'width': 320, 'height': 600})
        tabs = page.get_by_role('tablist', name='Project contents')
        assert tabs.evaluate('el => el.scrollWidth <= el.clientWidth')
        assert page.evaluate('document.documentElement.scrollWidth <= window.innerWidth')
        page.set_viewport_size({'width': 1100, 'height': 730})
        page.get_by_role('tab', name='Brief & Decisions').press('ArrowRight')
        expect(page.get_by_role('tab', name='Files', exact=False)).to_have_attribute('aria-selected', 'true')
        button('Continue in Codex').click()
        expect(page.locator('.codex-draft')).to_contain_text('context ' + pid)
        expect(page.locator('.codex-screen')).to_be_hidden()
        button('Sign in with ChatGPT').click()
        button('Cancel sign-in').click()
        button('Sign in with ChatGPT').click()
        page.evaluate('window.finishLogin()')
        expect(page.get_by_role('status')).to_contain_text('Codex is using this PrintLab workspace')
        expect(page.locator('.xterm-rows')).to_contain_text('Codex ready')
        page.wait_for_function("window.codexActions.some(item => item.action === 'input')")
        replies = page.evaluate("window.codexActions.filter(item => item.action === 'input').map(item => item.data)")
        assert replies == ['\x1b[?2026;2$y'], "Expected only the terminal protocol reply before insert"
        button('Insert prompt').click()
        messages = page.evaluate("window.codexActions.filter(item => item.action === 'input').slice(1)")
        assert len(messages) == 1 and 'context ' + pid in messages[0]['data']
        assert '\n' not in messages[0]['data'] and '\r' not in messages[0]['data']
        page.set_viewport_size({'width': 720, 'height': 560})
        expect(page.locator('.sidebar-bottom button svg')).to_be_visible()
        page.wait_for_function("window.codexActions.some(item => item.action === 'resize' && item.rows > 3)")
        page.set_viewport_size({'width': 1100, 'height': 730})
        page.get_by_role('link', name='Overview', exact=True).click()
        page.get_by_role('link', name='Codex Terminal', exact=True).click()
        expect(page.locator('.xterm-rows')).to_contain_text('Codex ready')
        page.get_by_role('combobox', name='Language').select_option('zh-CN')
        expect(page.locator('.xterm-rows')).to_contain_text('Codex ready')
        assert page.evaluate('window.lastLanguage') == 'zh-CN'
        page.get_by_role('combobox', name='界面语言').select_option('en')
        button('Switch to dark mode').click()
        assert page.evaluate('window.lastTheme') == 'dark'
        assert page.evaluate("window.codexActions.filter(item => item.action === 'terminal').length") == 1
        button('End session').click()
        button('Resume a session').click()
        expect(page.locator('.xterm-rows')).to_contain_text('Session picker')
        button('End session').click()
        expect(button('Open Codex terminal')).to_be_visible()
        page.screenshot(path=str(output / 'codex-connected-dark.png'), animations='disabled')
        page.get_by_role('link', name='Setup & Team').click()
        button('Set up with Codex').click()
        expect(page.locator('.codex-draft')).to_contain_text('onboarding status')
        button('Dismiss prompt').click()
        expect(page.locator('.codex-draft')).to_have_count(0)
        assert errors == [], errors
    finally:
        page.close()


def verify_project_deletion(page, base, workspace, project, sibling, output):
    def directory(item):
        return workspace / 'Project' / f"{item['id']}-{item['slug']}"

    target = directory(project)
    original = workspace / 'original.stl'
    original.write_bytes(b'solid original\nendsolid original\n')
    imported = target / 'Sources' / 'project-only-copy.stl'
    shutil.copyfile(original, imported)
    source = original.read_bytes()
    sibling_metadata = directory(sibling) / 'project.json'
    sibling_before = sibling_metadata.read_bytes()

    page.goto(base + '/#/projects')
    page.get_by_role('heading', name=project['name'], exact=True).click()
    delete = page.get_by_role('button', name='Delete project', exact=True)
    delete.click()
    dialog = page.get_by_role('dialog')
    expect(dialog).to_contain_text(project['name'])
    expect(dialog).to_contain_text(project['id'])
    cancel = dialog.get_by_role('button', name='Cancel', exact=True)
    expect(cancel).to_be_focused()
    dialog.screenshot(path=str(output / 'delete-project-confirmation.png'), animations='disabled')
    cancel.click()
    expect(dialog).not_to_be_visible()
    assert imported.read_bytes() == source

    desktop = page.viewport_size
    page.set_viewport_size({'width': 390, 'height': 844})
    # Emulate another local tab already checking a job. No printer is configured.
    operation = workspace / 'Runtime/workbench/operations' / ('a' * 32 + '.json')
    operation.parent.mkdir(parents=True, exist_ok=True)
    operation.write_text(json.dumps({'project_id': project['id'], 'state': 'checking'}),
                         encoding='utf-8')
    delete.click()
    confirm = dialog.get_by_role('button', name='Delete permanently', exact=True)
    confirm.click()
    expect(dialog.get_by_role('alert')).to_contain_text('Cannot delete this project')
    assert imported.read_bytes() == source
    operation.unlink()
    confirm.click()
    page.wait_for_url(base + '/#/projects')
    expect(page.get_by_role('status')).to_contain_text(project['name'])
    sibling_card = page.get_by_role('heading', name=sibling['name'], exact=True)
    target_card = page.get_by_role('heading', name=project['name'], exact=True)
    expect(sibling_card).to_be_visible()
    expect(target_card).to_have_count(0)
    assert not target.exists()
    assert not list(workspace.rglob(imported.name)), 'Project source still on disk'
    assert original.read_bytes() == source
    assert sibling_metadata.read_bytes() == sibling_before
    page.reload()
    expect(sibling_card).to_be_visible()
    expect(target_card).to_have_count(0)
    page.set_viewport_size(desktop)


def main():
    output = ROOT / 'Runtime/verification'
    output.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='PrintLab browser 中文 ') as temporary:
        workspace = Path(temporary).resolve()
        for name in ('Context', 'config', 'Templates'):
            shutil.copytree(ROOT / name, workspace / name)
        for name in ('profile.md', 'taste.md', 'team.md', 'agent-policy.json'):
            target = workspace / 'Context' / name
            if not target.exists():
                target.write_text((workspace / 'config' / (name + '.example')).read_text(encoding='utf-8'), encoding='utf-8')
        (workspace / 'Harness/studio').mkdir(parents=True)
        shutil.copytree(ROOT / 'Harness/studio/dist', workspace / 'Harness/studio/dist')
        shutil.copy2(ROOT / 'AGENTS.md', workspace / 'AGENTS.md')
        environment = {**os.environ, 'PRINTLAB_ROOT': str(workspace), 'PYTHONUTF8': '1',
                       'PYTHONPATH': str(ROOT / 'Harness')}
        command = [sys.executable, '-X', 'utf8', '-m', 'printlab.cli']
        created = subprocess.check_output([*command, 'new', 'Windows 中文工作流验收',
                                          '--brief', '验证用途与尺寸记录'], env=environment)
        project = json.loads(created)
        disposable = json.loads(subprocess.check_output(
            [*command, 'new', '待删除的临时作品'], env=environment))
        # Synthetic recovered images exercise the real document route and Gallery rendering.
        preview_dir = workspace / 'Library/References/PrintHistory/CloudPreviews'
        preview_dir.mkdir(parents=True)
        (preview_dir.parents[1] / 'favorites.json').write_text(json.dumps({'items': [
            {'id': 'hook', 'title': '耳机挂钩', 'category': '实用品'},
            {'id': 'ornament', 'title': '桌面摆件', 'category': '造型与摆件'},
        ]}, ensure_ascii=False), encoding='utf-8')
        image = io.BytesIO()
        Image.new('RGB', (8, 8), 'red').save(image, format='PNG')
        (preview_dir / 'fixture.png').write_bytes(image.getvalue())
        config_path = workspace / 'Runtime/config.json'
        config = {}
        config['printer_id'] = 2
        config['bambuddy_url'] = 'http://127.0.0.1:1'
        config_path.write_text(json.dumps(config), encoding='utf-8')
        rows = [{'id': f'archive-{i}', 'archive_id': i, 'printer_id': 2, 'name': kind,
                 'status': 'completed', 'is_print_event': True,
                 'model_preview': {'kind': kind, 'url': '/api/documents/Library/References/PrintHistory/CloudPreviews/fixture.png'}}
                for i, kind in enumerate(['cloud_plate', 'reference_plate', 'sliced_plate'], 1)]
        cache = workspace / 'Runtime/history/latest.json'
        cache.parent.mkdir(parents=True)
        cache.write_text(json.dumps({'printer_id': 2, 'updated_at': dt.datetime.now(dt.timezone.utc).isoformat(),
                                     'items': rows, 'counts': {'prints': 3}, 'coverage': {'cloud_history_synced': False}}), encoding='utf-8')
        with socket.socket() as listener:
            listener.bind(('127.0.0.1', 0))
            port = listener.getsockname()[1]
        log = (output / 'server.log').open('w', encoding='utf-8')
        process = subprocess.Popen([sys.executable, '-X', 'utf8', str(ROOT / 'Harness/serve.py'),
                                    'studio', '--port', str(port)], env=environment, stdout=log, stderr=log)
        base = f'http://127.0.0.1:{port}'
        try:
            for attempt in range(100):
                if process.poll() is not None:
                    raise RuntimeError('Server exited before becoming healthy')
                try:
                    with urllib.request.urlopen(base + '/api/health', timeout=1) as response:
                        assert json.load(response)['ok']
                    break
                except OSError:
                    time.sleep(.2)
            else:
                raise RuntimeError('Server startup timed out')
            with sync_playwright() as playwright:
                engine = os.environ.get('PRINTLAB_BROWSER_ENGINE', 'chromium')
                browser = {'chromium': playwright.chromium, 'webkit': playwright.webkit}[engine].launch()
                page = browser.new_page(viewport={'width': 1440, 'height': 1000})
                failures = []
                page.on('pageerror', lambda error: failures.append(str(error)))
                page.goto(base)
                expect(page.locator('html')).to_have_attribute('lang', 'en')
                page.get_by_role('heading', name='Overview', exact=True).wait_for()
                page.get_by_role('heading', name='Print Gallery', exact=True).scroll_into_view_if_needed()
                page.get_by_text('Configured plate preview', exact=True).wait_for()
                page.get_by_text('Original model reference', exact=True).wait_for()
                page.get_by_text('Sliced model preview', exact=True).wait_for()
                page.wait_for_function("Array.from(document.querySelectorAll('.gallery-cover img')).filter(i => i.complete && i.naturalWidth === 8).length === 3")
                page.screenshot(path=str(output / 'recovered-previews.png'), full_page=True, animations='disabled')
                setup = page.get_by_role('link', name='Set up Bambuddy', exact=True)
                expect(setup).to_have_attribute('href', '#/device')
                setup.click()
                expect(page.get_by_role('heading', name='Bambuddy setup', exact=True)).to_be_visible()
                expect(page.get_by_role('link', name='Manage inventory', exact=True)).to_have_count(0)
                language = page.get_by_role('combobox', name='Language')
                language.select_option('zh-CN')
                expect(page.locator('html')).to_have_attribute('lang', 'zh-CN')
                expect(page.get_by_role('heading', name='设备与材料', exact=True)).to_be_visible()
                expect(page.get_by_role('heading', name='Bambuddy 设置', exact=True)).to_be_visible()
                page.reload()
                expect(page.get_by_role('combobox', name='界面语言')).to_have_value('zh-CN')
                expect(page.get_by_role('heading', name='设备与材料', exact=True)).to_be_visible()
                page.get_by_role('combobox', name='界面语言').select_option('en')
                expect(page.get_by_role('heading', name='Device & Materials', exact=True)).to_be_visible()
                def available_manager(route):
                    response = route.fetch()
                    route.fulfill(response=response, json={
                        **response.json(), 'print_manager_url': 'http://127.0.0.1:8000/bambuddy',
                    })
                page.route('**/api/overview', available_manager)
                page.reload()
                expect(page.get_by_role('link', name='Manage inventory')).to_have_attribute(
                    'href', '/api/print-manager/inventory')
                # The overview was populated while Bambuddy was reachable.
                # On click the configured server is gone, so setup must load.
                with page.expect_popup() as popup:
                    page.get_by_role('link', name='Manage inventory').click()
                fallback = popup.value
                expect(fallback.get_by_role('heading', name='Bambuddy setup', exact=True)).to_be_visible()
                fallback.close()
                page.unroute('**/api/overview', available_manager)
                checked = []
                for route, title in [('onboarding', 'Setup & Team'), ('projects', 'Projects'), ('prepared', 'Prepared Prints'),
                                     ('history', 'Print History'), ('favorites', 'Favorites'),
                                     ('shop', 'Shopping List'), ('library', 'Library'), ('device', 'Device & Materials')]:
                    page.goto(base + '/#/' + route)
                    page.get_by_role('heading', name=title, exact=True).wait_for()
                    checked.append(route)
                page.goto(base + '/#/favorites')
                page.get_by_role('button', name='Functional', exact=True).click()
                expect(page.get_by_role('heading', name='耳机挂钩')).to_be_visible()
                expect(page.get_by_role('heading', name='桌面摆件')).to_have_count(0)
                page.goto(base + '/#/onboarding')
                page.get_by_role('heading', name='Sarah · 3D Printing Advisor', exact=True).wait_for()
                page.get_by_role('heading', name='Mike · Workflow Designer', exact=True).wait_for()
                assert page.get_by_role('button', name='Copy setup instructions').count() == 1
                page.get_by_role('button', name='Context/profile.md', exact=True).click()
                page.get_by_role('dialog').wait_for()
                assert 'Unable to load' not in page.get_by_role('dialog').inner_text()
                page.keyboard.press('Escape')
                page.screenshot(path=str(output / 'onboarding-desktop.png'), full_page=True, animations='disabled')
                page.goto(base + '/?project=' + project['id'])  # CLI bookmarks from earlier builds
                page.get_by_role('heading', name='Windows 中文工作流验收', exact=True).wait_for()
                expect(page.get_by_role('heading', name='Initial Requirements')).to_be_visible()
                assert '验证用途与尺寸记录' in page.locator('main').inner_text()
                page.screenshot(path=str(output / 'project-desktop.png'), full_page=True, animations='disabled')
                verify_project_deletion(page, base, workspace, disposable, project, output)
                page.goto(base + '/#/prepared')
                # An empty shelf has no Studio task and must not ask for desktop permissions.
                assert page.get_by_role('button', name='Enable PrintLab Sender', exact=True).count() == 0
                page.screenshot(path=str(output / 'prepared-desktop.png'), full_page=True, animations='disabled')
                page.set_viewport_size({'width': 390, 'height': 844})
                for route, title in [('overview', 'Overview'), ('prepared', 'Prepared Prints'),
                                     ('history', 'Print History'), ('favorites', 'Favorites'),
                                     ('shop', 'Shopping List'), ('library', 'Library'),
                                     ('device', 'Device & Materials')]:
                    page.goto(base + '/#/' + route)
                    expect(page.get_by_role('heading', level=1, name=title, exact=True)).to_be_visible()
                    assert page.evaluate('document.documentElement.scrollWidth <= window.innerWidth'), route
                page.goto(base + '/#/onboarding')
                page.get_by_role('heading', name='Setup & Team', exact=True).wait_for()
                assert page.evaluate('document.documentElement.scrollWidth <= window.innerWidth')
                page.screenshot(path=str(output / 'onboarding-mobile.png'), full_page=True, animations='disabled')
                page.goto(base + '/#/projects')
                page.get_by_role('heading', name='Projects', exact=True).wait_for()
                page.screenshot(path=str(output / 'projects-mobile.png'), full_page=True, animations='disabled')
                assert failures == [], failures
                page.get_by_role('button', name='Open navigation').click()
                button = page.get_by_role('button', name='User Guide')
                expect(button).to_be_visible()
                button.click()
                expect(page.get_by_role('dialog', name='User Guide')).to_be_visible()
                page.keyboard.press('Escape')
                expect(page.get_by_role('dialog')).to_have_count(0)
                expect(page.get_by_role('link', name='Codex Terminal')).to_have_count(0)
                verify_codex_terminal(browser, base, workspace, output)
                browser.close()
            result = {'ok': True, 'os': platform.platform(), 'python': sys.version, 'engine': engine,
                      'pages': checked, 'unicode_project': True, 'recovered_preview_images': 3, 'browser_errors': failures,
                      'project_create': 'saved in UI and verified on disk',
                      'codex_bridge': 'simulated login, draft, resize, navigation, language, theme, stop and resume',
                      'project_delete': 'cancelled, blocked while busy, confirmed, verified on disk and after reload',
                      'printing': 'synthetic data only'}
            (output / 'browser.json').write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding='utf-8')
            print(json.dumps(result, ensure_ascii=False))
        finally:
            process.terminate()
            process.wait(timeout=20)
            log.close()


if __name__ == '__main__':
    main()
    subprocess.run([sys.executable, str(ROOT / 'scripts/verify_prepared_browser.py')], check=True)
