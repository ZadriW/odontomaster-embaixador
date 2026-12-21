"""Jornada integrada: um embaixador passa por todas as funcionalidades novas em sequência, e cada passo
é conferido dos dois lados (app do embaixador e admin). Os outros testes cobrem cada parte isolada.
Roda numa CÓPIA isolada do projeto e do banco.

Pedido de cadastro → liberação no admin → login → lista registrada (vendas, ranking, histórico) →
campanha (inscrição, aprovação, vídeo, encerramento) → dados pessoais com aprovação → recadastro do
semestre (bloqueio, dados gravados, desativar e voltar) → foto → card →
WhatsApp → busca → edição → exclusão (limpa inscrições, arquivos e pedido).

Uso:
    python tests/jornada.py [--db caminho/para/users.db]
"""
import contextlib
import io
import os
import re
import shutil
import sys
import tempfile
from datetime import timedelta

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from contrato_api import RAIZ, cpf_valido_livre  # noqa: E402

PNG = b'\x89PNG\r\n\x1a\n' + b'\x00' * 64
JPG = b'\xff\xd8\xff\xe0' + b'\x00' * 64
MP4 = b'\x00\x00\x00\x18ftypmp42' + b'\x00' * 64
FETCH = {'X-Requested-With': 'fetch'}


def executar(sandbox):
    sys.path.insert(0, sandbox)
    with contextlib.redirect_stdout(sys.stderr):
        import app as m
    from werkzeug.security import generate_password_hash
    # Chave da sessão: aleatória e guardada fora do git, nunca um texto fixo do código
    with open(os.path.join(sandbox, '.secret_key')) as f:
        assert m.app.secret_key == f.read().strip() and len(m.app.secret_key) == 64

    with m.app.app_context():
        m.AlteracaoDados.query.delete()
        m.Configuracao.query.delete()
        m.db.session.add(m.Admin(username='jornada_admin', email='jornada@teste.local',
                                 password=generate_password_hash('senha-admin'), name='Jornada'))
        m.db.session.commit()
        cpf = cpf_valido_livre(m, 700000001)
        hoje = m.hoje_brasil()
        aguardando_antes = m.pedidos_aguardando()

    adm = m.app.test_client()
    assert adm.post('/admin/login', json={'username': 'jornada_admin', 'password': 'senha-admin'}).get_json()['success']

    def selo():  # número do selo amarelo em Embaixadores
        with m.app.app_context():
            return m.pedidos_aguardando()

    # 1. Pedido "Quero ser Embaixador" com foto → aparece no admin, com o selo do menu
    visitante = m.app.test_client()
    r = visitante.post('/cadastro', json={
        'nome': 'Jéssica Jornada', 'endereco': 'Rua B', 'numero': '20', 'cep': '01310-100', 'bairro': 'Centro',
        'email': 'jessica@teste.local', 'cpf': cpf.replace('.', '').replace('-', ''), 'telefone': '(11) 91234-5678',
        'nascimento': '10/03/2001', 'faculdade': 'FOUSP', 'semestre': '4', 'instagram': '@jessica', 'termos': True})
    assert r.status_code in (200, 201) and r.get_json()['success'], r.get_json()
    assert visitante.post('/cadastro/foto', data={'foto': (io.BytesIO(PNG), 'f.png')},
                          content_type='multipart/form-data').status_code in (200, 302)
    assert selo() == aguardando_antes + 1
    pagina = adm.get('/admin/embaixadores').get_data(as_text=True)
    assert 'ssica Jornada' in pagina and 'class="nav-selo"' in pagina  # nome vai em JSON (é → é)

    # 2. Liberar acesso: vira embaixador, herda foto e contato, pedido sai da fila
    r = adm.post('/admin/api/user', json={'name': 'Jéssica Jornada', 'cpf': cpf, 'password': 'senha-jessica'}).get_json()
    assert r['success'], r
    with m.app.app_context():
        u = m.User.query.filter_by(cpf=cpf).one()
        uid, cupom = u.id, u.coupon
        assert re.fullmatch(r'ODONTOJESSICAJ\d\d', cupom), cupom  # sem acento nem espaço
        assert u.foto and u.email == 'jessica@teste.local' and u.faculdade == 'FOUSP'
        assert m.Cadastro.query.filter_by(cpf=cpf).one().status == 'aprovado'
    assert selo() == aguardando_antes

    # 3. Login do embaixador: Métricas com o próprio cupom, zerado
    emb = m.app.test_client()
    assert emb.post('/login', json={'cpf': cpf, 'password': 'senha-jessica'}).get_json()['success']
    assert emb.get('/dashboard').status_code == 200
    eu = emb.get('/api/user').get_json()
    assert eu['totalSales'] == 0 and eu['totalLists'] == 0, eu
    assert emb.get('/api/user/coupon').get_json()['coupon'] == cupom

    # 4. Admin registra uma lista: vendas, listas, histórico e ranking mudam para o embaixador
    r = adm.post(f'/admin/api/user/{uid}/list',
                 json={'name': 'Lista Jornada', 'value': 99999999.5, 'invoice_number': 'NF-J1'}).get_json()
    assert r['success'], r
    eu = emb.get('/api/user').get_json()
    assert eu['totalSales'] == 99999999.5 and eu['totalLists'] == 1, eu
    historico = adm.get(f'/admin/api/user/{uid}/history').get_data(as_text=True)
    assert 'Lista Jornada' in historico and 'NF-J1' in historico
    assert emb.get('/api/ranking/top3').get_json()[0]['name'] == 'Jéssica Jornada'
    lista_admin = {x['id']: x for x in adm.get('/admin/api/users').get_json()}
    assert lista_admin[uid]['total_sales'] == 99999999.5

    # 5. Campanha: admin cria ativa → embaixador vê, pede para participar → admin aprova → vídeo → admin baixa
    base = {'titulo': 'Campanha Jornada', 'resumo': 'Mostre seu kit', 'premio': 'Kit Clínico', 'tarefa': '1 Reels',
            'descricao': 'Regras.', 'rede': 'instagram',
            'inicio': hoje.isoformat(), 'fim': (hoje + timedelta(days=10)).isoformat(), 'vagas': 5}
    r = adm.post('/admin/api/campanhas', json=base).get_json()
    assert r['success'], r
    cid = r['campanha']['id'] if 'campanha' in r else r['id']
    assert f'/campanhas/{cid}"' in emb.get('/campanhas').get_data(as_text=True)
    assert emb.post(f'/campanhas/{cid}/inscricao', json={}).get_json()['success']
    assert 'Solicitação enviada' in emb.get(f'/campanhas/{cid}').get_data(as_text=True)
    inscricoes = adm.get(f'/admin/api/campanhas/{cid}/inscricoes').get_json()
    inscricao = next(i for i in inscricoes if i['user_id'] == uid)
    assert inscricao['status'] == 'pendente'
    assert adm.put(f'/admin/api/inscricoes/{inscricao["id"]}', json={'status': 'aprovado'}).get_json()['success']
    pagina = emb.get(f'/campanhas/{cid}').get_data(as_text=True)
    assert 'Você está participando' in pagina
    minhas = emb.get('/campanhas').get_data(as_text=True).split('id="abertasTitulo"')[0]
    assert f'/campanhas/{cid}"' in minhas
    r = emb.post(f'/campanhas/{cid}/video', data={'video': (io.BytesIO(MP4), 'meu.mp4')},
                 headers=FETCH, content_type='multipart/form-data')
    assert r.status_code == 200 and r.get_json()['success'], r.get_data(as_text=True)
    # Figma 72:229: agradecimento + texto da campanha; "Conversar com o time" só com WhatsApp configurado
    pagina = emb.get(f'/campanhas/{cid}').get_data(as_text=True)
    assert 'Obrigada por participar!' in pagina and 'Regras.' in pagina and 'botao-whatsapp' not in pagina
    assert adm.put('/admin/api/configuracoes', json={'whatsapp': '(11) 91234-5678'}).get_json()['success']
    pagina = emb.get(f'/campanhas/{cid}').get_data(as_text=True)
    from urllib.parse import unquote
    link = re.search(r'href="(https://wa\.me/5511912345678\?text=[^"]+)" class="botao botao-largo botao-video botao-whatsapp"', pagina)
    assert link, pagina[-1500:]
    assert unquote(link.group(1).split('text=')[1]) == 'Olá! Sou Jéssica Jornada. Já enviei meu vídeo da Campanha Jornada!'
    assert 'href="https://wa.me/5511912345678"' in pagina  # o menu continua sem mensagem pronta
    assert adm.put('/admin/api/configuracoes', json={'whatsapp': ''}).get_json()['success']
    baixado = adm.get(f'/admin/inscricoes/{inscricao["id"]}/video')
    assert baixado.status_code == 200 and baixado.data == MP4
    baixado.close()  # download terminado solta o arquivo (no Windows, aberto ele não pode ser apagado)
    with m.app.app_context():
        arquivo_video = os.path.join(sandbox, 'database', 'videos', m.db.session.get(m.InscricaoCampanha, inscricao['id']).video)
    assert os.path.exists(arquivo_video)
    embaixadores = adm.get('/admin/embaixadores').get_data(as_text=True)
    assert 'Campanha Jornada' in adm.get(f'/admin/embaixadores/{uid}').get_data(as_text=True)
    assert '"campanhas": 1' in embaixadores.replace("'", '"') or '"campanhas":1' in embaixadores.replace(' ', '')

    # Campanha acaba: quem participou com vídeo vê "Campanha encerrada!" e ela vai para o fim de "Minhas campanhas"
    ontem = (hoje - timedelta(days=1)).isoformat()
    r = adm.put(f'/admin/api/campanhas/{cid}', json={**base, 'inicio': (hoje - timedelta(days=5)).isoformat(), 'fim': ontem})
    assert r.get_json()['success'], r.get_json()
    assert 'Campanha encerrada!' in emb.get(f'/campanhas/{cid}').get_data(as_text=True)
    assert 'Encerrada' in emb.get('/campanhas').get_data(as_text=True)

    # 6. Dados pessoais: o embaixador pede, só vale quando o admin aprova; o selo conta o pedido
    assert emb.post('/dados', json={'email': 'jessica.nova@teste.local', 'telefone': '(11) 97777-6666'}).get_json()['success']
    assert selo() == aguardando_antes + 1
    with m.app.app_context():
        assert m.db.session.get(m.User, uid).email == 'jessica@teste.local'  # ainda não valeu
        alteracao = m.AlteracaoDados.query.filter_by(user_id=uid, status='pendente').one().id
    assert adm.put(f'/admin/api/alteracoes/{alteracao}', json={'decisao': 'aprovado'}).get_json()['success']
    assert 'jessica.nova@teste.local' in adm.get(f'/admin/embaixadores/{uid}').get_data(as_text=True)
    assert 'jessica.nova@teste.local' in emb.get('/dados').get_data(as_text=True)
    assert selo() == aguardando_antes

    # 6b. Recadastro: admin abre o período → o app só mostra o Recadastro → confirmar grava os dados na hora
    prazo = (m.hoje_brasil() + timedelta(days=20)).strftime('%d/%m/%Y')
    assert adm.post('/admin/api/recadastro', json={'nome': 'Jornada', 'fim': prazo}).status_code == 201
    assert emb.get('/campanhas').headers['Location'].endswith('/recadastro')
    assert 'value="jessica.nova@teste.local"' in emb.get('/recadastro').get_data(as_text=True)
    corpo = {'resposta': 'continuar', 'email': 'jessica.nova@teste.local', 'telefone': '(11) 97777-6666',
             'nascimento': '10/10/2000', 'faculdade': 'UFRJ', 'semestre': '6', 'cep': '20000-000', 'bairro': 'Centro',
             'endereco': 'Rua da Jornada', 'numero': 'S/N', 'instagram': '', 'termos': True}
    assert emb.post('/recadastro', json=corpo).get_json()['success']
    with m.app.app_context():
        assert m.db.session.get(m.User, uid).faculdade == 'UFRJ'
    assert emb.get('/campanhas').status_code == 200
    assert 'Faculdade:' in adm.get(f'/admin/embaixadores/{uid}').get_data(as_text=True)
    # Pausa: o admin continua vendo a embaixadora e a reativa à mão; encerrar o período libera o app
    with m.app.app_context():
        m.RespostaRecadastro.query.filter_by(user_id=uid).delete()
        m.db.session.commit()
    assert emb.post('/recadastro', json={'resposta': 'desativar'}).get_json()['success']
    assert any(u['id'] == uid for u in adm.get('/admin/api/users').get_json())
    assert adm.put(f'/admin/api/embaixadores/{uid}/ativo', json={'ativo': True}).get_json()['success']
    with m.app.app_context():
        periodo = m.periodo_aberto().id
    assert adm.put(f'/admin/api/recadastro/{periodo}', json={'encerrar': True}).get_json()['success']
    assert emb.get('/dashboard').status_code == 200  # reativada e sem período: tudo liberado

    # 7. Foto pelo app: vale na hora, o admin vê a mesma e pode remover
    r = emb.post('/minha-foto', data={'foto': (io.BytesIO(JPG), 'f.jpg')}, headers=FETCH, content_type='multipart/form-data')
    assert r.get_json()['success'], r.get_data(as_text=True)
    assert emb.get('/minha-foto').data == JPG == adm.get(f'/admin/embaixadores/{uid}/foto').data
    assert adm.delete(f'/admin/api/embaixadores/{uid}/foto').get_json()['success']
    assert emb.get('/minha-foto').status_code == 404

    # 8. Card: admin envia, o embaixador baixa pelo menu
    assert 'data-aviso=' in emb.get('/regulamento').get_data(as_text=True)  # sem card: aviso no menu
    r = adm.post(f'/admin/api/embaixadores/{uid}/card', data={'card': (io.BytesIO(PNG), 'card.png')},
                 headers=FETCH, content_type='multipart/form-data')
    assert r.get_json()['success'], r.get_data(as_text=True)
    assert emb.get('/meu-card').data == PNG
    assert 'href="/meu-card"' in emb.get('/regulamento').get_data(as_text=True)

    # 9. WhatsApp do time: configurado no admin, aparece no menu do app
    assert adm.put('/admin/api/configuracoes', json={'whatsapp': '(11) 91234-5678'}).get_json()['success']
    assert 'wa.me/5511912345678' in emb.get('/dashboard').get_data(as_text=True)

    # 10. Busca do admin acha a pessoa sem acento e a campanha
    busca = adm.get('/admin/api/busca?q=jessica jornada').get_json()
    assert any(e['id'] == uid for e in busca['embaixadores']), busca
    assert any(c['id'] == cid for c in adm.get('/admin/api/busca?q=campanha jornada').get_json()['campanhas'])

    # 11. Edição pelo admin (cupom) e meta única de Configurações chegam ao app
    r = adm.put(f'/admin/api/user/{uid}', json={'total_sales': 99999999.5, 'total_lists': 1, 'goal': 1, 'coupon': 'JORNADANOVO'})
    assert r.get_json()['success'] and r.get_json()['user']['goal'] == 50000, r.get_json()  # goal individual é ignorado
    assert emb.get('/api/user/coupon').get_json()['coupon'] == 'JORNADANOVO'
    assert 'Sua meta: <span class="meta-valor">R$ 50.000</span>' in emb.get('/dashboard').get_data(as_text=True)
    for ruim in (0, -5, 'abc', None, float('inf')):
        r = adm.put('/admin/api/configuracoes', json={'meta': ruim})
        assert r.status_code == 400 and r.get_json()['campo'] == 'meta', ruim
    assert adm.put('/admin/api/configuracoes', json={'meta': 80000.5}).get_json()['success']
    assert 'R$ 80.000,50</span>' in emb.get('/dashboard').get_data(as_text=True)
    assert '"goal": 80000.5' in emb.get('/dashboard').get_data(as_text=True)  # o percentual usa a meta nova
    assert 'value="80.000,50"' in adm.get('/admin/configuracoes').get_data(as_text=True)
    assert 'editGoal' not in adm.get('/admin/dashboard').get_data(as_text=True)
    assert all(u['goal'] == 80000.5 for u in adm.get('/admin/api/users').get_json())

    # Arquivo preso (download em andamento, antivírus) não pode virar "Erro ao excluir" depois do commit
    preso = os.path.join(sandbox, 'database', 'preso.tmp')
    with open(preso, 'wb') as f:
        f.write(b'x')
        m.apagar_arquivo(os.path.dirname(preso), 'preso.tmp')  # no Windows falha por dentro e só registra
    m.apagar_arquivo(os.path.dirname(preso), 'nao-existe.tmp')

    # 12. Exclusão: some do app e da busca; inscrição, vídeo, card e pedido vão junto
    r = adm.delete(f'/admin/api/user/{uid}').get_json()
    assert r['success'], r
    assert emb.get('/api/user').status_code in (302, 401)
    assert not adm.get('/admin/api/busca?q=jessica jornada').get_json()['embaixadores']
    assert not os.path.exists(arquivo_video)
    with m.app.app_context():
        assert not m.InscricaoCampanha.query.filter_by(user_id=uid).count()
        assert not m.Cadastro.query.filter_by(cpf=cpf).count()
        assert not m.RespostaRecadastro.query.filter_by(user_id=uid).count()
        m.db.engine.dispose()


def main():
    origem = os.path.join(RAIZ, 'database', 'users.db')
    if '--db' in sys.argv:
        origem = sys.argv[sys.argv.index('--db') + 1]
    os.environ.pop('DATABASE_URL', None)
    with tempfile.TemporaryDirectory(prefix='jornada_', ignore_cleanup_errors=True) as sandbox:
        shutil.copy2(os.path.join(RAIZ, 'app.py'), sandbox)
        for pasta in ('pages', 'assets', 'images'):
            shutil.copytree(os.path.join(RAIZ, pasta), os.path.join(sandbox, pasta))
        os.makedirs(os.path.join(sandbox, 'database'))
        shutil.copy2(origem, os.path.join(sandbox, 'database', 'users.db'))
        executar(sandbox)
    print('jornada: todos os passos passaram')


if __name__ == '__main__':
    main()
