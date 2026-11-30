"""New palette, persistent-cookie and monthly clipboard acceptance on synthetic HTTPS."""
from contextlib import closing
import os
from pathlib import Path
from playwright.sync_api import expect
from backend.test_app import order


def run(engine,origin,mobile=False,*,password):
    with closing(engine.launch()) as browser:
        context=browser.new_context(ignore_https_errors=True,viewport={'width':393,'height':852} if mobile else {'width':1440,'height':960},**({'is_mobile':True,'has_touch':True} if mobile else {}))
        try:
            page=context.new_page();page.goto(origin,wait_until='domcontentloaded')
            page.locator('#sign-in-form [name="email"]').fill('first@example.test')
            page.locator('#sign-in-form [name="password"]').fill(password)
            page.locator('#sign-in-form [name="remember"]').check()
            page.locator('#sign-in-form [type="submit"]').click()
            expect(page.locator('#sync-status')).to_have_text('Сохранено')
            cookies=context.cookies();assert any(c['name']=='__Host-logistics' and c['expires']>__import__('time').time()+29*86400 for c in cookies)
            headers={'Origin':origin,'X-CSRF-Token':context.request.get(origin+'/api/me').json()['csrf']}
            revision=context.request.get(origin+'/api/records',headers=headers).json()['revision']
            rows=[]
            for number,date,value in [('00021','2026-11-01',0),('41002','2026-11-02',-120.5),('41003','2026-11-03',None),('OCT','2026-10-01',50)]:
                value_order=order(number);value_order.update(date=date,ledgerMargin=value)
                if value is None:value_order['customerAmount']=None;value_order['carrierAmount']=None
                rows.append(value_order)
            assert context.request.put(origin+'/api/records',headers=headers,data={'revision':revision,'orders':rows}).status==200
            state=context.storage_state()
            # Reload the persisted browser cookies into a new browser context.
            restored=browser.new_context(ignore_https_errors=True,storage_state=state)
            assert restored.request.get(origin+'/api/me').status==200
            restored.close()
            page.reload(wait_until='domcontentloaded');expect(page.locator('#sync-status')).to_have_text('Сохранено')
            assert page.evaluate("getComputedStyle(document.documentElement).getPropertyValue('--canvas').trim().toLowerCase()")=='#f3f1ec'
            folder=os.getenv('WORKSPACE_SMOKE_SCREENSHOTS')
            if folder:
                Path(folder).mkdir(parents=True,exist_ok=True);page.screenshot(path=Path(folder)/f'palette-{engine.name}.png')
            if mobile: page.locator('#workspace-menu > summary').click()
            page.locator('#report').click()
            page.locator('#report-month').fill('2026-11')
            expected="'00021\t0,00\r\n'41002\t-120,50\r\n'41003\t"
            # Textareas normalize CRLF to LF, clipboard preserves aligned TSV cells.
            expect(page.locator('#report-copy-text')).to_have_value(expected.replace('\r\n','\n'))
            page.evaluate("Object.defineProperty(navigator,'clipboard',{configurable:true,value:{writeText:async text=>{window.copiedMargin=text}}})")
            page.locator('#report-copy').click();expect(page.locator('#report-copy-status')).to_contain_text('Скопировано')
            assert page.evaluate('window.copiedMargin')==expected.replace('\r\n','\n')
            page.evaluate("() => { navigator.clipboard.writeText=async()=>{throw Error('denied')}; }")
            page.locator('#report-copy').click();expect(page.locator('#report-copy-status')).to_contain_text('вручную')
            if folder:page.screenshot(path=Path(folder)/f'margin-copy-{engine.name}.png')
            page.locator('#report-month').fill('2026-09');expect(page.locator('#report-copy')).to_be_disabled()
            print(f'{engine.name}: palette, 30-day cookie/browser restore, TSV alignment, copy success/fallback/empty passed',flush=True)
        finally:context.close()
