"""Recadastro do semestre: período aberto pelo admin, bloqueio de quem não respondeu, confirmação com dados
gravados na hora, desativar/voltar, inativar/reativar pelo admin e o regulamento editável.
Roda numa CÓPIA isolada do projeto e do banco.

Uso:
    python tests/recadastro.py [--db caminho/para/users.db]
"""
import contextlib
import json
import os
import re
import shutil
import sys
import tempfile
from datetime import timedelta

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from contrato_api import RAIZ, cpf_valido_livre  # noqa: E402

DADOS = {'email': 'lia@teste.local', 'telefone': '(11) 98765-4321', 'nascimento': '17/05/2002',
         'instagram': '@lia.recad', 'faculdade': 'USP', 'semestre': '2', 'cep': '01310-100', 'bairro': 'Bela Vista',
         'endereco': 'Av. Paulista', 'numero': '1000'}


def executar(sandbox):
    sys.path.insert(0, sandbox)
    with contextlib.redirect_stdout(sys.stderr):
        import app as m
    from werkzeug.security import generate_password_hash

    with m.app.app_context():
        m.Configuracao.query.delete()
        m.db.session.add(m.Admin(username='recad_admin', email='recad@teste.local',
                                 password=generate_password_hash('senha-admin'), name='Recad'))
        cpf = cpf_valido_livre(m, 710000001)
        m.db.session.add(m.User(name='Lia Recadastro Teste', cpf=cpf, password=generate_password_hash('x'),
                                coupon='LIARECAD01', total_sales=10 ** 9, email='antigo@teste.local',
                                telefone='11900000000'))
        cpf_bia = cpf_valido_livre(m, 720000001)  # outra embaixadora: é por ela que se lê o ranking
        m.db.session.add(m.User(name='Bia Ranking Teste', cpf=cpf_bia, password=generate_password_hash('y'),
                                coupon='BIARECAD01', total_sales=0))
        m.db.session.commit()
        lia = m.User.query.filter_by(cpf=cpf).one().id
        bia = m.User.query.filter_by(cpf=cpf_bia).one().id
        m.db.session.add(m.UserHistory(user_id=lia, delta_total_sales=10 ** 9, delta_total_lists=0))  # Top 3 é do ano
        m.db.session.commit()
        assert m.db.session.get(m.User, lia).ativo is True  # padrão da coluna nova

    c = m.app.test_client()
    assert c.post('/login', json={'cpf': cpf, 'password': 'x'}).get_json()['success']
    adm = m.app.test_client()
    assert adm.post('/admin/login', json={'username': 'recad_admin', 'password': 'senha-admin'}).get_json()['success']
    b = m.app.test_client()
    assert b.post('/login', json={'cpf': cpf_bia, 'password': 'y'}).get_json()['success']
    top3 = lambda: [p['name'] for p in b.get('/api/ranking/top3').get_json()]

    def lista_admin():  # o JSON que a lista de embaixadores recebe embutido na página
        html = adm.get('/admin/embaixadores').get_data(as_text=True)
        return json.loads(re.search(r'id="dadosEmbaixadores" type="application/json">(.*?)</script>', html, re.S).group(1))

    # Sem período: nada bloqueia, e o Recadastro manda de volta para Métricas
    assert c.get('/dashboard').status_code == 200
    assert c.get('/recadastro').headers['Location'].endswith('/dashboard')
    assert c.post('/recadastro', json={'resposta': 'continuar', **DADOS, 'termos': True}).status_code == 409
    assert top3()[0] == 'Lia Recadastro Teste'

    # Admin abre o período (validações primeiro)
    assert adm.post('/admin/api/recadastro', data='x').status_code == 415
    hoje = m.hoje_brasil()
    prazo = (hoje + timedelta(days=30)).strftime('%d/%m/%Y')
    r = adm.post('/admin/api/recadastro', json={'nome': '', 'fim': prazo})
    assert r.status_code == 400 and r.get_json()['campo'] == 'nome'
    r = adm.post('/admin/api/recadastro', json={'nome': '2027.1', 'fim': (hoje - timedelta(days=1)).strftime('%d/%m/%Y')})
    assert r.status_code == 400 and r.get_json()['campo'] == 'fim'
    r = adm.post('/admin/api/recadastro', json={'nome': '2027.1', 'fim': '31-12-2027'})
    assert r.status_code == 400 and r.get_json()['campo'] == 'fim'
    assert adm.post('/admin/api/recadastro', json={'nome': '2027.1', 'fim': prazo}).status_code == 201
    assert adm.post('/admin/api/recadastro', json={'nome': '2027.2', 'fim': prazo}).status_code == 409
    with m.app.app_context():
        periodo = m.periodo_aberto().id
        m.db.session.add(m.RespostaRecadastro(user_id=bia, periodo_id=periodo, resposta='continuar'))
        m.db.session.commit()
    html = adm.get('/admin/configuracoes').get_data(as_text=True)
    assert 'Recadastro 2027.1' in html and prazo in html and 'Encerrar agora' in html

    # Quem não respondeu: páginas vão para o Recadastro, chamadas JSON recebem 403; o livre continua livre
    for url in ('/dashboard', '/campanhas', '/dados', '/meu-card'):
        r = c.get(url)
        assert r.status_code == 302 and r.headers['Location'].endswith('/recadastro'), url
    r = c.post('/campanhas/1/inscricao', json={})
    assert r.status_code == 403 and r.get_json()['redirect'] == '/recadastro'
    assert c.get('/api/user', headers={'X-Requested-With': 'fetch'}).status_code == 403
    assert c.get('/regulamento').status_code == 200
    html = c.get('/recadastro').get_data(as_text=True)
    assert 'no semestre 2027.1' in html and 'value="antigo@teste.local"' in html and 'Li e aceito o regulamento' in html
    assert 'Desativar cadastro por enquanto' in html and 'class="nav-inferior" aria-label="Navegação principal" hidden' in html
    assert 'href="/dados"' not in html  # menu lateral sem Dados Pessoais enquanto bloqueado

    # Alteração pendente em Dados Pessoais aparece no formulário e é substituída pelo recadastro
    with m.app.app_context():
        m.db.session.add(m.AlteracaoDados(user_id=lia, dados=json.dumps({'faculdade': 'UNIFESP'})))
        m.db.session.commit()
    assert 'value="UNIFESP"' in c.get('/recadastro').get_data(as_text=True)

    # Continuar: validações do cadastro, campos obrigatórios e aceite
    assert c.post('/recadastro', data='x').status_code == 415
    assert c.post('/recadastro', json={'resposta': 'talvez'}).status_code == 400
    r = c.post('/recadastro', json={'resposta': 'continuar', **DADOS, 'email': 'sem-arroba', 'termos': True})
    assert r.status_code == 400 and r.get_json()['campo'] == 'email'
    r = c.post('/recadastro', json={'resposta': 'continuar', **DADOS, 'bairro': '', 'termos': True})
    assert r.status_code == 400 and r.get_json()['campo'] == 'bairro'
    r = c.post('/recadastro', json={'resposta': 'continuar', **DADOS, 'instagram': ''})
    assert r.status_code == 400 and r.get_json()['campo'] == 'termos'
    r = c.post('/recadastro', json={'resposta': 'continuar', **DADOS, 'termos': 'on'})  # só true vale
    assert r.status_code == 400 and r.get_json()['campo'] == 'termos'
    with m.app.app_context():
        assert m.db.session.get(m.User, lia).email == 'antigo@teste.local'  # nada gravado nos erros

    corpo = {'resposta': 'continuar', **DADOS, 'termos': True, 'nome': 'Outro Nome', 'cpf': '00000000000'}
    r = c.post('/recadastro', json=corpo)
    assert r.get_json() == {'success': True, 'redirect': '/dashboard?recadastro=ok'}, r.get_json()
    with m.app.app_context():
        u = m.db.session.get(m.User, lia)
        assert (u.name, u.cpf, u.email, u.telefone, u.instagram, u.cep) == (
            'Lia Recadastro Teste', cpf, 'lia@teste.local', '11987654321', 'lia.recad', '01310-100')
        assert str(u.nascimento) == '2002-05-17' and u.ativo
        assert m.AlteracaoDados.query.filter_by(user_id=lia, status='pendente').count() == 0
        resposta = m.RespostaRecadastro.query.filter_by(user_id=lia).one()
        assert resposta.periodo_id == periodo and resposta.resposta == 'continuar' and resposta.termos_aceitos_em
        assert resposta.linhas['E-mail'] == ['antigo@teste.local', 'lia@teste.local']
        assert resposta.linhas['Telefone'] == ['(11) 90000-0000', '(11) 98765-4321']
    assert c.get('/dashboard').status_code == 200 and c.get('/campanhas').status_code == 200
    assert c.get('/recadastro').headers['Location'].endswith('/dashboard')
    r = c.post('/recadastro', json=corpo)  # segundo envio (clique duplo) não duplica
    assert r.status_code == 409 and r.get_json()['redirect'] == '/dashboard'
    with m.app.app_context():
        assert m.RespostaRecadastro.query.filter_by(user_id=lia).count() == 1

    # Admin vê: aba Recadastro, contadores, ficha com o antes → depois
    assert 'data-aba="recadastro"' in adm.get('/admin/embaixadores?aba=recadastro').get_data(as_text=True)
    linha = next(p for p in lista_admin()['recadastro'] if p['id'] == lia)
    assert linha['situacao'] == 'confirmou' and 'E-mail' in linha['campos'] and linha['respondido_em']
    assert 'antigo@teste.local → lia@teste.local' in adm.get(f'/admin/embaixadores/{lia}').get_data(as_text=True)
    with m.app.app_context():
        contagem = m.contagem_recadastro(m.db.session.get(m.PeriodoRecadastro, periodo))
        assert contagem['confirmou'] >= 1

    # Admin troca o prazo e encerra; depois do período, ninguém fica bloqueado por falta de resposta
    assert adm.put(f'/admin/api/recadastro/{periodo}', json={'fim': 'x'}).status_code == 400
    novo = (hoje + timedelta(days=45)).strftime('%d/%m/%Y')
    assert adm.put(f'/admin/api/recadastro/{periodo}', json={'fim': novo}).get_json()['success']
    assert novo in adm.get('/admin/configuracoes').get_data(as_text=True)

    # Desativar: sai do ranking, fica preso no Recadastro, volta por ele (mesmo fora de período)
    assert c.post('/recadastro', json={'resposta': 'desativar'}).status_code == 409  # já respondeu e está ativo
    with m.app.app_context():
        m.RespostaRecadastro.query.filter_by(user_id=lia).delete()  # simula quem ainda não respondeu
        m.db.session.commit()
    r = c.post('/recadastro', json={'resposta': 'desativar'})
    assert r.get_json() == {'success': True, 'redirect': '/recadastro'}
    assert c.post('/recadastro', json={'resposta': 'desativar'}).status_code == 409
    assert 'Lia Recadastro Teste' not in top3()
    assert c.get('/dashboard').headers['Location'].endswith('/recadastro')
    html = c.get('/recadastro').get_data(as_text=True)
    assert 'Seu cadastro está pausado' in html and 'Desativar cadastro por enquanto' not in html
    assert adm.put(f'/admin/api/recadastro/{periodo}', json={'encerrar': True}).get_json()['success']
    with m.app.app_context():
        p = m.db.session.get(m.PeriodoRecadastro, periodo)
        assert m.periodo_aberto() is None and p.inicio <= p.fim
    assert 'Abrir recadastro' in adm.get('/admin/configuracoes').get_data(as_text=True)
    assert c.get('/dashboard').headers['Location'].endswith('/recadastro')  # inativo continua preso
    html = c.get('/recadastro').get_data(as_text=True)
    assert 'para voltar' in html
    assert c.post('/recadastro', json={'resposta': 'continuar', **DADOS, 'termos': True}).get_json()['success']
    with m.app.app_context():
        volta = m.RespostaRecadastro.query.filter_by(user_id=lia).order_by(m.RespostaRecadastro.id.desc()).first()
        assert volta.periodo_id is None and volta.mudancas is None and m.db.session.get(m.User, lia).ativo
    assert c.get('/dashboard').status_code == 200 and top3()[0] == 'Lia Recadastro Teste'

    # Admin inativa e reativa à mão
    assert adm.put(f'/admin/api/embaixadores/{lia}/ativo', data='x').status_code == 415
    assert adm.put(f'/admin/api/embaixadores/{lia}/ativo', json={'ativo': 'nao'}).status_code == 400
    assert adm.put('/admin/api/embaixadores/999999/ativo', json={'ativo': False}).status_code == 404
    assert adm.put(f'/admin/api/embaixadores/{lia}/ativo', json={'ativo': False}).get_json()['success']
    assert c.get('/campanhas').headers['Location'].endswith('/recadastro')
    html = adm.get(f'/admin/embaixadores/{lia}').get_data(as_text=True)
    assert 'Reativar' in html and '>Inativo</span>' in html
    assert next(p for p in lista_admin()['embaixadores'] if p['id'] == lia)['ativo'] is False
    assert adm.put(f'/admin/api/embaixadores/{lia}/ativo', json={'ativo': True}).get_json()['success']
    assert c.get('/campanhas').status_code == 200
    anonimo = m.app.test_client()
    assert anonimo.put(f'/admin/api/embaixadores/{lia}/ativo', json={'ativo': False}).status_code == 401
    assert anonimo.post('/admin/api/recadastro', json={'nome': 'x', 'fim': prazo}).status_code == 401

    # Regulamento: o admin salva o oficial; cadastro, recadastro e menu passam a mostrá-lo
    assert 'Texto de demonstração' in c.get('/regulamento').get_data(as_text=True)
    oficial = 'Regulamento oficial.\n' + 'Regra ' * 200  # passa dos 500 caracteres da coluna antiga
    assert adm.put('/admin/api/configuracoes', json={'regulamento': oficial}).get_json()['success']
    for cliente, url in ((c, '/regulamento'), (m.app.test_client(), '/cadastro')):
        assert 'Regulamento oficial.' in cliente.get(url).get_data(as_text=True), url
    assert adm.put('/admin/api/configuracoes', json={'regulamento': 'x' * 20001}).status_code == 400
    with m.app.app_context():
        assert m.configuracao('whatsapp_time') is None  # salvar o regulamento não mexe no WhatsApp
    assert adm.put('/admin/api/configuracoes', json={'regulamento': ''}).get_json()['success']
    assert 'Texto de demonstração' in c.get('/regulamento').get_data(as_text=True)

    # Boot de novo (create_tables) mantém ativo e respostas; excluir o embaixador apaga as respostas
    with m.app.app_context():
        m.db.session.get(m.User, lia).ativo = False
        m.db.session.commit()
    with contextlib.redirect_stdout(sys.stderr):
        m.create_tables()
    with m.app.app_context():
        assert m.db.session.get(m.User, lia).ativo is False
        assert m.RespostaRecadastro.query.filter_by(user_id=lia).count() >= 1
    assert adm.delete(f'/admin/api/user/{lia}').get_json()['success']
    with m.app.app_context():
        assert m.RespostaRecadastro.query.filter_by(user_id=lia).count() == 0

    assert adm.delete(f'/admin/api/user/{bia}').get_json()['success']
    print('recadastro: todos os testes passaram')


def main():
    origem = os.path.join(RAIZ, 'database', 'users.db')
    if '--db' in sys.argv:
        origem = sys.argv[sys.argv.index('--db') + 1]
    with tempfile.TemporaryDirectory(prefix='recadastro_', ignore_cleanup_errors=True) as sandbox:
        shutil.copy2(os.path.join(RAIZ, 'app.py'), sandbox)
        for pasta in ('pages', 'assets', 'images'):
            shutil.copytree(os.path.join(RAIZ, pasta), os.path.join(sandbox, pasta))
        os.makedirs(os.path.join(sandbox, 'database'))
        shutil.copy2(origem, os.path.join(sandbox, 'database', 'users.db'))
        executar(sandbox)


if __name__ == '__main__':
    main()
