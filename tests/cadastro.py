"""Cadastro de novos embaixadores: roda numa CÓPIA isolada do projeto e do banco (como contrato_api.py).

Uso:
    python tests/cadastro.py [--db caminho/para/users.db]
"""
import contextlib
import io
import os
import re
import shutil
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from contrato_api import RAIZ, cpf_valido_livre  # noqa: E402

PNG = b'\x89PNG\r\n\x1a\n' + b'\0' * 64


def executar(sandbox):
    sys.path.insert(0, sandbox)
    with contextlib.redirect_stdout(sys.stderr):
        import app as m
    from werkzeug.security import generate_password_hash

    with m.app.app_context():
        cpf_embaixador = cpf_valido_livre(m, 300000001)
        m.db.session.add(m.User(name='Já Embaixadora', cpf=cpf_embaixador, password=generate_password_hash('x'),
                                coupon='CADASTROTESTE01'))
        m.db.session.commit()
        cpf_novo = cpf_valido_livre(m, 400000001)

    c = m.app.test_client()
    ok = {'nome': '  Maria   da Silva ', 'endereco': 'Rua A', 'numero': '10', 'cep': '01310-100', 'bairro': 'Centro',
          'email': 'Maria@Exemplo.com', 'cpf': cpf_novo.replace('.', '').replace('-', ''),
          'telefone': '(11) 98765-4321', 'nascimento': '17/05/2002', 'faculdade': 'FOUSP', 'semestre': '3',
          'instagram': '@maria.silva', 'termos': True}

    def post(**mudancas):
        return c.post('/cadastro', json={**ok, **mudancas})

    # Páginas públicas e proteção da tela concluída
    assert c.get('/').headers['Location'].endswith('/acesso')  # entrada pela escolha, não pelo login
    assert c.get('/cadastro').status_code == 200
    assert b'href="/cadastro"' in c.get('/acesso').data
    assert b'img/logo-odonto-master.svg' in c.get('/acesso').data  # Figma 97:286
    assert c.get('/cadastro/concluido').headers['Location'].endswith('/cadastro')
    assert c.post('/cadastro/foto', data={'foto': (io.BytesIO(PNG), 'a.png')}).status_code == 403
    assert c.get('/cadastro/foto').status_code == 403  # sem cadastro na sessão
    assert c.post('/cadastro', data=ok).status_code == 415  # formulário forjado (não JSON)

    # Cada regra devolve o campo certo
    for campo, valor in [('nome', ''), ('nome', 'Maria'), ('cep', '123'), ('email', 'maria@'), ('cpf', '11111111111'),
                         ('cpf', '123'), ('telefone', '1234'), ('nascimento', ''), ('nascimento', '2999-01-01'), ('nascimento', '31/02/2002'), ('nascimento', '17/05/02'),
                         ('faculdade', ' '), ('semestre', ''), ('semestre', '0'), ('semestre', '13'), ('semestre', '2.5'),
                         ('instagram', 'maria silva!'), ('termos', False), ('termos', 'true'),
                         ('endereco', 'x' * 201), ('numero', ' '), ('numero', '1' * 11)]:
        r = post(**{campo: valor})
        assert r.status_code == 400 and r.get_json()['campo'] == campo, (campo, valor, r.get_json())

    # CPF de quem já é embaixador
    r = post(cpf=cpf_embaixador)
    assert r.status_code == 409 and r.get_json()['campo'] == 'cpf'

    # Sucesso: dados normalizados e sessão aponta para o pedido
    r = post()
    assert r.status_code == 201 and r.get_json()['redirect'] == '/cadastro/concluido', r.get_json()
    with m.app.app_context():
        p = m.Cadastro.query.filter_by(cpf=cpf_novo).one()
        assert (p.nome, p.cep, p.email, p.telefone, p.instagram, p.status) == \
            ('Maria da Silva', '01310-100', 'maria@exemplo.com', '11987654321', 'maria.silva', 'pendente')
        assert p.numero == '10' and p.semestre == 3 and p.semestre_em == m.hoje_brasil()

        # Semestre avança 1 a cada 6 meses da data informada, com teto em SEMESTRE_MAX
        from datetime import date
        reais = m.hoje_brasil
        try:
            for hoje, esperado in [(date(2026, 3, 10), 3), (date(2026, 9, 9), 3), (date(2026, 9, 10), 4),
                                   (date(2027, 3, 10), 5), (date(2040, 1, 1), m.SEMESTRE_MAX)]:
                m.hoje_brasil = lambda hoje=hoje: hoje
                s = m.SemestreMixin()
                s.semestre_informado, s.semestre_em = 3, date(2026, 3, 10)
                assert s.semestre == esperado, (hoje, s.semestre)
            s.semestre = s.semestre  # reenviar o mesmo valor não reinicia a contagem
            assert s.semestre_em == date(2026, 3, 10)
            s.semestre = 4
            assert (s.semestre_informado, s.semestre_em) == (4, date(2040, 1, 1))
        finally:
            m.hoje_brasil = reais
        assert m.User.query.filter_by(cpf=cpf_novo).first() is None  # não vira embaixador sozinho
        pid = p.id
    assert 'Aguardando confirma' in c.get('/cadastro/concluido').get_data(as_text=True)

    with m.app.app_context():
        assert str(m.Cadastro.query.get(pid).nascimento) == '2002-05-17'

    # Mesmo CPF de novo
    assert post().status_code == 409

    assert c.get('/cadastro/foto').status_code == 404  # cadastro feito, foto ainda não
    # Foto: tipo pelos bytes, tamanho, troca
    def foto(conteudo, nome='f.jpg'):
        return c.post('/cadastro/foto', data={'foto': (io.BytesIO(conteudo), nome)})
    assert foto(b'').status_code == 400
    assert foto(b'<?php echo 1; ?>', 'x.png').status_code == 400
    assert foto(b'\xff\xd8\xff' + b'\0' * (5 * 1024 * 1024)).status_code == 413
    assert foto(b'\xff\xd8\xff\xe0' + b'\0' * 32).get_json()['success']
    assert foto(PNG, 'x.exe').get_json()['success']
    pasta = os.path.join(sandbox, 'database', 'fotos')
    assert os.listdir(pasta) == [f'cadastro-{pid}.png'], os.listdir(pasta)
    with m.app.app_context():
        assert m.Cadastro.query.get(pid).foto == f'cadastro-{pid}.png'

    # A própria pessoa vê a foto (miniatura); sem cache e com o tipo certo
    r = c.get('/cadastro/foto')
    assert r.status_code == 200 and r.data == PNG and r.mimetype == 'image/png', (r.status_code, r.mimetype)
    assert 'no-store' in r.headers['Cache-Control'] and r.headers['X-Content-Type-Options'] == 'nosniff'
    assert 'Foto enviada' in c.get('/cadastro/concluido').get_data(as_text=True)
    assert m.app.test_client().get('/cadastro/foto').status_code == 403  # outra sessão não vê

    # A foto não é servida por nenhuma rota pública
    assert c.get(f'/images/../database/fotos/cadastro-{pid}.png').status_code == 404

    # Admin cria o embaixador com o CPF do pedido: ele herda a foto e o pedido fica aprovado
    with m.app.app_context():
        m.db.session.add(m.Admin(username='cad_admin', email='cad@teste.local',
                                 password=generate_password_hash('senha-admin'), name='Cad'))
        m.db.session.commit()
    adm = m.app.test_client()
    assert adm.post('/admin/login', json={'username': 'cad_admin', 'password': 'senha-admin'}).get_json()['success']
    r = adm.post('/admin/api/user', json={'name': 'Maria da Silva', 'cpf': cpf_novo, 'password': 'senha-maria'})
    assert r.get_json()['success'] and 'foto' not in r.get_json()['user'], r.get_json()  # JSON do admin não muda
    with m.app.app_context():
        assert m.User.query.filter_by(cpf=cpf_novo).one().foto == f'cadastro-{pid}.png'
        assert m.Cadastro.query.get(pid).status == 'aprovado'

    # Embaixadora logada: foto e "Nome Sobrenome" no cabeçalho de todas as telas
    emb = m.app.test_client()
    assert emb.get('/minha-foto').status_code in (302, 401)  # sem login
    assert emb.post('/login', json={'cpf': cpf_novo, 'password': 'senha-maria'}).get_json()['success']
    r = emb.get('/minha-foto')
    assert r.status_code == 200 and r.data == PNG and 'no-cache' in r.headers['Cache-Control']
    def pausada(valor):  # o Recadastro só aparece para quem deve resposta; pausada é o jeito mais curto
        with m.app.app_context():
            m.User.query.filter_by(cpf=cpf_novo).one().ativo = not valor
            m.db.session.commit()
    for url in ('/dashboard', '/recadastro', '/campanhas'):
        pausada(url == '/recadastro')
        html = emb.get(url).get_data(as_text=True)
        assert 'class="perfil' in html and '>Maria Silva</strong>' in html and 'src="/minha-foto"' in html, url
        # Um perfil por página (nome único na transição): saudação grande em Métricas, chip na barra nas demais
        assert html.count('<div class="perfil') == 1, (url, html.count('<div class="perfil'))
        assert ('perfil--grande' in html) == (url == '/dashboard'), url
    pausada(True)
    assert 'class="saudacao">Olá, <strong>Maria Silva</strong>' in emb.get('/recadastro').get_data(as_text=True)
    pausada(False)
    assert 'transicoes.css' in emb.get('/campanhas').get_data(as_text=True)
    assert 'transicoes.css' not in c.get('/cadastro').get_data(as_text=True)  # cadastro não anima

    # Sem foto: iniciais no lugar, e /minha-foto responde 404
    sem = m.app.test_client()
    with m.app.app_context():
        assert m.nome_curto('Maria  da Silva Souza ') == 'Maria Souza' and m.nome_curto('Luana') == 'Luana'
        assert m.iniciais('maria da silva') == 'MS' and m.nome_curto(None) == ''
    assert sem.post('/login', json={'cpf': cpf_embaixador, 'password': 'x'}).get_json()['success']
    html = sem.get('/dashboard').get_data(as_text=True)
    foto = re.search(r'<span class="perfil-foto"[^>]*>(.*?)</span>', html, re.S)
    assert 'minha-foto' not in html and foto and foto.group(1).strip() == 'JE', foto and foto.group(1)
    assert '>Já Embaixadora</strong>' in html
    assert sem.get('/minha-foto').status_code == 404
    print('cadastro: todos os testes passaram')


def main():
    origem = os.path.join(RAIZ, 'database', 'users.db')
    if '--db' in sys.argv:
        origem = sys.argv[sys.argv.index('--db') + 1]
    with tempfile.TemporaryDirectory(prefix='cadastro_', ignore_cleanup_errors=True) as sandbox:
        shutil.copy2(os.path.join(RAIZ, 'app.py'), sandbox)
        for pasta in ('pages', 'assets', 'images'):
            shutil.copytree(os.path.join(RAIZ, pasta), os.path.join(sandbox, pasta))
        os.makedirs(os.path.join(sandbox, 'database'))
        shutil.copy2(origem, os.path.join(sandbox, 'database', 'users.db'))
        executar(sandbox)


if __name__ == '__main__':
    main()
