"""Exercise selectable Sputnik palettes against a local synthetic preview only."""
import argparse
from contextlib import closing
from pathlib import Path
from urllib.parse import urlsplit
from playwright.sync_api import sync_playwright,expect
from demo.practicum import ACCOUNTS


def run(origin,folder):
 assert urlsplit(origin).hostname=='127.0.0.1' and urlsplit(origin).scheme=='https'
 names=['paper','stone','slate','graphite','indigo','sky','coral','amber','sage','crimson']
 with sync_playwright() as p:
  for engine,mobile in ((p.chromium,False),(p.webkit,True)):
   with closing(engine.launch()) as browser:
    context=browser.new_context(ignore_https_errors=True,reduced_motion='reduce',viewport={'width':393,'height':852} if mobile else {'width':1440,'height':960},**({'is_mobile':True,'has_touch':True} if mobile else {}))
    try:
     page=context.new_page();page.goto(origin,wait_until='domcontentloaded')
     page.locator('#sign-in-form [name="email"]').fill(ACCOUNTS[0][0]);page.locator('#sign-in-form [name="password"]').fill(ACCOUNTS[0][1]);page.locator('#sign-in-form [type="submit"]').click()
     expect(page.locator('#sync-status')).to_have_text('Сохранено')
     page.locator('#layout').select_option('compact')
     if mobile:page.locator('#workspace-menu > summary').click()
     page.locator('#settings').click()
     expect(page.locator('#theme-preview button')).to_have_count(10)
     expect(page.locator('#sputnik-palette option')).to_have_count(10)
     for name in names:
      page.locator('#sputnik-palette').select_option(name)
      expect(page.locator('html')).to_have_attribute('data-theme','sputnik')
      expect(page.locator('html')).to_have_attribute('data-sputnik-palette',name)
      expect(page.locator('#layout')).to_have_value('compact')
      assert page.evaluate('document.documentElement.scrollWidth<=innerWidth+1')
      if name in ('graphite','coral'):
       folder.mkdir(parents=True,exist_ok=True);page.screenshot(path=folder/f'{engine.name}-{name}.png')
     page.locator('[data-palette="sky"]').click()
     expect(page.locator('#sputnik-palette')).to_have_value('sky')
     page.reload(wait_until='domcontentloaded')
     expect(page.locator('html')).to_have_attribute('data-sputnik-palette','sky')
     expect(page.locator('#layout')).to_have_value('compact')
     print(f'{engine.name}: ten palettes, swatches/dropdown, reload persistence and unchanged layout PASS',flush=True)
    finally:context.close()

if __name__=='__main__':
 parser=argparse.ArgumentParser();parser.add_argument('--origin',default='https://127.0.0.1:8445');parser.add_argument('--screenshots',type=Path,required=True)
 args=parser.parse_args();run(args.origin,args.screenshots)
