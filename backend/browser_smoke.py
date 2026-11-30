"""Run a release smoke test against the built frontend and a disposable API."""

from contextlib import closing
from html import escape
from io import BytesIO
import os
from pathlib import Path
import re
import socket
import subprocess
import sys
from tempfile import TemporaryDirectory
from time import monotonic, sleep
from zipfile import ZIP_DEFLATED, ZipFile

import httpx
from fastapi.staticfiles import StaticFiles
from playwright.sync_api import expect, sync_playwright
import uvicorn

from backend.app import add_user, create_app


PASSWORD = "synthetic-browser-test-password"


def serve(root, port):
    database = root / "workspace.sqlite3"
    received = set()

    def sheet_preview(email, row):
        actor = {"first@example.test": "Герман", "second@example.test": "Марина"}[email]
        if row is None:
            return {"actor": actor}
        key = (email, tuple(sorted(row.items())))
        duplicate = key in received
        received.add(key)
        return {"actor": actor, "duplicate": duplicate}

    app = create_app(database, f"https://127.0.0.1:{port}", sheet_preview)
    for user in ("first", "second"):
        add_user(database, f"{user}@example.test", PASSWORD)
    app.mount("/", StaticFiles(directory="dist", html=True))
    uvicorn.run(
        app, host="127.0.0.1", port=port, access_log=False,
        ssl_certfile=str(root / "test.crt"), ssl_keyfile=str(root / "test.key"),
    )


def sign_in(page, user):
    page.locator('#sign-in-form [name="email"]').fill(f"{user}@example.test")
    page.locator('#sign-in-form [name="password"]').fill(PASSWORD)
    page.locator('#sign-in-form [type="submit"]').click()
    expect(page.locator("#account-email")).to_have_text(f"{user}@example.test")
    expect(page.locator("#sync-status")).to_have_text("Сохранено")


def create_order(page, number):
    page.locator("#new").click()
    page.locator('#editor-form [name="number"]').fill(number)
    page.locator('#editor-form [name="customer"]').fill("Synthetic shipper")
    page.locator('#editor-form [type="submit"]').click()
    expect(page.locator("#editor")).to_be_hidden()
    expect(page.locator("#table")).to_contain_text(number)


def calculators(page, mobile):
    click_workspace_action(page, "#calculator", mobile)
    dialog = page.locator("#calculator-dialog")
    dialog.locator('[name="income"]').fill("90000")
    dialog.locator('[name="cost"]').fill("65000")
    expect(dialog.locator('[data-margin="grossMargin"]')).to_have_text(re.compile(r"25\s*000"))
    dialog.get_by_text("Сумма с НДС", exact=True).click()
    dialog.locator('[name="base"]').fill("35000")
    expect(dialog.locator('[data-vat="22"]')).to_have_text(re.compile(r"43\s*000"))
    dialog.locator("[data-close]").click()
    click_workspace_action(page, "#cargo-open", mobile)
    cargo = page.locator("#cargo-dialog")
    expect(cargo.locator("#vol")).not_to_have_text("0")
    cargo.locator("#add").click()
    cargo.locator("#auto").click()
    expect(cargo.locator("#autoinfo")).not_to_have_text("")
    expect(cargo.locator("#pdf")).to_be_enabled()
    cargo.locator("[data-close]").click()


def updates_history(page, mobile):
    click_workspace_action(page, "#settings", mobile)
    expect(page.locator("#settings-dialog")).to_be_visible()
    page.locator('[data-settings-section="updates"]').click()
    page.locator("#updates-open").click()
    dialog = page.locator("#updates-dialog")
    expect(dialog).to_be_visible()
    expect(dialog.locator(".updates-group")).to_have_count(12)
    expect(dialog.locator(".updates-entry h4")).to_have_count(73)
    expect(dialog.locator(".updates-entry p")).to_have_count(73)
    expect(dialog.locator(".updates-group").first).to_contain_text("Личные виды на всех устройствах")
    expect(dialog).to_contain_text("19 ноября 2026")
    expect(dialog).to_contain_text("16 сентября 2026")
    expect(dialog).to_contain_text("16 ноября 2026")
    expect(dialog).to_contain_text("17 ноября 2026")
    expect(dialog).to_contain_text("18 ноября 2026")
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth + 1")
    if mobile:
        bounds = dialog.bounding_box()
        assert bounds["x"] >= -1
        assert bounds["x"] + bounds["width"] <= 394
    dialog.locator("[data-close]").click()


def ledger_export(page, mobile):
    click_workspace_action(page, "#ledger-export", mobile)
    dialog = page.locator("#export-dialog")
    expect(dialog).to_be_visible()
    expect(dialog.locator('[name="money"]')).not_to_be_checked()
    with page.expect_download() as download:
        dialog.get_by_role("button", name="Скачать XLSX").click()
    with ZipFile(download.value.path()) as workbook:
        sheet = workbook.read("xl/worksheets/sheet1.xml").decode()
        assert "Synthetic shipper" not in sheet
        assert "<f>" not in sheet
    screenshots = os.environ.get("WORKSPACE_SMOKE_SCREENSHOTS")
    if screenshots:
        page.screenshot(animations="disabled", path=Path(screenshots) / f"{'mobile' if mobile else 'desktop'}-export.png")
    dialog.locator("[data-close]").click()

def mobile_long_order(page):
    number = "SPUTNIK-2026-REGIONAL-123456789012345678"
    route = "Санкт-Петербург, логистический парк Шушары → Нижний Новгород, распределительный терминал"
    company = "ООО «Северо-Западная транспортно-экспедиционная компания»"
    page.locator("#new").click()
    editor = page.locator("#editor")
    for field, value in (("number", number), ("route", route), ("customer", company), ("carrier", company)):
        editor.locator(f'[name="{field}"]').fill(value)
    editor.locator('[type="submit"]').click()
    expect(editor).to_be_hidden()
    for view in ("table", "compact", "kanban", "split"):
        page.locator("#layout").select_option(view)
        registry = page.locator("#table")
        expect(registry).to_contain_text(route)
        metrics = registry.locator(".finance-summary").first
        expect(metrics).to_contain_text("Заказчик:")
        expect(metrics).to_contain_text("Перевозчик:")
        expect(metrics).to_contain_text("Маржа:")
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth + 1")
        # Every display mode must fit the visual viewport, not just root scrollWidth.
        dimensions = page.evaluate("""() => {
            const viewport = document.documentElement.clientWidth;
            const selectors = [
                'main', '.registry-command', '.registry-tools', '#table',
                '#table .order', '#table .order-summary', '#table .split-detail'
            ];
            return {viewport, elements: selectors.flatMap(selector =>
                [...document.querySelectorAll(selector)].filter(el => el.getClientRects().length)
                    .map(el => { const r = el.getBoundingClientRect();
                        return {selector, left:r.left, right:r.right, width:r.width}; })
            )};
        }""")
        assert all(item["left"] >= -1 and item["right"] <= dimensions["viewport"] + 1
                   for item in dimensions["elements"]), dimensions
        if view == "table":
            cards = page.locator("#table .order-table .order")
            expect(cards.first).to_be_visible()
            route_bounds = cards.first.locator(".destination").bounding_box()
            assert route_bounds["width"] >= 150, route_bounds
            grid = cards.first.evaluate("""node => getComputedStyle(node).gridTemplateColumns
                .split(' ').map(parseFloat)""")
            assert len(grid) == 2 and grid[0] >= 150, grid
    # Cover narrow and wide iPhone CSS viewports, not just the iPhone 13 default.
    for width in (320, 375, 393, 430):
        page.set_viewport_size({"width": width, "height": 852})
        for view in ("table", "split", "compact", "kanban"):
            page.locator("#layout").select_option(view)
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth + 1"), (width, view)
            assert page.evaluate("""() => {
                const limit = document.documentElement.clientWidth + 1;
                const selectors = ['main', '.registry-tools', '#table',
                    '#table .order', '#table .order-summary'];
                return selectors.every(q => [...document.querySelectorAll(q)]
                    .filter(n => n.getClientRects().length)
                    .every(n => { const r = n.getBoundingClientRect();
                        return r.left >= -1 && r.right <= limit; }));
            }"""), (width, view)
            if view == "table":
                card = page.locator("#table .order-table .order").first
                route_rect = card.locator(".destination").bounding_box()
                assert route_rect["width"] >= 150, (width, route_rect)
    page.set_viewport_size({"width": 393, "height": 852})
    page.locator("#layout").select_option("split")
    page.locator("#table .order-summary").filter(has_text=number).click()
    details = page.locator("#table .split-detail")
    expect(page.locator("#table [aria-expanded=true].order-summary")).to_contain_text(number)
    expect(details).to_contain_text(company)
    expect(page.locator("#table [aria-expanded=true].order-summary")).to_contain_text(route)
    assert route not in details.inner_text()
    page.locator("#table [aria-expanded=true].order-summary").click()
    page.locator("#layout").select_option("table")


def sheet_preview(page, actor, number):
    if os.environ.get("WORKSPACE_TEST_SHEET") != "1":
        return
    page.locator("#new").click()
    page.locator("#sheet-open").click()
    dialog = page.locator("#sheet-dialog")
    expect(dialog.locator("#sheet-actor")).to_have_value(actor)
    text = f"Заявка {number}, перевозка оборудования, 35000 рублей, обратились 13 ноября 2026, обещали 18 ноября 2026"
    dialog.locator("#sheet-paste").fill(text)
    dialog.locator("#sheet-parse").click()
    expect(dialog.locator('[name="requested"]')).to_have_value("2026-11-13")
    dialog.locator("[type=submit]").click()
    expect(dialog.locator("#sheet-status")).to_have_text("Тестовая строка принята.")
    page.reload()
    page.locator("#new").click()
    page.locator("#sheet-open").click()
    dialog.locator("#sheet-paste").fill(text)
    dialog.locator("#sheet-parse").click()
    dialog.locator("[type=submit]").click()
    expect(dialog.locator("#sheet-status")).to_have_text("Эта строка уже принята тестовым получателем.")
    dialog.locator("[data-close]").click()
    page.locator("#editor .dialog-head [data-close]").click()


def import_fixtures(chromium, number):
    with closing(chromium.launch()) as browser:
        page = browser.new_page()
        pdfs = []
        for index, (customer, carrier, amount) in enumerate(
            [("Заказчик Тест", "Экспедитор Тест", 90000), ("Экспедитор Тест", "Перевозчик Тест", 70000)]
        ):
            text = (
                f"Заявка № {number} от 09.11.2026\nЗаказчик: {customer}\n"
                f"Исполнитель: {carrier}\n"
                "ПОГРУЗКА: Тестовый склад\nДата и время: 12.11.2026 09:00\n"
                "ВЫГРУЗКА: Тестовый терминал\nДата и время: 13.11.2026 09:00\n"
                f"ОПЛАТА: {amount} руб без НДС"
            )
            page.set_content(f'<meta charset="utf-8"><pre>{escape(text)}</pre>')
            pdfs.append({"name": f"order-{index}.pdf", "mimeType": "application/pdf", "buffer": page.pdf()})

    headers = ("Дата", "Номер заявки", "Заказчик", "Перевозчик", "Направление",
               "Ставка с Заказчиком", "Ставка с Перевозчиком", "Маржа", "Загрузка",
               "Выгрузка", "Заказ-заявка", "ЭТРН")
    rows = [headers, ("2026-11-09", f"EXCEL-{number}", "Тестовый заказчик", "", "", "", "", "5000",
                      "11.11.2026 08:00", "13.11.2026 15:00")]
    xml_rows = []
    for index, row in enumerate(rows, 1):
        cells = "".join(f'<c r="{chr(65 + col)}{index}" t="inlineStr"><is><t>{escape(value)}</t></is></c>'
                        for col, value in enumerate(row))
        if index == 2:
            cells = cells.replace('r="B2"', 'r="B2" s="1"')
        xml_rows.append(f'<row r="{index}">{cells}</row>')
    main = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
    rel = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
    package_rel = "http://schemas.openxmlformats.org/package/2006/relationships"
    data = BytesIO()
    with ZipFile(data, "w", ZIP_DEFLATED) as xlsx:
        xlsx.writestr("[Content_Types].xml", '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Default Extension="xml" ContentType="application/xml"/><Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/><Override PartName="/xl/worksheets/sheet1.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/></Types>')
        xlsx.writestr("_rels/.rels", f'<Relationships xmlns="{package_rel}"><Relationship Id="rId1" Type="{rel}/officeDocument" Target="xl/workbook.xml"/></Relationships>')
        xlsx.writestr("xl/workbook.xml", f'<workbook xmlns="{main}" xmlns:r="{rel}"><sheets><sheet name="Ноябрь" sheetId="1" r:id="rId1"/></sheets></workbook>')
        xlsx.writestr("xl/_rels/workbook.xml.rels", f'<Relationships xmlns="{package_rel}"><Relationship Id="rId1" Type="{rel}/worksheet" Target="worksheets/sheet1.xml"/></Relationships>')
        xlsx.writestr("xl/worksheets/sheet1.xml", f'<worksheet xmlns="{main}"><sheetData>{"".join(xml_rows)}</sheetData></worksheet>')
        xlsx.writestr("xl/styles.xml", f'<styleSheet xmlns="{main}"><fills><fill/><fill><patternFill patternType="solid"><fgColor rgb="FFA2C4C9"/></patternFill></fill></fills><cellXfs><xf fillId="0"/><xf fillId="1"/></cellXfs></styleSheet>')
    return pdfs, {"name": "orders.xlsx", "mimeType": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", "buffer": data.getvalue()}


def click_workspace_action(page, button, mobile):
    menu = page.locator("#workspace-menu")
    if mobile and menu.get_attribute("open") is None:
        menu.locator(":scope > summary").click()
    page.locator(button).click()


def click_scope(page, scope, mobile=False):
    if mobile:
        page.locator(f'[data-scope="{scope}"]').click()
    else:
        page.locator("#active-nav" if scope == "active" else "#history-nav").click()


def click_registry_action(page, selector, mobile):
    if mobile and page.locator("#registry-more").get_attribute("open") is None:
        page.locator("#registry-more summary").click()
    page.locator(selector).click()


def set_trip_view(page, value):
    page.locator("#filters-open").click()
    page.locator("#filter-view").select_option(value)
    page.locator("#filters-dialog [data-close]").click()


def order_lifecycle(page, chromium, number, order_a, report_total, mobile):
    pdfs, workbook = import_fixtures(chromium, number)
    click_registry_action(page, "#import", mobile)
    page.locator("#customer-pdf").set_input_files(pdfs[0])
    page.locator("#carrier-pdf").set_input_files(pdfs[1])
    page.locator('#import-form [type="submit"]').click()
    expect(page.locator("#review-dialog")).to_be_visible()
    expect(page.locator("#review-title")).to_contain_text(str(number))
    expect(page.locator("#review-existing")).to_be_hidden()
    expect(page.locator("#review-save")).to_have_text("Сохранить заявку")
    page.locator("#review-save").click()
    expect(page.locator("#review-dialog")).to_be_hidden()

    # The same editor on desktop and iPhone can override margin without changing rates.
    margin_row = page.locator("#table .order").filter(
        has=page.get_by_role("button", name=f"№ {number}", exact=True))
    margin_row.get_by_role("button", name=f"№ {number}", exact=True).click()
    editor = page.locator("#editor")
    expect(editor).to_be_visible()
    manual_margin = editor.locator('[name="ledgerMargin"]')
    expect(manual_margin).to_have_value("")
    original_rate = editor.locator('[name="customerAmount"]').input_value()
    manual_margin.fill("12345.67")
    expect(editor.locator("#margin-detail")).to_contain_text("Маржа по заявке · вручную")
    editor.locator('[type="submit"]').click()
    expect(editor).to_be_hidden()
    page.reload()
    margin_row = page.locator("#table .order").filter(
        has=page.get_by_role("button", name=f"№ {number}", exact=True))
    margin_row.get_by_role("button", name=f"№ {number}", exact=True).click()
    expect(manual_margin).to_have_value("12345.67")
    expect(editor.locator('[name="customerAmount"]')).to_have_value(original_rate)
    manual_margin.fill("")
    editor.locator('[type="submit"]').click()
    expect(editor).to_be_hidden()
    margin_row = page.locator("#table .order").filter(
        has=page.get_by_role("button", name=f"№ {number}", exact=True))
    margin_row.get_by_role("button", name=f"№ {number}", exact=True).click()
    expect(manual_margin).to_have_value("")
    editor.locator("[data-close]").first.click()

    # Re-importing an existing order must announce an update, not create a duplicate.
    click_registry_action(page, "#import", mobile)
    page.locator("#customer-pdf").set_input_files(pdfs[0])
    page.locator("#carrier-pdf").set_input_files(pdfs[1])
    page.locator('#import-form [type="submit"]').click()
    expect(page.locator("#review-existing")).to_be_visible()
    expect(page.locator("#review-existing")).to_contain_text("уже существует")
    expect(page.locator("#review-existing")).to_contain_text("не будет создана")
    expect(page.locator("#review-save")).to_have_text("Обновить заявку")
    page.locator("#review-dialog [data-close]").click()
    expect(page.locator("#review-dialog")).to_be_hidden()

    click_workspace_action(page, "#ledger", mobile)
    page.locator("#ledger-file").set_input_files(workbook)
    page.locator('#ledger-form [type="submit"]').click()
    expect(page.locator("#ledger-preview")).to_contain_text("К импорту: 1")
    expect(page.locator("#ledger-preview .ledger-example-preview summary")).to_contain_text("Пример распознанных заявок")
    expect(page.locator("#ledger-preview .ledger-example-preview")).to_contain_text(f"EXCEL-{number}")
    expect(page.locator("#ledger-preview")).to_contain_text("Выгрузился (1)")
    page.locator('#ledger-form [type="submit"]').click()
    expect(page.locator("#ledger-dialog")).to_be_hidden()
    click_scope(page, "history", mobile)
    page.locator("#history-month").select_option("all")
    excel_row = page.locator("#table .order").filter(has_text=f"EXCEL-{number}")
    expect(excel_row.locator(".trip-status")).to_have_value("unloaded")
    excel_row.locator(".trip-status").select_option("new")
    expect(page.locator("#notice")).to_have_text("Статус рейса сохранён.")
    expect(page.locator("#table")).to_contain_text(f"EXCEL-{number}")
    click_scope(page, "active", mobile)

    registry_views(page, number, order_a, mobile)

    row = page.locator("#table .order").filter(has=page.get_by_role("button", name=f"№ {number}", exact=True))
    row.locator(".etrn-link").click()
    dialog = page.locator("#etrn-dialog")
    required = dialog.get_by_role("checkbox", name="Требуется ЭТРН")
    required.uncheck()
    expect(dialog.locator("#etrn-status")).to_have_text("Не требуется")
    expect(dialog.locator("#etrn-fields")).to_be_hidden()
    required.check()
    expect(dialog.locator(".etrn-stages strong")).to_have_text(
        ["Создана заказ-заявка", "Создана ЭТРН", "Подписана всеми"])
    dialog.locator('[name="etrnNumber"]').fill(f"ETRN-{number}")
    for name in ("orderForm", "created", "allSigned"):
        dialog.locator(f'[name="{name}"]').check()
    expect(dialog.locator("#etrn-status")).to_have_text("Подписана")
    dialog.get_by_role("button", name="Отмена").click()
    row.locator(".etrn-link").click()
    expect(dialog.locator('[name="etrnNumber"]')).not_to_have_value(f"ETRN-{number}")
    # Owner regression: preparing an agreement must change the ETRN badge immediately
    # and the stage must survive a complete authenticated page reload.
    required.check()
    dialog.locator('[name="orderForm"]').check()
    expect(dialog.locator("#etrn-status")).to_have_text("Заказ-заявка создана")
    page.locator("#etrn-save").click()
    expect(row.locator(".etrn-link")).to_have_text("Заказ-заявка создана")
    page.reload()
    expect(row.locator(".etrn-link")).to_have_text("Заказ-заявка создана")
    row.locator(".etrn-link").click()
    expect(dialog.locator('[name="orderForm"]')).to_be_checked()
    dialog.locator('[name="manualComplete"]').check()
    page.locator("#etrn-save").click()
    expect(page.locator("#etrn-dialog")).to_be_hidden()
    expect(row.locator(".etrn-link")).to_have_text("Закрыта вручную")
    active_before_unload = int(page.locator("#active-count").inner_text())
    page.locator("#notice").evaluate("(node) => node.textContent = ''")
    row.locator(".trip-status").select_option("unloaded")
    # Wait for the trip PUT to finish before opening the document editor:
    # otherwise the ETRN PATCH may carry an old updatedAt and return 409.
    expect(page.locator("#notice")).to_have_text("Статус рейса сохранён.")
    # An unloaded trip explicitly closed by the operator (no ETRN) is
    # finished and must leave Active, while still visible in History.
    expect(page.locator("#active-count")).to_have_text(str(active_before_unload - 1))
    expect(row).to_have_count(0)
    click_scope(page, "history", mobile)
    page.locator("#history-month").select_option("all")
    row = page.locator("#table .order").filter(
        has=page.get_by_role("button", name=f"№ {number}", exact=True))
    expect(row.locator(".etrn-link")).to_have_text("Закрыта вручную")
    row.locator(".etrn-link").click()
    dialog.locator('[name="manualComplete"]').uncheck()
    page.locator("#etrn-save").click()
    expect(dialog).to_be_hidden()
    # Reopening a required but still unsigned ETRN brings the unloaded
    # trip back to Active rather than hiding a pending signature.
    expect(page.locator("#active-count")).to_have_text(str(active_before_unload))
    click_scope(page, "active", mobile)
    row = page.locator("#table .order").filter(
        has=page.get_by_role("button", name=f"№ {number}", exact=True))
    expect(row.locator(".etrn-link")).to_have_text("Заказ-заявка создана")
    row.locator(".etrn-link").click()
    dialog.locator('[name="orderForm"]').check()
    dialog.locator('[name="created"]').check()
    dialog.locator('[name="allSigned"]').check()
    dialog.locator('[name="etrnNumber"]').fill(f"ETRN-{number}")
    expect(dialog.locator("#etrn-status")).to_have_text("Подписана")
    page.locator("#etrn-save").click()
    expect(dialog).to_be_hidden()
    expect(page.locator("#active-count")).to_have_text(str(active_before_unload - 1))
    expect(page.locator("#table")).not_to_contain_text(f"№ {number}")
    click_scope(page, "history", mobile)
    page.locator("#history-month").select_option("all")
    expect(page.locator("#table")).to_contain_text(str(number))
    archived_row = page.locator("#table .order").filter(
        has=page.get_by_role("button", name=f"№ {number}", exact=True))
    archived_row.locator(".trip-status").select_option("loaded")
    click_scope(page, "active", mobile)
    reopened = page.locator("#table .order").filter(
        has=page.get_by_role("button", name=f"№ {number}", exact=True))
    expect(reopened).to_be_visible()
    reopened.locator(".trip-status").select_option("unloaded")
    expect(reopened).to_have_count(0)

    click_workspace_action(page, "#report", mobile)
    page.locator("#report-month").fill("2026-11")
    expect(page.locator("#report-preview h3")).to_have_text(re.compile(report_total))
    page.locator("#report-dialog [data-close]").click()


def registry_views(page, number, order_a, mobile):
    layout = page.locator("#layout")
    registry = page.locator("#table")
    search = page.locator("#search")
    settings = page.locator("#settings-dialog")
    order = f"№ {number}"
    excel = f"№ EXCEL-{number}"
    undated = f"№ {order_a}"
    sort = page.locator("#sort")
    direction = page.locator("#sort-direction")
    fixture_numbers = re.compile(r"^(?:" + "|".join(map(re.escape, (order, excel, undated))) + r")$")
    marker = {
        "table": ".order-table", "compact": ".compact-list",
        "kanban": ".kanban", "split": ".split-view",
    }

    def theme(value):
        click_workspace_action(page, "#settings", mobile)
        expect(settings.locator("#settings-account")).to_have_text("first@example.test")
        legacy = settings.locator('#theme').locator('xpath=ancestor::details[1]')
        if legacy.get_attribute('open') is None:
            legacy.locator(':scope > summary').click()
        settings.locator("#theme").select_option(value)
        expect(page.locator("html")).to_have_attribute("data-theme", value)
        if value == "sand":
            expect(settings.locator("#violet-palette")).to_be_hidden()
            expect(page.locator("html")).to_have_css("background-color", "rgb(255, 255, 255)")
        settings.locator("[data-close]").click()

    expect(page.locator("html")).to_have_attribute("data-theme", "sputnik")
    expect(layout).to_have_value("table")
    expect(sort).to_have_value("date")
    expect(direction).to_have_text("↓")
    sort.select_option("delivery")
    expect(sort).to_have_value("delivery")
    expect(registry.locator(".order-link").filter(has_text=fixture_numbers)).to_have_text([order, excel, undated])
    expect(page.locator('#table [data-sort="delivery"]')).to_have_attribute("aria-current", "true")
    if mobile:
        page.locator("#sort").select_option("pickup")
    else:
        page.locator('#table [data-sort="pickup"]').click()
    expect(page.locator("#sort")).to_have_value("pickup")
    row_without_contacts = registry.locator(".order").filter(has=page.get_by_text(undated, exact=True))
    expect(row_without_contacts.get_by_text("Нет контактов")).to_have_count(1)
    expect(row_without_contacts.locator(".row-contacts")).to_have_count(0)
    expect(layout.locator("option")).to_have_count(4)
    expect(page.get_by_role("group", name="Виды реестра")).to_have_count(0)

    theme("violet")
    click_workspace_action(page, "#settings", mobile)
    palette = settings.locator("#violet-palette")
    expect(palette.locator("option")).to_have_count(7)
    root = page.locator("html")
    original = root.evaluate("(element) => getComputedStyle(element).backgroundColor")
    palette.select_option("blue")
    expect(root).to_have_attribute("data-violet-palette", "blue")
    assert root.evaluate("(element) => getComputedStyle(element).backgroundColor") != original
    settings.locator("#status-palette summary").click()
    settings.locator("#status-color-signed").fill("#ee9911")
    settings.locator("[data-close]").click()
    page.reload()
    expect(registry).to_contain_text(order)
    expect(root).to_have_attribute("data-violet-palette", "blue")
    assert root.evaluate("(root) => root.style.getPropertyValue('--status-signed')") == "#ee9911"

    expect(page.locator(".registry-tabs button")).to_have_count(2)
    set_trip_view(page, "not-unloaded")
    # Check the active-only view across themes
    for appearance in ("sputnik", "violet", "graphite", "sand"):
        theme(appearance)
        filters = page.get_by_role("button", name="Фильтры", exact=True)
        filters.click()
        if mobile and os.environ.get("WORKSPACE_SMOKE_SCREENSHOTS"):
            page.screenshot(animations="disabled", path=Path(os.environ["WORKSPACE_SMOKE_SCREENSHOTS"]) / f"{appearance}-mobile-filters.png")
        page.locator("#filter").select_option("pending")
        page.locator("#filters-dialog [data-close]").click()
        expect(page.locator("#filters-count")).to_have_text("1")
        expect(page.locator("#filters-count")).to_be_visible()
        expect(page.get_by_role("button", name="Фильтры: 1")).to_be_visible()
        page.locator("#filters-open").click()
        page.locator("#filter-view").select_option("loaded")
        page.locator("#filters-dialog [data-close]").click()
        expect(page.locator("#filters-count")).to_have_text("2")
        expect(page.locator("#active-filters")).to_have_text("Загрузились · ЭТРН требуют внимания")
        expect(registry).not_to_contain_text(order)
        set_trip_view(page, "not-unloaded")
        expect(page.locator("#filters-count")).to_have_text("1")
        expect(page.locator("#filter-view")).to_have_value("not-unloaded")

        period = page.locator("#period-open")
        click_registry_action(page, "#period-open", mobile)
        if mobile:
            assert page.locator("#period-form").evaluate("""form => {
                const [a,b] = Array.from(form.querySelectorAll('input')).map(e => e.getBoundingClientRect());
                const bounds = form.getBoundingClientRect();
                return a.right <= bounds.right && b.right <= bounds.right && a.bottom <= b.top;
            }""")
            if os.environ.get("WORKSPACE_SMOKE_SCREENSHOTS"):
                page.screenshot(animations="disabled", path=Path(os.environ["WORKSPACE_SMOKE_SCREENSHOTS"]) / "mobile-period.png")
        page.locator("#period-from").fill("2026-11-09")
        page.locator("#period-to").fill("2026-11-13")
        page.get_by_role("button", name="Применить").click()
        expect(period).to_have_text("09.11–13.11")
        expect(period).to_have_attribute("aria-label", "Период: 2026-11-09 — 2026-11-13")
        if mobile:
            assert page.evaluate("""() => ['#search', '#filters-open', '#registry-more summary', '#new'].every(selector => {
                const rect = document.querySelector(selector).getBoundingClientRect();
                return rect.left >= 0 && rect.right <= innerWidth && rect.height >= 44;
            })""")
        click_registry_action(page, "#period-open", mobile)
        page.locator("#period-reset").click()
        expect(period).to_have_text("Период")
        page.locator("#filters-open").click()
        page.locator("#filter").select_option("")
        page.locator("#filters-dialog [data-close]").click()
        expect(page.locator("#filters-count")).to_be_hidden()
        screenshot_folder = os.environ.get("WORKSPACE_SMOKE_SCREENSHOTS")
        if screenshot_folder:
            picture = Path(screenshot_folder)
            picture.mkdir(parents=True, exist_ok=True)
            profile = "mobile" if mobile else "desktop"
        for view, selector in marker.items():
            layout.select_option(view)
            expect(registry.locator(selector)).to_be_visible()
            expect(registry).to_contain_text(order)
            expect(registry).to_contain_text("EXCEL-")
            # All three fixture orders share a trip stage, so this also checks ordering inside a kanban column.
            numbers = registry.locator(".order-link" if view == "table" else ".order-summary > strong")
            numbers = numbers.filter(has_text=fixture_numbers)
            for column, ascending in (("delivery", [order, excel]), ("pickup", [excel, order])):
                sort.select_option(column)
                expect(numbers).to_have_text([*ascending, undated])
                direction.click()
                expect(numbers).to_have_text([*reversed(ascending), undated])
            search.fill("no such synthetic order")
            expect(registry).to_contain_text("Заявки не найдены")
            search.clear()
            assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")
            if screenshot_folder:
                page.screenshot(animations="disabled", path=picture / f"{appearance}-{profile}-{view}.png")
            if view == "split":
                entry = registry.locator(".order-summary").filter(has_text=order).first
                entry.click()
                panel = registry.locator(".split-detail")
                expect(panel).to_be_visible()
                if mobile:
                    expect(panel.locator("h2, .trip-overview-route")).to_have_count(0)
                else:
                    expect(panel.locator("h2")).to_have_text(f"Заявка {order}")
                    expect(panel.locator(".trip-overview-route")).to_be_visible()
                expect(panel.locator(".trip-progress li")).to_have_count(4)
                expect(panel.locator(".trip-progress [aria-current=step]")).to_have_count(1)
                expect(panel.locator(".split-points li")).to_have_count(2)
                expect(panel.locator(":scope > .etrn-link")).to_be_visible()
                assert panel.locator(".split-windows").evaluate(
                    "element => element.nextElementSibling.querySelector('dt').textContent === 'Заказчик'"
                )
                if screenshot_folder:
                    panel.scroll_into_view_if_needed()
                    page.screenshot(animations="disabled", path=picture / f"{appearance}-{profile}-details.png")
                panel.get_by_role("button", name="Открыть заявку").click()
                expect(page.locator("#editor")).to_be_visible()
                if mobile and screenshot_folder:
                    page.screenshot(animations="disabled", path=picture / f"{appearance}-mobile-editor.png")
                page.locator("#editor .dialog-head [data-close]").click()
                if mobile:
                    expect(registry.locator(".split-list")).to_be_visible()
                    expect(registry.locator(".split-list li .split-detail")).to_be_visible()
                    entry.click()
                    expect(panel).to_have_count(0)
                    expect(registry.locator(".split-list")).to_be_visible()

    click_workspace_action(page, "#settings", mobile)
    settings.locator("#accent-color").fill("#226650")
    expect(page.locator("html")).to_have_attribute("style", re.compile("--custom-accent: #226650"))
    settings.locator('[data-settings-section="registry"]').click()
    settings.locator("#settings-layout").select_option("kanban")
    settings.locator("[data-close]").click()
    expect(layout).to_have_value("kanban")
    page.reload()
    expect(layout).to_have_value("kanban")
    expect(page.locator("html")).to_have_attribute("data-theme", "sand")
    expect(page.locator("html")).to_have_attribute("style", re.compile("--custom-accent: #226650"))
    expect(registry).to_contain_text(order)
    set_trip_view(page, "not-unloaded")

    card = registry.locator(".kanban-card").filter(has_text=f"№ EXCEL-{number}")
    trip = card.locator(".trip-status")
    original = trip.input_value()
    page.once("dialog", lambda dialog: dialog.dismiss())
    trip.select_option("unloaded")
    expect(trip).to_have_value(original)

    def conflict(route):
        if route.request.method == "PUT":
            route.fulfill(status=409)
        else:
            route.continue_()

    page.route("**/api/records", conflict)
    page.once("dialog", lambda dialog: dialog.accept())
    trip.select_option("unloaded")
    expect(page.locator("#notice")).to_contain_text("другом устройстве")
    expect(page.locator("#sync-status")).to_have_text("Ошибка сохранения")
    expect(trip).to_have_value(original)
    page.unroute("**/api/records", conflict)

    page.once("dialog", lambda dialog: dialog.accept())
    trip.select_option("unloaded")
    expect(page.locator("#notice")).to_have_text("Статус рейса сохранён.")
    expect(page.locator("#sync-status")).to_have_text("Сохранено")
    # Pending ETRN stays in active registry once the trip-only view filter is cleared.
    expect(card).to_have_count(0)
    set_trip_view(page, "all")
    expect(card).to_have_count(1)
    click_scope(page, "history", mobile)
    page.locator("#history-month").select_option("all")
    expect(card.locator(".trip-status")).to_have_value("unloaded")
    expect(card.locator(".etrn-link")).to_have_text("К созданию")
    page.once("dialog", lambda dialog: dialog.accept())
    card.locator(".trip-status").select_option(original)
    expect(card.locator(".trip-status")).to_have_value(original)
    expect(page.locator("#notice")).to_have_text("Статус рейса сохранён.")
    click_scope(page, "active", mobile)
    layout.select_option("table")
    theme("violet")
    assert page.locator("html").evaluate("(root) => root.style.getPropertyValue('--custom-accent')") == ""
    theme("sand")
    click_workspace_action(page, "#settings", mobile)
    settings.locator("#reset-accent").click()
    expect(settings.locator("#accent-color")).to_have_value("#252525")
    settings.locator("[data-close]").click()
    theme("violet")
    layout.select_option("table")


def contacts_viewport(page, number):
    prefix = f"CONTACT-{number}-"
    page.evaluate("""async prefix => {
        const {csrf} = await (await fetch('/api/me')).json();
        const headers = {'X-CSRF-Token': csrf, 'Content-Type': 'application/json'};
        const {revision, orders} = await (await fetch('/api/records', {headers})).json();
        const fixtures = Array.from({length: 34}, (_, index) => ({
            number: prefix + String(index + 1).padStart(2, '0'),
            date: '2026-11-10', points: [], differences: [], trip: {}, payment: {}, etrn: {},
            contacts: [{role: 'Водитель', values: ['Учебный водитель +70000000001']}],
        }));
        const response = await fetch('/api/records', {
            method: 'PUT', headers, body: JSON.stringify({revision, orders: [...orders, ...fixtures]}),
        });
        if (!response.ok) throw new Error('Could not prepare contact fixtures');
    }""", prefix)
    page.reload()
    page.locator("#search").fill(prefix)
    rows = page.locator("#table .order")
    expect(rows).to_have_count(34)
    panel = page.locator("#contact-popover")

    def check_placement(number, edge):
        row = rows.filter(has=page.get_by_role("button", name=f"№ {prefix}{number}", exact=True))
        trigger = row.locator(".row-contacts")
        trigger.evaluate("""(node, edge) => {
            node.scrollIntoView({block:'center'});
            const rect = node.getBoundingClientRect();
            const target = edge === 'top' ? 40 : window.innerHeight - 80;
            window.scrollBy(0, rect.top - target);
        }""", edge)
        trigger.click()
        expect(panel).to_be_visible()
        expect(trigger).to_have_attribute("aria-expanded", "true")
        expect(panel.get_by_role("link")).to_have_attribute("href", "tel:+70000000001")
        popup, button = panel.bounding_box(), trigger.bounding_box()
        viewport = page.evaluate("""() => {
            const dock = document.getElementById('mobile-dock');
            const visible = dock && !dock.hidden && getComputedStyle(dock).display !== 'none';
            return {
                width:innerWidth, height:innerHeight,
                usableBottom:visible ? dock.getBoundingClientRect().top : innerHeight
            };
        }""")
        assert popup["x"] >= 0 and popup["x"] + popup["width"] <= viewport["width"] + 1
        assert popup["y"] >= 0 and popup["y"] + popup["height"] <= viewport["usableBottom"] + 1
        # Placement direction depends on available space after reserving the dock.
        # Check the direction only if the opposite side cannot hold the popup.
        below_room = viewport["usableBottom"] - (button["y"] + button["height"])
        above_room = button["y"]
        if below_room < popup["height"] + 8 and above_room >= popup["height"] + 8:
            assert popup["y"] + popup["height"] <= button["y"] + 2
        elif above_room < popup["height"] + 8 and below_room >= popup["height"] + 8:
            assert popup["y"] >= button["y"] + button["height"] - 2
        return trigger

    trigger = check_placement("20", "top")
    page.keyboard.press("Escape")
    expect(panel).to_be_hidden()
    expect(trigger).to_be_focused()
    trigger = check_placement("20", "top")
    driver = trigger.locator("..").get_by_role("button", name="Данные водителя")
    expect(panel.get_by_role("link")).to_be_focused()
    page.keyboard.press("Tab")
    expect(panel.get_by_role("button", name="Закрыть")).to_be_focused()
    page.keyboard.press("Tab")
    expect(panel).to_be_hidden()
    expect(driver).to_be_focused()

    trigger = check_placement("20", "top")
    page.keyboard.press("Shift+Tab")
    expect(panel).to_be_hidden()
    expect(trigger).to_be_focused()

    check_placement("02", "bottom")
    page.evaluate("window.scrollTo(0, 0)")
    expect(panel).to_be_hidden()
    page.locator("#search").clear()


def workspace_design(page, mobile):
    """Raycast-style commands, Linear feedback, Steep metrics and mobile dock."""
    expect(page.locator("#month-metrics .metric-chip")).to_have_count(3)
    expect(page.locator("#sync-quick")).to_be_visible()
    expect(page.locator("#sync-quick")).to_be_enabled()
    expect(page.locator('#month-metrics [data-metric="count"]')).to_have_css("text-align", "center")
    expect(page.locator('#month-metrics [data-metric="margin"]')).to_contain_text("Маржа")
    # Visual quality gate for all browser engines: controls stay within the
    # viewport, text is not reduced to unreadable icon-sized labels, and
    # the primary action stays discoverable across desktop and mobile.
    geometry = page.evaluate("""() => {
        const ids = ['#view-title', '#new', '#sync-quick', '#filters-open', '#search'];
        const bounds = Object.fromEntries(ids.map(selector => {
            const el = document.querySelector(selector);
            const box = el.getBoundingClientRect();
            return [selector, {left:box.left,right:box.right,top:box.top,height:box.height,width:box.width,
                font:parseFloat(getComputedStyle(el).fontSize)}];
        }));
        return {bounds,viewport:innerWidth,scrollWidth:document.documentElement.scrollWidth};
    }""")
    assert all(box["width"] > 0 and box["height"] >= 20 and
               box["left"] >= -1 and box["right"] <= geometry["viewport"] + 1
               for box in geometry["bounds"].values()), f"Control outside viewport: {geometry}"
    assert geometry["bounds"]["#new"]["font"] >= 12.5, f"Small primary label: {geometry}"
    assert geometry["bounds"]["#view-title"]["font"] >= 20, f"Small heading: {geometry}"
    primary = geometry["bounds"]["#new"]
    heading = geometry["bounds"]["#view-title"]
    centered = abs((primary["top"] + primary["height"]/2) -
                   (heading["top"] + heading["height"]/2)) <= 6
    wrapped_below = mobile and primary["top"] >= heading["top"] + heading["height"] - 2
    assert centered or wrapped_below, f"Misaligned header actions: {geometry}"
    assert geometry["scrollWidth"] <= geometry["viewport"] + 1, f"Horizontal overflow: {geometry}"
    if not mobile:
        assert page.evaluate("""() => {
            const nav = document.querySelector('#workspace-nav');
            const menu = document.querySelector('#workspace-menu');
            const css = getComputedStyle(nav);
            const button = document.querySelector('.nav-primary button');
            return nav.getBoundingClientRect().width >= 190 &&
                   menu.open && css.position === 'fixed' &&
                   parseFloat(getComputedStyle(button).fontSize) >= 13.5;
        }"""), "Desktop navigation legibility regression"

    if mobile:
        expect(page.locator("#metrics-disclosure")).to_have_attribute("open", "")
    else:
        expect(page.locator("#metrics-disclosure")).not_to_have_attribute("open", "")
        expect(page.locator("#metrics-summary")).to_be_visible()
        page.locator("#metrics-summary").click()
        expect(page.locator("#metrics-disclosure")).to_have_attribute("open", "")
        expect(page.locator("#month-metrics")).to_be_visible()
        page.locator("#metrics-summary").click()
        expect(page.locator("#metrics-disclosure")).not_to_have_attribute("open", "")
        # The persistent desktop sidebar replaces redundant registry tabs.
        expect(page.locator("#active-nav")).to_be_visible()
        expect(page.locator("#history-nav")).to_be_visible()
        expect(page.locator(".registry-tabs")).to_be_hidden()
        assert page.evaluate("""() => {
            const refresh = document.querySelector('#sync-quick').getBoundingClientRect();
            const status = document.querySelector('#sync-status').getBoundingClientRect();
            return refresh.right <= status.left + 1;
        }""")
    if mobile:
        expect(page.locator("#mobile-dock")).to_be_visible()
        page.locator("#dock-history").click()
        expect(page.locator("#view-title")).to_have_text("История заявок")
        expect(page.locator("#dock-history")).to_have_attribute("aria-current", "page")
        page.locator("#dock-active").click()
        expect(page.locator("#view-title")).to_have_text("Актуальные заявки")
        page.locator("#dock-search").click()
        expect(page.locator("#search")).to_be_focused()
        assert page.evaluate("""() => {
            const search = document.querySelector('.registry-search').getBoundingClientRect();
            const input = document.querySelector('#search').getBoundingClientRect();
            const filter = document.querySelector('#filters-open').getBoundingClientRect();
            return search.left >= -1 && search.right <= innerWidth + 1 &&
                input.left >= search.left - 1 && input.right <= search.right + 1 &&
                search.right <= filter.left + 1 &&
                document.documentElement.scrollWidth <= innerWidth + 1;
        }""")
        page.locator("#dock-more").click()
        expect(page.locator("#dock-more")).to_have_attribute("aria-expanded", "true")
        page.locator("#dock-more").click()
        expect(page.locator("#dock-more")).to_have_attribute("aria-expanded", "false")
    else:
        expect(page.locator("#workspace-nav #command-launch")).to_be_visible()
        expect(page.locator("#registry-actions #command-launch")).to_have_count(0)
        page.locator("#command-launch").click()
        dialog = page.locator("#command-dialog")
        expect(dialog).to_be_visible()
        dialog.locator("#command-search").fill("история")
        expect(dialog.locator(".command-choice")).to_have_count(1)
        dialog.locator("#command-search").press("Enter")
        expect(dialog).to_be_hidden()
        expect(page.locator("#view-title")).to_have_text("История заявок")
        page.keyboard.press("Control+k")
        expect(dialog).to_be_visible()
        dialog.locator("#command-search").fill("список детали")
        dialog.locator("#command-search").press("Enter")
        expect(page.locator("#layout")).to_have_value("split")
        page.keyboard.press("Control+k")
        dialog.locator("#command-search").fill("вид таблица")
        dialog.locator("#command-search").press("Enter")
        expect(page.locator("#layout")).to_have_value("table")
        page.keyboard.press("/")
        expect(page.locator("#search")).to_be_focused()
        page.locator("#active-nav").click()
        expect(page.locator("#view-title")).to_have_text("Актуальные заявки")
        # Applying desktop quick filters must not collapse the entire navigation.
        page.locator('[data-preset="awaiting-etrn"]').click()
        expect(page.locator("#workspace-menu")).to_have_attribute("open", "")
        expect(page.locator("#calculator")).to_be_visible()
        expect(page.locator("#reset-workspace-view")).to_be_visible()
        page.locator("#reset-workspace-view").click()
        expect(page.locator("#view-title")).to_have_text("Актуальные заявки")
        expect(page.locator("#workspace-menu")).to_have_attribute("open", "")
        expect(page.locator("#filters-count")).to_be_hidden()


def smoke(browser_type, origin, chromium, number, report_total, device=None):
    order_a = f"A-{browser_type.name}"
    order_b = f"B-{browser_type.name}"
    with closing(browser_type.launch()) as browser:
        first = browser.new_context(ignore_https_errors=True, **(device or {}))
        independent = browser.new_context(ignore_https_errors=True, **(device or {}))
        a = first.new_page()
        a.goto(origin)
        sign_in(a, "first")
        workspace_design(a, device is not None)
        sheet_preview(a, "Герман", number)
        calculators(a, device is not None)
        updates_history(a, device is not None)
        create_order(a, order_a)
        ledger_export(a, device is not None)

        peer = first.new_page()
        peer.goto(origin)
        expect(peer.locator("#table")).to_contain_text(order_a)
        order_lifecycle(a, chromium, number, order_a, report_total, device is not None)
        contacts_viewport(a, number)
        if device is not None:
            mobile_long_order(a)
        a.get_by_role("button", name=f"№ {order_a}", exact=True).click()
        expect(a.locator("#editor")).to_be_visible()

        b = independent.new_page()
        b.goto(origin)
        sign_in(b, "second")
        sheet_preview(b, "Марина", number)
        expect(b.locator("#table")).not_to_contain_text(order_a)
        create_order(b, order_b)

        click_workspace_action(peer, "#sign-out", device is not None)
        expect(peer.locator("#sign-in")).to_be_visible()
        expect(a.locator("#sign-in")).to_be_visible()
        expect(a.locator("#editor")).to_be_hidden()
        expect(a.locator("#table")).not_to_contain_text(order_a)
        sign_in(peer, "second")
        expect(peer.locator("#table")).to_contain_text(order_b)
        expect(peer.locator("#table")).not_to_contain_text(order_a)
        expect(a.locator("#workspace")).to_be_hidden()
        expect(b.locator("#table")).to_contain_text(order_b)
    print(f"{browser_type.name}: 4 themes × 4 registry views, pickup/delivery sorting, PDF, Excel, ETRN, archive, margin and account isolation passed", flush=True)




def bulk_etrn_numbers_ui(chromium, origin):
    """Preview and save two signed ETRN statuses with independently editable numbers."""
    with closing(chromium.launch()) as browser:
        page = browser.new_page(ignore_https_errors=True)
        page.goto(origin)
        sign_in(page, "first")
        page.evaluate("""async () => {
            const {csrf} = await (await fetch('/api/me')).json();
            const headers = {'Content-Type': 'application/json', 'X-CSRF-Token': csrf};
            const response = await fetch('/api/records', {headers});
            if (!response.ok) throw new Error('Cannot read synthetic registry');
            const snapshot = await response.json();
            if (!snapshot.orders.length) throw new Error('Missing test order template');
            const template = snapshot.orders[0];
            const fixtures = ['BULK-UI-01', 'BULK-UI-02'].map(number => ({
                ...template, number,
                trip: {...template.trip, stage: 'loaded'},
                etrn: {required: true, number: '', created: false, allSigned: false},
            }));
            const save = await fetch('/api/records', {
                method:'PUT', headers,
                body:JSON.stringify({revision:snapshot.revision,orders:[...snapshot.orders,...fixtures]})
            });
            if (!save.ok) throw new Error('Cannot create UI fixtures: ' + await save.text());
        }""")
        page.reload()
        page.locator("#search").fill("BULK-UI-")
        expect(page.locator("#table .order")).to_have_count(2)
        page.locator("#bulk-mode").click()
        page.locator("#bulk-select-visible").click()
        expect(page.locator("#bulk-selected")).to_contain_text("2")
        page.locator("#bulk-open").click()
        dialog = page.locator("#bulk-dialog")
        dialog.locator("#bulk-choice").select_option("signed")
        dialog.locator("#bulk-numbers summary").click()
        inputs = dialog.locator("#bulk-number-list input")
        expect(inputs).to_have_count(2)
        expect(inputs.nth(0)).to_have_value("BULK-UI-01")
        expect(inputs.nth(1)).to_have_value("BULK-UI-02")
        inputs.nth(0).fill("CUSTOM-BULK-01")
        inputs.nth(0).press("Tab")
        expect(dialog.locator("#bulk-preview")).to_contain_text("Готово к изменению: 2")
        expect(dialog.locator("#bulk-apply")).to_be_enabled()
        dialog.locator("#bulk-apply").click()
        expect(dialog).to_be_hidden()
        expect(page.locator("#notice")).to_contain_text("Изменено ЭТРН: 2")
        confirmed = page.evaluate("""async () => {
            const {csrf} = await (await fetch('/api/me')).json();
            const snapshot = await (await fetch('/api/records', {
                headers: {'X-CSRF-Token': csrf}
            })).json();
            return snapshot.orders.filter(item => item.number.startsWith('BULK-UI-'))
                .map(item => [item.number, item.etrn.number, item.etrn.created, item.etrn.allSigned]);
        }""")
        assert confirmed == [
            ["BULK-UI-01", "CUSTOM-BULK-01", True, True],
            ["BULK-UI-02", "BULK-UI-02", True, True],
        ], confirmed


def large_year_browser(chromium, origin):
    """Verify 515 synthetic orders through the real UI, without using production."""
    with closing(chromium.launch()) as browser:
        page = browser.new_page(ignore_https_errors=True)
        page.goto(origin)
        sign_in(page, "first")
        page.evaluate("""async () => {
            const profile = await (await fetch('/api/me')).json();
            const snapshotResponse = await fetch('/api/records', {
                headers: {'X-CSRF-Token': profile.csrf}
            });
            if (!snapshotResponse.ok) throw new Error('Fixture registry read failed: ' +
                snapshotResponse.status + ' ' + await snapshotResponse.text());
            const previous = await snapshotResponse.json();
            if (!previous.orders.length) throw new Error('Missing valid test order');
            const template = previous.orders[0];
            const orders = Array.from({length: 515}, (_, index) => ({
                ...template,
                number: 'YEAR-' + String(index).padStart(4, '0'),
                date: index < 200 ? '2025-12-15' : index < 400 ? '2026-01-15' : '2026-11-15',
                customer: 'Synthetic year ' + index, carrier: 'Synthetic carrier',
                route: 'Москва → Казань', points: [], contacts: [], differences: [],
                payment: {}, etrn: {required:true,created:true,number:'YEAR-'+index,allSigned:true},
                trip: {stage: index % 7 === 0 ? 'loaded' : 'unloaded'}
            }));
            const response = await fetch('/api/records', {
                method: 'PUT',
                headers: {'Content-Type': 'application/json', 'X-CSRF-Token': profile.csrf},
                body: JSON.stringify({revision: previous.revision, orders})
            });
            if (!response.ok) throw new Error('Yearly fixture upload failed: ' + response.status + ' ' + await response.text());
        }""")
        started = monotonic()
        page.reload()
        expect(page.locator("#active-count")).to_have_text("74")
        expect(page.locator("#history-count")).to_have_text("515")
        expect(page.locator("#table .order")).to_have_count(74)
        click_scope(page, "history")
        # History intentionally opens the most recent month first.
        expect(page.locator("#table .order")).to_have_count(115)
        expect(page.locator("#history-month option")).to_have_count(4)
        page.locator("#history-month").select_option("all")
        expect(page.locator("#table .order")).to_have_count(515)
        page.locator("#history-month").select_option("2025-12")
        expect(page.locator("#table .order")).to_have_count(200)
        page.locator("#history-month").select_option("2026-11")
        expect(page.locator("#table .order")).to_have_count(115)
        page.locator("#search").fill("YEAR-0000")
        expect(page.locator("#table .order")).to_have_count(1)
        expect(page.locator("#table")).to_contain_text("YEAR-0000")
        page.locator("#search").clear()
        expect(page.locator("#table .order")).to_have_count(115)
        for layout, selector in (
            ("compact", ".compact-list > li"), ("split", ".split-list > li"),
            ("kanban", ".kanban-card"), ("table", ".order-table .order")
        ):
            page.locator("#layout").select_option(layout)
            expect(page.locator("#table " + selector)).to_have_count(115)
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth + 1"), layout
        print(f"chromium: 515-order browser history and layout checks passed in {monotonic()-started:.1f}s", flush=True)



def password_change_browser(browser_type, origin, user, mobile=False, device=None):
    """Rotate a synthetic password through settings and invalidate sibling tabs."""
    with closing(browser_type.launch()) as browser:
        context = browser.new_context(ignore_https_errors=True, **(device or {}))
        page = context.new_page()
        sibling = context.new_page()
        page.goto(origin)
        sign_in(page, user)
        sibling.goto(origin)
        expect(sibling.locator("#account-email")).to_have_text(f"{user}@example.test")
        click_workspace_action(page, "#settings", mobile)
        page.locator('[data-settings-section="account"]').click()
        form = page.locator("#password-form")
        expect(form).to_be_visible()
        form.locator('[name="currentPassword"]').fill(PASSWORD)
        form.locator('[name="newPassword"]').fill(PASSWORD + "-new")
        form.locator('[name="confirmPassword"]').fill(PASSWORD + "-different")
        form.locator('[type="submit"]').click()
        expect(page.locator("#password-status")).to_contain_text("не совпадают")
        expect(page.locator("#sign-in")).to_be_hidden()

        form.locator('[name="confirmPassword"]').fill(PASSWORD + "-new")
        form.locator('[name="currentPassword"]').fill("wrong-current-password")
        form.locator('[type="submit"]').click()
        expect(page.locator("#password-status")).to_contain_text("Текущий пароль неверен")
        expect(page.locator("#sign-in")).to_be_hidden()

        form.locator('[name="currentPassword"]').fill(PASSWORD)
        form.locator('[type="submit"]').click()
        expect(page.locator("#sign-in")).to_be_visible()
        expect(page.locator("#workspace")).to_be_hidden()
        sibling.reload()
        expect(sibling.locator("#sign-in")).to_be_visible()

        page.locator('#sign-in-form [name="email"]').fill(f"{user}@example.test")
        page.locator('#sign-in-form [name="password"]').fill(PASSWORD)
        page.locator('#sign-in-form [type="submit"]').click()
        expect(page.locator("#sign-in-error")).to_contain_text("Проверьте почту и пароль")
        page.locator('#sign-in-form [name="password"]').fill(PASSWORD + "-new")
        page.locator('#sign-in-form [type="submit"]').click()
        expect(page.locator("#account-email")).to_have_text(f"{user}@example.test")
        expect(page.locator("#sync-status")).to_have_text("Сохранено")
        print(f"{browser_type.name}: password rotation {user} on {'mobile' if mobile else 'desktop'} passed", flush=True)



def etrn_trip_save_race(chromium, origin):
    """Do not open an ETRN editor with stale updatedAt during a pending trip save."""
    with closing(chromium.launch()) as browser:
        page = browser.new_page(ignore_https_errors=True)
        page.goto(origin)
        sign_in(page, "second")
        create_order(page, "RACE-ETRN-SYNTH")
        # Delay only the next registry GET used by the trip status PUT path.
        # The browser remains interactive while the fetch promise is pending.
        page.evaluate("""() => {
            const original = window.fetch.bind(window);
            let intercepted = false;
            window.fetch = (url, options = {}) => {
                if (!intercepted && String(url).includes('/api/records') &&
                        (!options.method || options.method === 'GET')) {
                    intercepted = true;
                    return new Promise((resolve, reject) => {
                        window.__resumeTripSave = () => original(url, options).then(resolve, reject);
                    });
                }
                return original(url, options);
            };
            window.__restoreFetch = () => { window.fetch = original; };
        }""")
        row = page.locator("#table .order").filter(
            has=page.get_by_role("button", name="№ RACE-ETRN-SYNTH", exact=True))
        row.locator(".trip-status").select_option("loaded")
        page.wait_for_function("typeof window.__resumeTripSave === 'function'")
        row.locator(".etrn-link").click()
        expect(page.locator("#etrn-dialog")).to_be_hidden()
        expect(page.locator("#notice")).to_contain_text("Дождитесь сохранения статуса рейса")
        page.evaluate("window.__resumeTripSave(); window.__restoreFetch();")
        expect(page.locator("#notice")).to_have_text("Статус рейса сохранён.")
        expect(row.locator(".trip-status")).to_be_enabled()
        row.locator(".etrn-link").click()
        expect(page.locator("#etrn-dialog")).to_be_visible()
        page.locator("#etrn-dialog [data-close]").first.click()
    print("chromium: ETRN/trip save race and unlocked retry passed", flush=True)


def saved_views_sync_browser(chromium, origin, device=None):
    """Server-confirmed views synchronize across devices, with explicit local import."""
    with closing(chromium.launch()) as browser:
        a = browser.new_context(ignore_https_errors=True, **(device or {}))
        peer = browser.new_context(ignore_https_errors=True, **(device or {}))
        other = browser.new_context(ignore_https_errors=True, **(device or {}))
        page, second, stranger = a.new_page(), peer.new_page(), other.new_page()
        name = 'Synthetic synced view' + (' mobile' if device else '')
        for tab, user in ((page, 'first'), (second, 'first'), (stranger, 'second')):
            tab.goto(origin)
            sign_in(tab, user)
            if device:
                tab.locator('#workspace-menu > summary').click()
            tab.locator('.saved-views-group > summary').click()
            expect(tab.locator('#save-view')).to_be_enabled()
        page.once('dialog', lambda dialog: dialog.accept(name))
        page.locator('#save-view').click()
        expect(page.locator('#notice')).to_have_text('Вид сохранён на сервере.')
        view = page.locator('#custom-views .custom-view-row').filter(has_text=name)
        expect(view).to_have_count(1)
        expect(page.locator('#month-metrics')).to_have_attribute('title', re.compile('компенсации'))
        second.locator('#sync-refresh').click()
        expect(second.locator('#custom-views')).to_contain_text(name)
        stranger.locator('#sync-refresh').click()
        expect(stranger.locator('#custom-views')).not_to_contain_text(name)
        # Failed DELETE-as-PUT must retain both the UI and server copy.
        page.route('**/api/saved-views', lambda route: route.fulfill(
            status=503, content_type='application/json', body='{}')
            if route.request.method == 'PUT' else route.continue_())
        page.once('dialog', lambda dialog: dialog.accept())
        view.get_by_role('button', name='Удалить вид '+name, exact=True).click()
        expect(page.locator('#notice')).to_contain_text('Сервер не подтвердил')
        expect(view).to_have_count(1)
        expect(page.locator('#sync-status')).not_to_have_text('Сохранено')
        page.unroute('**/api/saved-views')
        page.locator('#sync-refresh').click()
        expect(page.locator('#views-status')).to_have_text('Виды синхронизированы.')
        # Another device changes the same collection; a stale revision cannot delete it.
        second.once('dialog', lambda dialog: dialog.accept(name+' peer'))
        second.locator('#save-view').click()
        expect(second.locator('#notice')).to_have_text('Вид сохранён на сервере.')
        page.once('dialog', lambda dialog: dialog.accept())
        view.get_by_role('button', name='Удалить вид '+name, exact=True).click()
        expect(page.locator('#notice')).to_contain_text('изменились на другом устройстве')
        page.locator('#sync-refresh').click()
        expect(page.locator('#custom-views')).to_contain_text(name+' peer')
        page.once('dialog', lambda dialog: dialog.accept())
        view = page.locator('#custom-views .custom-view-row').filter(
            has=page.get_by_role('button', name=name, exact=True))
        view.get_by_role('button', name='Удалить вид '+name, exact=True).click()
        expect(page.locator('#notice')).to_have_text('Сохранённый вид удалён.')
        expect(view).to_have_count(0)
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth + 1")
        for entry in page.locator('#custom-views .custom-view-row').all():
            buttons=entry.locator('button')
            left,right=buttons.nth(0).bounding_box(),buttons.nth(1).bounding_box()
            assert left and right and right['x'] >= left['x']+left['width']-1
        # Legacy local views require confirmation and never overwrite a server name.
        # Use the same public key rule without any business data in browser preferences.
        page.evaluate("""name => {
            const prefix='logistics-workspace:display:v1:custom-views:';
            const key=prefix+encodeURIComponent('first@example.test');
            localStorage.setItem(key,JSON.stringify([{name,scope:'history',view:'all',etrn:'',financial:'',sort:'number',ascending:true}]));
        }""", name+' local')
        page.reload()
        expect(page.locator('#account-email')).to_have_text('first@example.test')
        if device:
            page.locator('#workspace-menu > summary').click()
        page.locator('.saved-views-group > summary').click()
        expect(page.locator('#import-local-views')).to_be_visible()
        page.once('dialog', lambda dialog: dialog.accept())
        page.locator('#import-local-views').click()
        expect(page.locator('#notice')).to_contain_text('Виды перенесены: 1')
        expect(page.locator('#custom-views')).to_contain_text(name+' local')
        second.locator('#sync-refresh').click()
        expect(second.locator('#custom-views')).to_contain_text(name+' local')
        screenshots = os.environ.get('WORKSPACE_SMOKE_SCREENSHOTS')
        if screenshots:
            folder = Path(screenshots); folder.mkdir(parents=True, exist_ok=True)
            page.locator('#custom-views').scroll_into_view_if_needed()
            page.screenshot(path=folder / ('saved-views-mobile.png' if device else 'saved-views-desktop.png'))
        page.locator('#sign-out').click()
        expect(page.locator('#custom-views .custom-view-row')).to_have_count(0)
        sign_in(page, 'second')
        if device:
            page.locator('#workspace-menu > summary').click()
        page.locator('.saved-views-group > summary').click()
        expect(page.locator('#custom-views')).not_to_contain_text(name)
        expect(page.locator('#import-local-views')).to_be_hidden()
        a.close(); peer.close(); other.close()
    print(f'saved views: cross-device, isolation, failure, conflict and migration on {"mobile" if device else "desktop"} passed', flush=True)


def main(focus=None):
    with TemporaryDirectory() as directory:
        root = Path(directory)
        subprocess.run(
            ["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "1",
             "-subj", "/CN=localhost", "-addext", "subjectAltName=DNS:localhost,IP:127.0.0.1",
             "-keyout", str(root / "test.key"), "-out", str(root / "test.crt")],
            check=True, capture_output=True,
        )
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1]
        origin = f"https://127.0.0.1:{port}"
        server = subprocess.Popen([sys.executable, "-m", "backend.browser_smoke", str(root), str(port)])
        try:
            with httpx.Client(verify=False, timeout=1, trust_env=False) as client:
                deadline = monotonic() + 20
                while True:
                    try:
                        if client.get(origin + "/api/me").status_code == 401:
                            break
                    except httpx.TransportError:
                        pass
                    if server.poll() is not None or monotonic() >= deadline:
                        raise RuntimeError("The disposable HTTPS server did not start.")
                    sleep(0.2)
            with sync_playwright() as playwright:
                from backend.order_actions_browser import run as order_actions
                from backend.palette_session_report_smoke import run as palette_session_report
                if focus == 'palette-session-report':
                    palette_session_report(playwright.chromium, origin, password=PASSWORD)
                    palette_session_report(playwright.webkit, origin, True, password=PASSWORD)
                    return
                if focus == "order-actions":
                    order_actions(playwright.chromium, origin)
                    order_actions(playwright.webkit, origin, True)
                    return
                if focus == 'saved-views':
                    saved_views_sync_browser(playwright.chromium, origin)
                    saved_views_sync_browser(playwright.webkit, origin,
                        {**playwright.devices["iPhone 13"], "viewport": {"width": 393, "height": 852}})
                    return
                smoke(playwright.chromium, origin, playwright.chromium, 41001, r"22\s*000")
                smoke(playwright.webkit, origin, playwright.chromium, 41002, r"44\s*000",
                      {**playwright.devices["iPhone 13"], "viewport": {"width": 393, "height": 852}})
                bulk_etrn_numbers_ui(playwright.chromium, origin)
                large_year_browser(playwright.chromium, origin)
                etrn_trip_save_race(playwright.chromium, origin)
                saved_views_sync_browser(playwright.chromium, origin)
                saved_views_sync_browser(playwright.webkit, origin,
                    {**playwright.devices["iPhone 13"], "viewport": {"width": 393, "height": 852}})
                order_actions(playwright.chromium, origin)
                order_actions(playwright.webkit, origin, True)
                palette_session_report(playwright.chromium, origin, password=PASSWORD)
                palette_session_report(playwright.webkit, origin, True, password=PASSWORD)
                password_change_browser(playwright.chromium, origin, "first")
                password_change_browser(playwright.webkit, origin, "second", True,
                                       {**playwright.devices["iPhone 13"], "viewport": {"width": 393, "height": 852}})
        finally:
            server.terminate()
            server.wait(timeout=10)


if __name__ == "__main__":
    if len(sys.argv) == 3:
        serve(Path(sys.argv[1]), int(sys.argv[2]))
    else:
        main("palette-session-report" if "--palette-session-report" in sys.argv else "order-actions" if "--order-actions" in sys.argv else "saved-views" if "--saved-views" in sys.argv else None)
