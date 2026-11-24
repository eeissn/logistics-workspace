"""Browser acceptance of the marked practicum demo on a disposable loopback port."""
import argparse
from contextlib import closing
from pathlib import Path
import socket
import subprocess
import sys
from time import monotonic, sleep

import httpx
from playwright.sync_api import expect, sync_playwright
from demo.practicum import ACCOUNTS, checked_root


def run(directory):
    root = checked_root(directory)
    with socket.socket() as sock:
        sock.bind(('127.0.0.1',0))
        port = sock.getsockname()[1]
    origin = f'https://127.0.0.1:{port}'
    process = subprocess.Popen([sys.executable,'-m','demo.practicum','serve','--directory',str(root),'--port',str(port)])
    try:
        with httpx.Client(verify=False,trust_env=False,timeout=1) as client:
            deadline = monotonic()+20
            while True:
                try:
                    if client.get(origin+'/api/me').status_code == 401: break
                except httpx.TransportError: pass
                if process.poll() is not None or monotonic()>deadline: raise RuntimeError('Demo did not start')
                sleep(.2)
        with sync_playwright() as p:
            for engine,mobile in ((p.chromium,False),(p.webkit,True)):
                with closing(engine.launch()) as browser:
                    contexts=[]
                    try:
                        for index,(email,password) in enumerate(ACCOUNTS):
                            context=browser.new_context(ignore_https_errors=True,
                                viewport={'width':393,'height':852} if mobile else {'width':1440,'height':960},
                                **({'is_mobile':True,'has_touch':True} if mobile else {}))
                            contexts.append(context)
                            page=context.new_page();page.goto(origin,wait_until='domcontentloaded')
                            page.locator('#sign-in-form [name="email"]').fill(email)
                            page.locator('#sign-in-form [name="password"]').fill(password)
                            page.locator('#sign-in-form [type="submit"]').click()
                            expect(page.locator('#account-email')).to_have_text(email)
                            expect(page.locator('#sync-status')).to_have_text('Сохранено')
                            page.locator('[data-scope="history"]' if mobile else '#history-nav').click()
                            for layout in ('table','compact','kanban','split'):
                                page.locator('#layout').select_option(layout)
                                expect(page.locator('#table')).to_contain_text('DEMO-001')
                                assert page.evaluate('document.documentElement.scrollWidth<=innerWidth+1')
                            page.locator('#layout').select_option('table')
                            expect(page.locator('#table')).to_contain_text('Учебный заказчик '+'AB'[index]+'-1')
                            expect(page.locator('#table')).not_to_contain_text('Учебный заказчик '+'BA'[index]+'-1')
                            if index==0:
                                page.get_by_role('button',name='№ DEMO-001',exact=True).click()
                                cargo=page.locator('#editor-form [name="cargo"]');original=cargo.input_value()
                                cargo.fill('Учебная правка — проверка сохранения')
                                page.locator('#editor-form [type="submit"]').click()
                                expect(page.locator('#editor')).to_be_hidden()
                                page.reload(wait_until='domcontentloaded')
                                page.get_by_role('button',name='№ DEMO-001',exact=True).click()
                                expect(page.locator('#editor-form [name="cargo"]')).to_have_value('Учебная правка — проверка сохранения')
                                page.locator('#editor-form [name="cargo"]').fill(original)
                                page.locator('#editor-form [type="submit"]').click()
                                expect(page.locator('#editor')).to_be_hidden()
                                screenshots=root/'screenshots';screenshots.mkdir(exist_ok=True)
                                page.screenshot(path=screenshots/f'{engine.name}-{"mobile" if mobile else "desktop"}.png')
                            if mobile:
                                summary=page.locator('#workspace-menu > summary')
                                if not page.locator('#sign-out').is_visible():summary.click()
                            page.locator('#sign-out').click();expect(page.locator('#sign-in')).to_be_visible()
                        print(f'{engine.name}: both logins, 4 layouts, owner isolation, edit/reload/restore and logout PASS',flush=True)
                    finally:
                        for context in contexts: context.close()
    finally:
        process.terminate()
        try: process.wait(timeout=10)
        except subprocess.TimeoutExpired:
            process.kill();process.wait(timeout=5)


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--directory',required=True,type=Path)
    run(parser.parse_args().directory)
