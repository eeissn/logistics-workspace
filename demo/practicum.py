"""Isolated university demo; uses the unmodified production API on loopback HTTPS."""
import argparse
from contextlib import closing
import json
from pathlib import Path
import shutil
import sqlite3
import subprocess
from tempfile import TemporaryDirectory

from backend.app import (add_user, create_app, database, database_path, initialize,
                         password_hash, replace_orders, validate_orders)

REPO = Path(__file__).resolve().parents[1]
MARKER = 'sputnik-practicum-demo-v1'
ACCOUNTS = (('student-a@example.test', 'Practicum-A-2026!'),
            ('student-b@example.test', 'Practicum-B-2026!'))


def location(value):
    root = Path(value).expanduser().resolve()
    database_path(root / 'workspace-demo.sqlite3')  # Reject every checkout path.
    return root


def checked_root(value):
    root = location(value)
    marker = json.loads((root / 'DEMO_ONLY.json').read_text(encoding='utf-8'))
    if marker != {'kind': MARKER, 'database': 'workspace-demo.sqlite3'}:
        raise ValueError('Not a marked practicum demo directory')
    if not (root / 'workspace-demo.sqlite3').is_file():
        raise ValueError('Demo database missing; run init in a NEW directory')
    return root


def sample_orders(account):
    routes = [('Учебный склад Север', 'Учебный терминал Восток'),
              ('Учебная фабрика Альфа', 'Учебный склад Юг'),
              ('Учебный терминал Запад', 'Учебный склад Центр'),
              ('Учебный склад Тест', 'Учебный терминал Демо')]
    records = []
    for i, (start, end) in enumerate(routes):
        records.append({
            'number': f'DEMO-{i+1:03}', 'date': f'2026-11-{24-i:02}',
            'route': start + ' → ' + end,
            'customer': f'Учебный заказчик {account.upper()}-{i+1}',
            'carrier': f'Учебный перевозчик {account.upper()}',
            'driver': f'Учебный водитель {account.upper()}-{i+1}',
            'passport': '', 'vehicle': f'ДЕМО-{account.upper()}-{i+1}',
            'cargo': ['Макеты коробок', 'Учебное оборудование', 'Пустые палеты', 'Демонстрационный груз'][i],
            'customerAmount': 60000 + i*5000, 'carrierAmount': 45000 + i*4000,
            'customerTax': '22', 'carrierTax': '0',
            'ledgerMargin': 0 if i == 3 else None,
            'payment': {'originals': None, 'edo': 5, 'unit': 'банковских дней', 'conditions': 'Учебные условия'},
            'points': [{'kind': 'Погрузка', 'address': start, 'schedule': f'{24-i:02}.11.2026 09:00–11:00', 'contacts': []},
                       {'kind': 'Выгрузка', 'address': end, 'schedule': f'{25-i:02}.11.2026 13:00–15:00', 'contacts': []}],
            'contacts': [{'role': 'Учебный диспетчер', 'values': [f'dispatch-{account}@example.test']}],
            'differences': [], 'trip': {'stage': ('new', 'loaded', 'unloaded', 'failed')[i]},
            'etrn': {'required': i == 1, 'number': f'ETRN-DEMO-{account.upper()}-{i+1}' if i == 1 else '',
                     'created': i == 1, 'manualComplete': False},
        })
    return records


def init_demo(directory):
    root = location(directory)
    # Never reopen/reset an existing directory or database, including a previous demo.
    root.mkdir(mode=0o700, parents=True, exist_ok=False)
    openssl = shutil.which('openssl')
    if not openssl:
        raise RuntimeError('OpenSSL is required for local HTTPS; choose another NEW directory after installing it')
    subprocess.run([openssl, 'req', '-x509', '-newkey', 'rsa:2048', '-nodes', '-days', '365',
                    '-subj', '/CN=localhost', '-addext', 'subjectAltName=DNS:localhost,IP:127.0.0.1',
                    '-keyout', str(root/'localhost.key'), '-out', str(root/'localhost.crt')],
                   check=True, capture_output=True)
    path = root / 'workspace-demo.sqlite3'
    initialize(path)
    for index, (email, password) in enumerate(ACCOUNTS):
        add_user(path, email, password)
        records = sample_orders('ab'[index])
        validate_orders(records)
        with database(path, write=True) as db:
            replace_orders(db, email, 0, records)
    (root/'DEMO_ONLY.json').write_text(json.dumps({'kind': MARKER, 'database': path.name}), encoding='utf-8')
    with database(path) as db:
        ddl = '\n\n'.join(row[0]+';' for row in db.execute(
            "SELECT sql FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name"))
    (root/'schema.sql').write_text('-- Actual SQLite schema version 3; generated from sqlite_master\n'+ddl+'\n', encoding='utf-8')
    shutil.copyfile(REPO/'demo/practicum_queries.sql', root/'queries.sql')
    print(f'Created NEW synthetic demo: {path}\n2 users; 8 orders (4 per user). No existing database was opened.')
    return root


def build_app(directory, port=8443):
    root = checked_root(directory)
    if not 1024 <= port <= 65535:
        raise ValueError('Use a port between 1024 and 65535')
    if not (root/'frontend/index.html').is_file():
        raise ValueError('Build frontend into the demo directory/frontend with VITE_DEMO=false')
    from fastapi.staticfiles import StaticFiles
    # Explicit path and no sheet writer: production env and Google config ignored.
    app = create_app(root/'workspace-demo.sqlite3', f'https://127.0.0.1:{port}')
    app.mount('/', StaticFiles(directory=root/'frontend', html=True))
    return app


def serve_demo(directory, port):
    import uvicorn
    root = checked_root(directory)
    app = build_app(root, port)
    print(f'DEMO ONLY — https://127.0.0.1:{port} — Ctrl+C stops this local process')
    uvicorn.run(app, host='127.0.0.1', port=port, access_log=False,
                ssl_keyfile=str(root/'localhost.key'), ssl_certfile=str(root/'localhost.crt'))


def show_sql(directory):
    root = checked_root(directory)
    with closing(sqlite3.connect((root/'workspace-demo.sqlite3').as_uri()+'?mode=ro', uri=True)) as db:
        db.row_factory = sqlite3.Row
        for query in (root/'queries.sql').read_text(encoding='utf-8').split(';'):
            if query.strip():
                result = db.execute(query)
                print(query.strip())
                print(json.dumps([dict(row) for row in result.fetchall()], ensure_ascii=False, indent=2))


def verify_demo(directory):
    """Test auth and writes on a SQLite backup of this marked demo, never its source."""
    from fastapi.testclient import TestClient
    root = checked_root(directory)
    source = root/'workspace-demo.sqlite3'
    with database(source) as db:
        assert db.execute('PRAGMA integrity_check').fetchone()[0] == 'ok'
        assert not db.execute('PRAGMA foreign_key_check').fetchall()
        assert db.execute('SELECT COUNT(*) FROM users').fetchone()[0] == 2
        assert db.execute('SELECT COUNT(*) FROM orders').fetchone()[0] == 8
        for email, password in ACCOUNTS:
            row = db.execute('SELECT salt,password FROM users WHERE email=?', (email,)).fetchone()
            assert len(row['salt']) == 16 and len(row['password']) == 64
            assert row['password'] == password_hash(password, row['salt'])
        before = {table: [tuple(row) for row in db.execute('SELECT * FROM '+table+' ORDER BY rowid')]
                  for table in ('users','registry','orders','sessions','saved_views','login_attempts')}
        with TemporaryDirectory(prefix='sputnik-practicum-verify-') as temp:
            target = Path(temp)/'verify.sqlite3'
            with closing(sqlite3.connect(target)) as copy:
                db.backup(copy)
            origin = 'https://127.0.0.1:8443'
            app = create_app(target, origin)
            with TestClient(app, base_url=origin) as a, TestClient(app, base_url=origin) as b:
                assert a.get('/api/records').status_code == 401
                headers = []
                for client, (email, password) in zip((a,b), ACCOUNTS):
                    wrong = client.post('/api/login', headers={'Origin':origin}, json={'email':email,'password':'wrong'})
                    assert wrong.status_code == 401
                    response = client.post('/api/login', headers={'Origin':origin}, json={'email':email,'password':password})
                    assert response.status_code == 200
                    cookie = response.headers['set-cookie'].lower()
                    assert all(flag in cookie for flag in ('secure','httponly','samesite=strict','path=/'))
                    headers.append({'Origin':origin,'X-CSRF-Token':response.json()['csrf']})
                first = a.get('/api/records', headers=headers[0]).json()
                second = b.get('/api/records', headers=headers[1]).json()
                assert len(first['orders']) == len(second['orders']) == 4
                assert first['orders'][0]['number'] == second['orders'][0]['number']
                assert first['orders'][0]['customer'] != second['orders'][0]['customer']
                assert a.put('/api/records',json=first).status_code == 403
                first['orders'][0]['cargo'] = 'Учебное изменение через API'
                saved = a.put('/api/records', headers=headers[0],json=first)
                assert saved.status_code == 200
                assert a.put('/api/records', headers=headers[0],json=first).status_code == 409
                assert b.get('/api/records',headers=headers[1]).json() == second
                assert a.get('/api/records',headers=headers[0]).json()['orders'][0]['cargo'] == 'Учебное изменение через API'
                assert a.post('/api/logout',headers=headers[0]).status_code == 200
                assert a.get('/api/me').status_code == 401
    with database(source) as db:
        after = {table: [tuple(row) for row in db.execute('SELECT * FROM '+table+' ORDER BY rowid')] for table in before}
    assert before == after, 'Source demo changed during verification'
    print('PASS: schema/integrity/FK, 2 hashes, login, Secure cookie, owner isolation, save, CSRF403, conflict409, logout; demo source unchanged')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('command', choices=('init','serve','sql','verify'))
    parser.add_argument('--directory', required=True, type=Path)
    parser.add_argument('--port', type=int, default=8443)
    args = parser.parse_args()
    if args.command == 'init': init_demo(args.directory)
    elif args.command == 'serve': serve_demo(args.directory, args.port)
    elif args.command == 'sql': show_sql(args.directory)
    else: verify_demo(args.directory)


if __name__ == '__main__':
    main()
