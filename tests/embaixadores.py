"""Seção Embaixadores do admin: lista, ficha, edição, pedidos (liberar e recusar).
Roda numa CÓPIA isolada do projeto e do banco.

Uso:
    python tests/embaixadores.py [--db caminho/para/users.db]
"""
import contextlib
import io
import os
import shutil
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from contrato_api import RAIZ, cpf_valido_livre  # noqa: E402

PNG = b'\x89PNG\r\n\x1a\n' + b'\x00' * 64


def pedido(cliente, m, cpf, nome='Carla Teste Ficha'):
    """Faz o "Quero ser Embaixador" com foto e devolve o id do pedido."""
    corpo = {'nome': nome, 'endereco': 'Rua A', 'numero': '10', 'cep': '01310100', 'bairro': 'Centro', 'email': 'Carla@Teste.local',
             'cpf': cpf, 'telefone': '(11) 98765-4321', 'nascimento': '17/05/2002', 'faculdade': 'USP', 'semestre': 5,
             'instagram': '@carla.teste', 'termos': True}
    r = cliente.post('/cadastro', json=corpo)
    assert r.status_code == 201, r.get_json()
    r = cliente.post('/cadastro/foto', data={'foto': (io.BytesIO(PNG), 'f.png')}, content_type='multipart/form-data')
    assert r.get_json()['success'], r.get_json()
    with m.app.app_context():
        return m.Cadastro.query.filter_by(cpf=m.format_cpf(cpf)).one().id


def executar(sandbox):
    sys.path.insert(0, sandbox)
    with contextlib.redirect_stdout(sys.stderr):
        import app as m
    from werkzeug.security import generate_password_hash

    with m.app.app_context():
        from sqlalchemy import inspect
        colunas = {c['name'] for c in inspect(m.db.engine).get_columns('user')}
        assert {'email_contato', 'telefone', 'nascimento', 'instagram', 'foto'} <= colunas and 'email' not in colunas
        m.db.session.add(m.Admin(username='emb_admin', email='emb@teste.local',
                                 password=generate_password_hash('senha-admin'), name='Emb'))
        legado_cpf = cpf_valido_livre(m, 600000001)
        m.db.session.add(m.User(name='Legado Sem Pedido', cpf=legado_cpf, password=generate_password_hash('x'),
                                coupon='LEGADO01', total_sales=1000.0))
        m.db.session.commit()
        legado = m.User.query.filter_by(cpf=legado_cpf).one().id
        cpf_carla = cpf_valido_livre(m, 600000100).replace('.', '').replace('-', '')
        cpf_dani = cpf_valido_livre(m, 600000200).replace('.', '').replace('-', '')

    anonimo = m.app.test_client()
    for url in ('/admin/embaixadores', f'/admin/embaixadores/{legado}', f'/admin/embaixadores/{legado}/foto'):
        assert anonimo.get(url).status_code == 302, url
    assert anonimo.put(f'/admin/api/embaixadores/{legado}', json={'nome': 'X'}).status_code == 401

    p1 = pedido(m.app.test_client(), m, cpf_carla)
    p2 = pedido(m.app.test_client(), m, cpf_dani, nome='Dani Recusada Teste')
    assert anonimo.get(f'/admin/pedidos/{p1}').status_code == 302
    assert anonimo.delete(f'/admin/api/pedidos/{p1}').status_code in (302, 401)  # sem JSON o decorador redireciona

    adm = m.app.test_client()
    assert adm.post('/admin/login', json={'username': 'emb_admin', 'password': 'senha-admin'}).get_json()['success']

    # Lista: embaixadores e pedidos pendentes; selo no menu com a contagem
    html = adm.get('/admin/embaixadores').get_data(as_text=True)
    assert 'id="dadosEmbaixadores"' in html and 'Legado Sem Pedido' in html and 'Carla Teste Ficha' in html
    assert 'class="nav-selo"' in html and 'aria-current="page' in html
    assert 'href="/admin/embaixadores"' in adm.get('/admin/dashboard').get_data(as_text=True)

    # Ficha do pedido: todos os dados, foto só para o admin, ações de liberar/recusar
    html = adm.get(f'/admin/pedidos/{p1}').get_data(as_text=True)
    for trecho in ('carla@teste.local', '(11) 98765-4321', '17/05/2002', '@carla.teste', 'Rua A', '>10<', '01310-100',
                   'Centro', 'USP', 'Aguardando liberação', 'id="liberarForm"', 'id="recusarModal"', 'Termos aceitos em'):
        assert trecho in html, trecho
    foto = adm.get(f'/admin/pedidos/{p1}/foto')
    assert foto.status_code == 200 and foto.data == PNG and foto.headers['X-Content-Type-Options'] == 'nosniff'
    foto.close()
    assert adm.get('/admin/pedidos/999999').status_code == 404

    # Liberar: o embaixador nasce com foto e contato do pedido; o pedido sai da fila e a ficha antiga redireciona
    r = adm.post('/admin/api/user', json={'name': 'Carla Teste Ficha', 'cpf': cpf_carla, 'password': 'segredo1'})
    assert r.get_json()['success'], r.get_json()
    carla = r.get_json()['user']['id']
    with m.app.app_context():
        u = m.db.session.get(m.User, carla)
        assert (u.email, u.telefone, u.cep, u.instagram, str(u.nascimento)) == \
            ('carla@teste.local', '11987654321', '01310-100', 'carla.teste', '2002-05-17')
        assert u.foto and m.db.session.get(m.Cadastro, p1).status == 'aprovado'
    assert adm.get(f'/admin/pedidos/{p1}').headers['Location'].endswith(f'/admin/embaixadores/{carla}')

    # Reinício do servidor: as migrações rodam de novo e não podem apagar foto nem contato
    # (migrate_email_to_cpf recriava a tabela user quando ela tinha uma coluna "email")
    with contextlib.redirect_stdout(sys.stderr):
        m.create_tables()
    with m.app.app_context():
        u = m.db.session.get(m.User, carla)
        assert u.email == 'carla@teste.local' and u.foto, (u.email, u.foto)
    html = adm.get(f'/admin/embaixadores/{carla}').get_data(as_text=True)
    assert 'Formulário' in html and 'carla@teste.local' in html and 'id="editarForm"' in html and 'liberarForm' not in html
    assert adm.get(f'/admin/embaixadores/{carla}/foto').data == PNG
    assert 'Carla Teste Ficha' not in adm.get('/admin/embaixadores').get_data(as_text=True).split('"pedidos"')[1]

    # Embaixador antigo, criado direto pelo admin: ficha mostra "Não informado" e o admin completa
    html = adm.get(f'/admin/embaixadores/{legado}').get_data(as_text=True)
    assert 'Criado pelo admin' in html and 'Não informado' in html and 'R$ 1.000,00' in html and '2.0%' in html and 'R$ 50.000,00' in html  # meta única de Configurações
    assert adm.get(f'/admin/embaixadores/{legado}/foto').status_code == 404
    editar = lambda corpo, **kw: adm.put(f'/admin/api/embaixadores/{legado}', json=corpo, **kw)
    assert adm.put(f'/admin/api/embaixadores/{legado}', data='x').status_code == 415
    assert adm.put('/admin/api/embaixadores/999999', json={'nome': 'X'}).status_code == 404
    for ruim, campo in (({'nome': ' '}, 'nome'), ({'nome': 'Ok', 'email': 'sem-arroba'}, 'email'),
                        ({'nome': 'Ok', 'telefone': '123'}, 'telefone'), ({'nome': 'Ok', 'cep': '1'}, 'cep'),
                        ({'nome': 'Ok', 'nascimento': '2999-01-01'}, 'nascimento'),
                        ({'nome': 'Ok', 'instagram': 'tem espaço'}, 'instagram')):
        r = editar(ruim)
        assert r.status_code == 400 and r.get_json()['campo'] == campo, (ruim, r.get_json())
    r = editar({'nome': 'Legado  Completo', 'email': 'LEGADO@x.com', 'telefone': '(21) 3456-7890',
                'nascimento': '2001-02-03', 'cep': '20000000', 'instagram': '@legado', 'cpf': '00000000000'})
    assert r.get_json()['success'], r.get_json()
    with m.app.app_context():
        u = m.db.session.get(m.User, legado)
        assert (u.name, u.email, u.telefone, u.cep, u.cpf) == ('Legado Completo', 'legado@x.com', '2134567890',
                                                                '20000000'[:5] + '-000', legado_cpf)  # CPF não muda
        assert u.endereco is None and u.faculdade is None
    assert '(21) 3456-7890' in adm.get(f'/admin/embaixadores/{legado}').get_data(as_text=True)
    assert editar({'nome': 'Legado Completo'}).get_json()['success']  # vazio apaga o que era opcional
    with m.app.app_context():
        assert m.db.session.get(m.User, legado).email is None

    # Recusar: apaga pedido e foto; o mesmo CPF pode se cadastrar de novo
    with m.app.app_context():
        arquivo = os.path.join(m.FOTOS_DIR, m.db.session.get(m.Cadastro, p2).foto)
    assert os.path.exists(arquivo)
    assert adm.delete(f'/admin/api/pedidos/{p1}').status_code == 404  # já aprovado não se recusa
    assert adm.delete(f'/admin/api/pedidos/{p2}').get_json()['success']
    assert not os.path.exists(arquivo) and adm.get(f'/admin/pedidos/{p2}').status_code == 404
    pedido(m.app.test_client(), m, cpf_dani, nome='Dani Recusada Teste')

    # Excluir o embaixador leva o pedido aprovado e a foto: o CPF volta a poder se cadastrar
    with m.app.app_context():
        arquivo = os.path.join(m.FOTOS_DIR, m.db.session.get(m.User, carla).foto)
    assert adm.delete(f'/admin/api/user/{carla}').get_json()['success']
    assert not os.path.exists(arquivo)
    pedido(m.app.test_client(), m, cpf_carla)

    # Migração: quem foi liberado antes das colunas de contato recebe os dados do pedido aprovado
    with m.app.app_context():
        p = m.Cadastro.query.filter_by(cpf=m.format_cpf(cpf_carla)).one()
        p.status = 'aprovado'
        m.db.session.add(m.User(name=p.nome, cpf=p.cpf, password='x', coupon='MIGRA01'))
        m.db.session.commit()
        m.preencher_contato_dos_pedidos()
        assert m.User.query.filter_by(coupon='MIGRA01').one().email == 'carla@teste.local'

    print('embaixadores: todos os testes passaram')


def main():
    origem = os.path.join(RAIZ, 'database', 'users.db')
    if '--db' in sys.argv:
        origem = sys.argv[sys.argv.index('--db') + 1]
    with tempfile.TemporaryDirectory(prefix='embaixadores_', ignore_cleanup_errors=True) as sandbox:
        shutil.copy2(os.path.join(RAIZ, 'app.py'), sandbox)
        for pasta in ('pages', 'assets', 'images'):
            shutil.copytree(os.path.join(RAIZ, pasta), os.path.join(sandbox, pasta))
        os.makedirs(os.path.join(sandbox, 'database'))
        shutil.copy2(origem, os.path.join(sandbox, 'database', 'users.db'))
        executar(sandbox)


if __name__ == '__main__':
    main()
