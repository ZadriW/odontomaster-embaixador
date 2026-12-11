"""Menu lateral do embaixador (Figma 94:191): Dados Pessoais com aprovação do admin, Regulamento,
Baixar meu card (arte enviada pelo admin) e Conversar com o time (WhatsApp configurado no admin).
Roda numa CÓPIA isolada do projeto e do banco.

Uso:
    python tests/menu.py [--db caminho/para/users.db]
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
JPG = b'\xff\xd8\xff\xe0' + b'\x00' * 64


def executar(sandbox):
    sys.path.insert(0, sandbox)
    with contextlib.redirect_stdout(sys.stderr):
        import app as m
    from werkzeug.security import generate_password_hash

    with m.app.app_context():
        m.AlteracaoDados.query.delete()
        m.Configuracao.query.delete()
        m.db.session.add(m.Admin(username='menu_admin', email='menu@teste.local',
                                 password=generate_password_hash('senha-admin'), name='Menu'))
        cpf = cpf_valido_livre(m, 700000001)
        m.db.session.add(m.User(name='Rita Menu Teste', cpf=cpf, password=generate_password_hash('x'),
                                coupon='RITAMENU01', email='rita@teste.local', telefone='11987654321'))
        m.db.session.commit()
        rita = m.User.query.filter_by(cpf=cpf).one().id

    anonimo = m.app.test_client()
    for url in ('/dados', '/regulamento', '/meu-card'):
        assert anonimo.get(url).status_code == 302, url

    c = m.app.test_client()
    assert c.post('/login', json={'cpf': cpf, 'password': 'x'}).get_json()['success']
    adm = m.app.test_client()
    assert adm.post('/admin/login', json={'username': 'menu_admin', 'password': 'senha-admin'}).get_json()['success']

    # Menu em todas as telas do app: os quatro itens do Figma, sem WhatsApp enquanto não há número
    html = c.get('/campanhas').get_data(as_text=True)
    for trecho in ('id="menuLateral"', 'href="/dados"', 'href="/regulamento"', 'Baixar meu card',
                   'está sendo preparado', 'logo-odonto-master.svg', 'href="/logout" class="menu-sair"'):
        assert trecho in html, trecho
    assert 'menu-whatsapp' not in html and 'class="menu"' not in html  # o <details> antigo saiu
    assert 'Regulamento' in c.get('/regulamento').get_data(as_text=True)

    # WhatsApp do time: configurado no admin, com ou sem o 55; vazio esconde o link
    assert adm.put('/admin/api/configuracoes', data='x').status_code == 415
    r = adm.put('/admin/api/configuracoes', json={'whatsapp': '123'})
    assert r.status_code == 400 and r.get_json()['campo'] == 'whatsapp'
    assert adm.put('/admin/api/configuracoes', json={'whatsapp': '+55 (11) 91234-5678'}).get_json()['success']
    assert 'https://wa.me/5511912345678' in c.get('/dashboard').get_data(as_text=True)
    assert '(11) 91234-5678' in adm.get('/admin/configuracoes').get_data(as_text=True)
    assert anonimo.put('/admin/api/configuracoes', json={'whatsapp': ''}).status_code == 401
    assert adm.put('/admin/api/configuracoes', json={'whatsapp': ''}).get_json()['success']
    assert 'menu-whatsapp' not in c.get('/dashboard').get_data(as_text=True)

    # Dados Pessoais: o pedido de alteração NÃO muda o embaixador até o admin aprovar
    html = c.get('/dados').get_data(as_text=True)
    assert 'value="rita@teste.local"' in html and 'value="(11) 98765-4321"' in html and 'RITAMENU01' in html
    assert c.post('/dados', data='x').status_code == 415
    r = c.post('/dados', json={'email': 'sem-arroba'})
    assert r.status_code == 400 and r.get_json()['campo'] == 'email'
    r = c.post('/dados', json={'email': 'rita@teste.local', 'telefone': '(11) 98765-4321'})
    assert r.status_code == 400 and 'Nenhum dado' in r.get_json()['message']
    corpo = {'email': 'Rita.Nova@teste.local', 'telefone': '(11) 98765-4321', 'nascimento': '02/03/2001',
             'instagram': '@rita.nova', 'nome': 'Outro Nome', 'cpf': '00000000000'}  # nome e CPF são ignorados
    assert c.post('/dados', json=corpo).get_json()['success']
    with m.app.app_context():
        u = m.db.session.get(m.User, rita)
        assert (u.name, u.email, u.instagram, u.cpf) == ('Rita Menu Teste', 'rita@teste.local', None, cpf)
        pendente = m.AlteracaoDados.query.filter_by(user_id=rita, status='pendente').one()
        assert set(pendente.campos) == {'email', 'nascimento', 'instagram'}, pendente.campos  # só o que mudou
    html = c.get('/dados').get_data(as_text=True)
    assert 'Alteração aguardando aprovação' in html and 'rita.nova@teste.local' in html
    assert 'value="02/03/2001"' in html  # o formulário mostra o que foi pedido

    # Reenviar substitui a pendente; cancelar apaga
    assert c.post('/dados', json={**corpo, 'faculdade': 'UFRJ'}).get_json()['success']
    with m.app.app_context():
        assert m.AlteracaoDados.query.filter_by(user_id=rita, status='pendente').count() == 1
    assert c.delete('/dados/alteracao').get_json()['success']
    assert c.delete('/dados/alteracao').status_code == 404
    assert c.post('/dados', json=corpo).get_json()['success']

    # Admin: aba de alterações, selo no menu, comparação na ficha e aprovação
    with m.app.app_context():
        pendente = m.AlteracaoDados.query.filter_by(user_id=rita, status='pendente').one().id
    html = adm.get('/admin/embaixadores').get_data(as_text=True)
    assert '"alteracoes"' in html and 'E-mail, Nascimento, Instagram' in html and 'class="nav-selo"' in html
    html = adm.get(f'/admin/embaixadores/{rita}').get_data(as_text=True)
    assert 'Alteração de dados solicitada' in html and 'rita@teste.local' in html and 'rita.nova@teste.local' in html
    assert anonimo.put(f'/admin/api/alteracoes/{pendente}', json={'decisao': 'aprovado'}).status_code == 401
    assert adm.put(f'/admin/api/alteracoes/{pendente}', json={'decisao': 'talvez'}).status_code == 400
    assert adm.put(f'/admin/api/alteracoes/{pendente}', json={'decisao': 'aprovado'}).get_json()['success']
    assert adm.put(f'/admin/api/alteracoes/{pendente}', json={'decisao': 'recusado'}).status_code == 404
    with m.app.app_context():
        u = m.db.session.get(m.User, rita)
        assert (u.email, u.instagram, str(u.nascimento)) == ('rita.nova@teste.local', 'rita.nova', '2001-03-02')
    assert 'Alteração de dados solicitada' not in adm.get(f'/admin/embaixadores/{rita}').get_data(as_text=True)

    # Recusada: os dados não mudam e o embaixador vê o aviso
    assert c.post('/dados', json={'email': 'recusar@teste.local'}).get_json()['success']
    with m.app.app_context():
        pendente = m.AlteracaoDados.query.filter_by(user_id=rita, status='pendente').one().id
    assert adm.put(f'/admin/api/alteracoes/{pendente}', json={'decisao': 'recusado'}).get_json()['success']
    with m.app.app_context():
        assert m.db.session.get(m.User, rita).email == 'rita.nova@teste.local'
    assert 'Alteração não aprovada' in c.get('/dados').get_data(as_text=True)

    # Card: só o admin envia (PNG/JPG pelos bytes); o embaixador baixa com nome do cupom
    assert c.get('/meu-card').status_code == 404
    url = f'/admin/api/embaixadores/{rita}/card'
    enviar = lambda dados, cabecalho=True: adm.post(url, data={'card': (io.BytesIO(dados), 'card.png')},
                                                    content_type='multipart/form-data',
                                                    headers={'X-Requested-With': 'fetch'} if cabecalho else {})
    assert enviar(PNG, cabecalho=False).status_code == 415
    assert enviar(b'GIF89a' + b'\x00' * 20).status_code == 400
    assert enviar(PNG).get_json()['success']
    r = c.get('/meu-card')
    assert r.status_code == 200 and r.data == PNG
    assert 'attachment' in r.headers['Content-Disposition'] and 'card-embaixamaster-ritamenu01.png' in r.headers['Content-Disposition']
    r.close()
    html = c.get('/campanhas').get_data(as_text=True)
    assert 'href="/meu-card" class="menu-card" download' in html and 'está sendo preparado' not in html
    assert adm.get(f'/admin/embaixadores/{rita}/card').data == PNG
    with m.app.app_context():
        primeiro = m.db.session.get(m.User, rita).card
    assert enviar(JPG).get_json()['success']  # trocar apaga o arquivo anterior
    with m.app.app_context():
        segundo = m.db.session.get(m.User, rita).card
    assert segundo.endswith('.jpg') and not os.path.exists(os.path.join(m.CARDS_DIR, primeiro))

    # Reinício do servidor não apaga o card
    with contextlib.redirect_stdout(sys.stderr):
        m.create_tables()
    with m.app.app_context():
        assert m.db.session.get(m.User, rita).card == segundo

    assert adm.delete(url, headers={'X-Requested-With': 'fetch'}).get_json()['success']
    assert not os.path.exists(os.path.join(m.CARDS_DIR, segundo)) and c.get('/meu-card').status_code == 404

    # Foto do perfil: o embaixador troca pelo app (menu e Dados Pessoais), vale na hora, sem aprovação
    foto = lambda dados, cabecalho=True: c.post('/minha-foto', data={'foto': (io.BytesIO(dados), 'f.png')},
                                                content_type='multipart/form-data',
                                                headers={'X-Requested-With': 'fetch'} if cabecalho else {})
    assert 'Adicionar foto do perfil' in c.get('/campanhas').get_data(as_text=True)
    assert 'Adicionar foto' in c.get('/dados').get_data(as_text=True)
    assert anonimo.post('/minha-foto').status_code == 302
    assert foto(PNG, cabecalho=False).status_code == 415  # formulário forjado de outro site
    assert foto(b'GIF89a' + b'\x00' * 20).status_code == 400
    assert foto(b'').status_code == 400
    with m.app.app_context():  # foto herdada do pedido de cadastro aprovado: o pedido aponta para o mesmo arquivo
        herdada = 'cadastro-menu-teste.png'
        os.makedirs(m.FOTOS_DIR, exist_ok=True)
        open(os.path.join(m.FOTOS_DIR, herdada), 'wb').write(PNG)
        m.db.session.add(m.Cadastro(nome='Rita Menu Teste', endereco='Rua A', cep='01310-100', bairro='Centro',
                                    email='rita@teste.local', cpf=cpf, telefone='11987654321',
                                    nascimento=m.date(2001, 3, 2), faculdade='USP', foto=herdada, status='aprovado',
                                    termos_aceitos_em=m.datetime.now()))
        m.db.session.get(m.User, rita).foto = herdada
        m.db.session.commit()
    assert foto(JPG).get_json()['success']
    with m.app.app_context():
        nova = m.db.session.get(m.User, rita).foto
        assert nova.startswith(f'user-{rita}-') and nova.endswith('.jpg')
        assert m.Cadastro.query.filter_by(cpf=cpf).one().foto is None
    assert not os.path.exists(os.path.join(m.FOTOS_DIR, herdada))
    assert c.get('/minha-foto').data == JPG
    html = c.get('/campanhas').get_data(as_text=True)
    assert 'Trocar foto do perfil' in html and 'menu-foto-pessoa' in html
    assert 'Trocar foto' in c.get('/dados').get_data(as_text=True)
    assert 'id="fotoRemover"' in adm.get(f'/admin/embaixadores/{rita}').get_data(as_text=True)

    # Admin tira a foto inadequada
    url_foto = f'/admin/api/embaixadores/{rita}/foto'
    assert anonimo.delete(url_foto).status_code == 302  # sem corpo JSON, admin_required manda para o login
    assert adm.delete(url_foto).get_json()['success']
    assert adm.delete(url_foto).status_code == 404
    assert not os.path.exists(os.path.join(m.FOTOS_DIR, nova)) and c.get('/minha-foto').status_code == 404
    assert 'id="fotoRemover"' not in adm.get(f'/admin/embaixadores/{rita}').get_data(as_text=True)
    assert foto(PNG).get_json()['success']  # e o embaixador pode mandar outra

    # Admin mostra a foto no lugar da inicial: tabela do dashboard, lista da API, modal, busca e participantes
    foto_admin = f'/admin/embaixadores/{rita}/foto'
    html = adm.get('/admin/dashboard').get_data(as_text=True)
    assert f'<img src="{foto_admin}"' in html and f'{{"id":{rita},"name":"Rita Menu Teste","foto":true,' in html
    assert adm.get(foto_admin).data == PNG
    assert next(u for u in adm.get('/admin/api/users').get_json() if u['id'] == rita)['foto'] is True
    assert adm.get(f'/admin/api/user/{rita}').get_json()['foto'] is True
    assert adm.get('/admin/api/busca?q=Rita Menu').get_json()['embaixadores'][0]['foto'] is True
    with m.app.app_context():
        campanha = m.Campanha.query.first().id
        m.db.session.add(m.InscricaoCampanha(user_id=rita, campanha_id=campanha, status='pendente'))
        m.db.session.commit()
    inscricoes = adm.get(f'/admin/api/campanhas/{campanha}/inscricoes').get_json()
    inscricoes = inscricoes['inscricoes'] if isinstance(inscricoes, dict) else inscricoes
    assert next(i for i in inscricoes if i['user_id'] == rita)['foto'] is True

    # Excluir o embaixador leva o card e as alterações
    assert enviar(PNG).get_json()['success']
    with m.app.app_context():
        arquivo = m.db.session.get(m.User, rita).card
    assert adm.delete(f'/admin/api/user/{rita}').get_json()['success']
    with m.app.app_context():
        assert m.AlteracaoDados.query.filter_by(user_id=rita).count() == 0
    assert not os.path.exists(os.path.join(m.CARDS_DIR, arquivo))

    print('menu: todos os testes passaram')


def main():
    origem = os.path.join(RAIZ, 'database', 'users.db')
    if '--db' in sys.argv:
        origem = sys.argv[sys.argv.index('--db') + 1]
    with tempfile.TemporaryDirectory(prefix='menu_', ignore_cleanup_errors=True) as sandbox:
        shutil.copy2(os.path.join(RAIZ, 'app.py'), sandbox)
        for pasta in ('pages', 'assets', 'images'):
            shutil.copytree(os.path.join(RAIZ, pasta), os.path.join(sandbox, pasta))
        os.makedirs(os.path.join(sandbox, 'database'))
        shutil.copy2(origem, os.path.join(sandbox, 'database', 'users.db'))
        executar(sandbox)


if __name__ == '__main__':
    main()
