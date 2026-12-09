"""Contrato das rotas: roda o app numa CÓPIA isolada do projeto e do banco e imprime,
em JSON normalizado, o status/redirecionamento/JSON de cada chamada.

As migrações do app.py abrem database/users.db pelo caminho do arquivo (ignoram
DATABASE_URL), então o app é importado de uma pasta temporária com seu próprio banco.

Uso:
    python tests/contrato_api.py [--db caminho/para/users.db] > saida.json
Rode antes e depois de uma mudança e compare as duas saídas com diff.
"""
import contextlib
import json
import os
import random
import re
import shutil
import sys
import tempfile

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA = re.compile(r'\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}(:\d{2}(\.\d+)?)?|\d{2}/\d{2}/\d{4}( \d{2}:\d{2}(:\d{2})?)?')


def normalizar(valor):
    """Troca datas e horas (mudam a cada execução) por um marcador."""
    if isinstance(valor, dict):
        return {k: normalizar(v) for k, v in valor.items()}
    if isinstance(valor, list):
        return [normalizar(v) for v in valor]
    if isinstance(valor, str):
        return DATA.sub('<data>', valor)
    return valor


def cpf_valido_livre(m, inicio):
    """Primeiro CPF válido a partir de `inicio` (9 dígitos) que não está no banco."""
    base = inicio
    while True:
        d = [int(c) for c in f'{base:09d}']
        for n in (10, 11):
            s = sum(x * p for x, p in zip(d, range(n, 1, -1)))
            d.append(0 if s % 11 < 2 else 11 - s % 11)
        cpf = m.format_cpf(''.join(map(str, d)))
        if m.validate_cpf(cpf.replace('.', '').replace('-', '')) and not m.User.query.filter_by(cpf=cpf).first():
            return cpf
        base += 1


def executar(sandbox):
    sys.path.insert(0, sandbox)
    with contextlib.redirect_stdout(sys.stderr):  # o app imprime mensagens ao importar
        import app as m
    from werkzeug.security import generate_password_hash

    with m.app.app_context():
        cpf_user = cpf_valido_livre(m, 100000001)
        m.db.session.add(m.Admin(username='contrato_admin', email='contrato@teste.local',
                                 password=generate_password_hash('senha-contrato'), name='Contrato'))
        m.db.session.add(m.User(name='Luana Contrato', cpf=cpf_user, password=generate_password_hash('senha-contrato'),
                                coupon='CONTRATO01', total_sales=55000.0, total_lists=3, goal=100000.0))
        m.db.session.commit()
        cpf_novo = cpf_valido_livre(m, 200000001)

    c = m.app.test_client()
    J = {'Content-Type': 'application/json'}
    saida = []

    def chamar(rotulo, metodo, url, **kw):
        r = c.open(url, method=metodo, **kw)
        item = {'chamada': rotulo, 'status': r.status_code}
        if r.headers.get('Location'):
            item['location'] = r.headers['Location']
        if r.is_json:
            item['json'] = normalizar(r.get_json())
        saida.append(item)
        return r

    # Anônimo
    chamar('GET /', 'GET', '/')
    chamar('GET /login', 'GET', '/login')
    chamar('GET /dashboard (anônimo)', 'GET', '/dashboard')
    chamar('GET /api/user (anônimo, JSON)', 'GET', '/api/user', headers=J)
    chamar('GET /admin', 'GET', '/admin')
    chamar('GET /admin/login', 'GET', '/admin/login')
    chamar('GET /admin/dashboard (anônimo)', 'GET', '/admin/dashboard')
    chamar('GET /favicon.ico', 'GET', '/favicon.ico')
    chamar('GET /images/logo-ranking.png', 'GET', '/images/logo-ranking.png')

    # Usuário
    chamar('POST /login senha errada', 'POST', '/login', json={'cpf': cpf_user, 'password': 'errada'})
    chamar('POST /login CPF inválido', 'POST', '/login', json={'cpf': '123', 'password': 'x'})
    chamar('POST /login form', 'POST', '/login', data={'cpf': cpf_user, 'password': 'senha-contrato'})
    chamar('GET /logout', 'GET', '/logout')
    chamar('POST /login JSON', 'POST', '/login', json={'cpf': cpf_user, 'password': 'senha-contrato'})
    chamar('GET /login (logado)', 'GET', '/login')
    chamar('GET / (logado)', 'GET', '/')
    chamar('GET /dashboard', 'GET', '/dashboard')
    chamar('GET /api/user', 'GET', '/api/user')
    chamar('GET /api/user/coupon', 'GET', '/api/user/coupon')
    chamar('GET /api/ranking/top3', 'GET', '/api/ranking/top3')
    chamar('GET /logout', 'GET', '/logout')
    chamar('GET /dashboard (após logout)', 'GET', '/dashboard')

    # Admin
    chamar('POST /admin/login senha errada', 'POST', '/admin/login', json={'username': 'contrato_admin', 'password': 'x'})
    chamar('POST /admin/login', 'POST', '/admin/login', json={'username': 'contrato_admin', 'password': 'senha-contrato'})
    chamar('GET /admin/login (logado)', 'GET', '/admin/login')
    chamar('GET /admin/dashboard', 'GET', '/admin/dashboard')
    chamar('GET /admin/api/users', 'GET', '/admin/api/users')
    chamar('GET /admin/api/users/sales-period', 'GET', '/admin/api/users/sales-period?start=2020-01-01&end=2030-12-31')
    chamar('GET /admin/api/users/sales-period inválido', 'GET', '/admin/api/users/sales-period?start=xx')
    random.seed(0)  # generate_coupon usa random
    r = chamar('POST /admin/api/user', 'POST', '/admin/api/user',
               json={'name': 'Novo Contrato', 'cpf': cpf_novo, 'password': 'senha123'})
    novo = (r.get_json() or {}).get('user', {}).get('id')
    chamar('POST /admin/api/user duplicado', 'POST', '/admin/api/user',
           json={'name': 'Novo Contrato', 'cpf': cpf_novo, 'password': 'senha123'})
    if novo:
        u = f'/admin/api/user/{novo}'
        chamar('GET /admin/api/user/<id>', 'GET', u)
        chamar('PUT /admin/api/user/<id>', 'PUT', u,
               json={'total_sales': 1234.5, 'total_lists': 2, 'goal': 60000, 'coupon': 'CONTRATONOVO'})
        chamar('POST /admin/api/user/<id>/list', 'POST', u + '/list',
               json={'name': 'Lista contrato', 'value': 250.75, 'invoice_number': 'NF-1'})
        chamar('GET /admin/api/user/<id>/history', 'GET', u + '/history')
        chamar('DELETE /admin/api/user/<id>', 'DELETE', u)
        chamar('GET /admin/api/user/<id> (excluído)', 'GET', u)
    chamar('GET /admin/logout', 'GET', '/admin/logout')

    with m.app.app_context():
        m.db.engine.dispose()  # libera o arquivo SQLite para a pasta temporária poder ser apagada
    return saida


def main():
    origem = os.path.join(RAIZ, 'database', 'users.db')
    if '--db' in sys.argv:
        origem = sys.argv[sys.argv.index('--db') + 1]
    os.environ.pop('DATABASE_URL', None)  # garante o SQLite da cópia
    with tempfile.TemporaryDirectory(prefix='contrato_', ignore_cleanup_errors=True) as sandbox:
        shutil.copy2(os.path.join(RAIZ, 'app.py'), sandbox)
        for pasta in ('pages', 'assets', 'images'):
            shutil.copytree(os.path.join(RAIZ, pasta), os.path.join(sandbox, pasta))
        os.makedirs(os.path.join(sandbox, 'database'))
        shutil.copy2(origem, os.path.join(sandbox, 'database', 'users.db'))
        saida = executar(sandbox)
    sys.stdout.reconfigure(encoding='utf-8')
    print(json.dumps(saida, ensure_ascii=False, indent=1, sort_keys=True))


if __name__ == '__main__':
    main()
