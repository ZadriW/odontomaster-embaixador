"""Campanhas: inscrição do embaixador e gestão no admin. Roda numa CÓPIA isolada do projeto e do banco.

Uso:
    python tests/campanhas.py [--db caminho/para/users.db]
"""
import contextlib
import os
import shutil
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from contrato_api import RAIZ, cpf_valido_livre  # noqa: E402


def executar(sandbox):
    sys.path.insert(0, sandbox)
    with contextlib.redirect_stdout(sys.stderr):
        import app as m
    from werkzeug.security import generate_password_hash

    from datetime import timedelta

    with m.app.app_context():
        # A cópia do banco pode já ter campanhas: o teste usa as suas, com datas conhecidas
        m.InscricaoCampanha.query.delete()
        m.Campanha.query.delete()
        hoje = m.hoje_brasil()
        for dias_inicio, dias_fim in ((0, 30), (-5, 10), (10, 40), (-40, -1)):  # 1 e 2 ativas, 3 pendente, 4 encerrada
            m.db.session.add(m.Campanha(**m.CAMPANHA_DEMO, inicio=hoje + timedelta(days=dias_inicio),
                                        fim=hoje + timedelta(days=dias_fim)))
        m.db.session.commit()
        c1, c2, c3, c4 = [x.id for x in m.Campanha.query.order_by(m.Campanha.id)]
        assert [m.db.session.get(m.Campanha, i).situacao for i in (c1, c2, c3, c4)] == \
            ['ativa', 'ativa', 'pendente', 'encerrada']

        cpf = cpf_valido_livre(m, 500000001)
        m.db.session.add(m.User(name='Luana Campanha', cpf=cpf, password=generate_password_hash('x'),
                                coupon='CAMPANHATESTE01'))
        m.db.session.commit()

    anonimo = m.app.test_client()
    assert anonimo.post(f'/campanhas/{c1}/inscricao', json={}).status_code == 401

    c = m.app.test_client()
    assert c.post('/login', json={'cpf': cpf, 'password': 'x'}).get_json()['success']

    # Antes: botão e janela de confirmação, sem "Solicitação enviada" visível
    html = c.get(f'/campanhas/{c1}').get_data(as_text=True)
    assert 'id="queroParticipar"' in html and 'id="confirmarInscricao"' in html
    assert html.count('Solicitação enviada') == 1 and '<template id="modeloEnviado">' in html  # só no modelo

    # Badge de tarefa: logo do Instagram só quando a campanha é postada lá
    assert 'class="tarefa tarefa--instagram"' in html and 'img/instagram-circulo.svg' in html
    with m.app.app_context():
        m.db.session.get(m.Campanha, c2).rede = None
        m.db.session.commit()
    html2 = c.get(f'/campanhas/{c2}').get_data(as_text=True)
    assert '<p class="tarefa">' in html2 and 'instagram-circulo' not in html2

    # Só as ativas aparecem na lista; pendente e encerrada não abrem nem aceitam inscrição
    lista = c.get('/campanhas').get_data(as_text=True)
    assert all(f'/campanhas/{i}"' in lista for i in (c1, c2)) and 'chip--solicitado' not in lista
    assert not any(f'/campanhas/{i}"' in lista for i in (c3, c4))
    for fechada in (c3, c4):
        assert c.get(f'/campanhas/{fechada}').status_code == 404
        assert c.post(f'/campanhas/{fechada}/inscricao', json={}).status_code == 409

    assert c.post(f'/campanhas/{c1}/inscricao', data={}).status_code == 415  # formulário forjado (não JSON)
    assert c.post(f'/campanhas/{c4 + 99}/inscricao', json={}).status_code == 404
    for _ in range(2):  # repetir não duplica
        r = c.post(f'/campanhas/{c1}/inscricao', json={})
        assert r.status_code == 200 and r.get_json()['success'], r.data

    with m.app.app_context():
        user = m.User.query.filter_by(cpf=cpf).one()
        inscricoes = m.InscricaoCampanha.query.filter_by(user_id=user.id).all()
        assert [(i.campanha_id, i.status) for i in inscricoes] == [(c1, 'pendente')]

    # Depois: só o estado enviado, sem botão nem janela; as outras campanhas seguem abertas
    html = c.get(f'/campanhas/{c1}').get_data(as_text=True)
    assert 'Solicitação enviada' in html and 'queroParticipar' not in html and 'confirmarInscricao' not in html
    assert 'id="queroParticipar"' in c.get(f'/campanhas/{c2}').get_data(as_text=True)

    # Lista: selo "Solicitado" só no cartão da inscrição pendente (Figma 26:34)
    assert 'chip--solicitado' in cartao(c, c1) and 'chip--solicitado' not in cartao(c, c2)

    admin_campanhas(m, c, cpf, c1, c2, c3, c4)

    # Excluir o embaixador leva junto as inscrições
    with m.app.app_context():
        user = m.User.query.filter_by(cpf=cpf).one()
        user_id = user.id
        m.db.session.delete(user)
        m.db.session.commit()
        assert m.InscricaoCampanha.query.filter_by(user_id=user_id).count() == 0
    print('campanhas: todos os testes passaram')


def admin_campanhas(m, embaixador, cpf, c1, c2, c3, c4):
    """Seção Campanhas do painel: CRUD, abas por situação e decisão sobre as inscrições."""
    from werkzeug.security import generate_password_hash

    with m.app.app_context():
        m.db.session.add(m.Admin(username='camp_admin', email='camp@teste.local',
                                 password=generate_password_hash('senha-admin'), name='Camp'))
        m.db.session.commit()
        user_id = m.User.query.filter_by(cpf=cpf).one().id

    anonimo = m.app.test_client()
    assert anonimo.get('/admin/campanhas').status_code == 302
    assert anonimo.get('/admin/api/campanhas').status_code in (302, 401)
    assert anonimo.post('/admin/api/campanhas', json={}).status_code in (302, 401)

    adm = m.app.test_client()
    assert adm.post('/admin/login', json={'username': 'camp_admin', 'password': 'senha-admin'}).get_json()['success']
    pagina = adm.get('/admin/campanhas')
    assert pagina.status_code == 200 and 'id="dadosCampanhas"' in pagina.get_data(as_text=True)
    assert 'aria-current="page"' in adm.get('/admin/dashboard').get_data(as_text=True)

    lista = {c['id']: c for c in adm.get('/admin/api/campanhas').get_json()}
    assert [lista[i]['situacao'] for i in (c1, c2, c3, c4)] == ['ativa', 'ativa', 'pendente', 'encerrada']
    assert lista[c1]['pendentes'] == 1 and lista[c1]['aprovados'] == 0

    # Criar: validação
    base = {'titulo': 'Semana do Sorriso', 'resumo': 'Mostre seu kit', 'premio': 'Kit Clínico',
            'tarefa': '1 Reels', 'descricao': 'Regras.', 'rede': 'instagram',
            'inicio': '2030-01-10', 'fim': '2030-01-20', 'vagas': 10}
    for ruim, trecho in (({**base, 'titulo': ' '}, 'título'), ({**base, 'fim': '2030-01-01'}, 'fim'),
                         ({**base, 'inicio': '10/01/2030'}, 'início'), ({**base, 'rede': 'tiktok'}, 'Rede'),
                         ({**base, 'resumo': 'x' * 121}, '120'),
                         ({**base, 'vagas': 0}, 'vagas'), ({**base, 'vagas': 'dez'}, 'vagas'),
                         ({k: v for k, v in base.items() if k != 'vagas'}, 'vagas')):
        r = adm.post('/admin/api/campanhas', json=ruim)
        assert r.status_code == 400 and trecho in r.get_json()['message'], (ruim, r.get_json())
    assert adm.post('/admin/api/campanhas', data='x').status_code == 400  # sem JSON

    r = adm.post('/admin/api/campanhas', json=base).get_json()
    assert r['success'] and r['campanha']['situacao'] == 'pendente', r
    nova = r['campanha']['id']

    # Editar: rede vazia vira None; datas no passado → encerrada
    r = adm.put(f'/admin/api/campanhas/{nova}', json={**base, 'rede': '', 'inicio': '2020-01-01', 'fim': '2020-01-02'})
    assert r.get_json()['campanha']['situacao'] == 'encerrada' and r.get_json()['campanha']['rede'] is None
    assert adm.put('/admin/api/campanhas/999999', json=base).status_code == 404

    # Inscrições: aprovar a pendente → embaixador vê "Você está participando" e o chip conta 1
    insc = adm.get(f'/admin/api/campanhas/{c1}/inscricoes').get_json()
    assert [(i['user_id'], i['status']) for i in insc] == [(user_id, 'pendente')]
    assert adm.put(f'/admin/api/inscricoes/{insc[0]["id"]}', json={'status': 'talvez'}).status_code == 400
    assert adm.put(f'/admin/api/inscricoes/{insc[0]["id"]}', json={'status': 'aprovado'}).get_json()['success']
    html = embaixador.get(f'/campanhas/{c1}').get_data(as_text=True)
    assert 'Você está participando' in html and 'queroParticipar' not in html
    assert {c['id']: c for c in adm.get('/admin/api/campanhas').get_json()}[c1]['aprovados'] == 1
    video_campanha(m, embaixador, adm, c1, c2, c4, insc[0]['id'])

    # Recusar → estado de recusa; remover → botão volta e o vídeo some do disco
    adm.put(f'/admin/api/inscricoes/{insc[0]["id"]}', json={'status': 'recusado'})
    assert 'Inscrição não aprovada' in embaixador.get(f'/campanhas/{c1}').get_data(as_text=True)
    with m.app.app_context():
        arquivo = os.path.join(m.VIDEOS_DIR, m.db.session.get(m.InscricaoCampanha, insc[0]['id']).video)
    assert os.path.exists(arquivo)
    assert adm.delete(f'/admin/api/inscricoes/{insc[0]["id"]}').get_json()['success']
    assert not os.path.exists(arquivo)
    assert 'id="queroParticipar"' in embaixador.get(f'/campanhas/{c1}').get_data(as_text=True)

    # Adicionar direto (já aprovado), inclusive numa campanha encerrada; repetir não duplica
    assert adm.post(f'/admin/api/campanhas/{c4}/inscricoes', json={'user_id': 'x'}).status_code == 400
    for _ in range(2):
        r = adm.post(f'/admin/api/campanhas/{c4}/inscricoes', json={'user_id': user_id}).get_json()
        assert r['success'] and r['inscricao']['status'] == 'aprovado', r
    assert len(adm.get(f'/admin/api/campanhas/{c4}/inscricoes').get_json()) == 1
    assert 'chip--encerrada' in embaixador.get(f'/campanhas/{c4}').get_data(as_text=True)  # encerrada, mas inscrito vê

    admin_busca(m, adm, anonimo, cpf)
    novo_embaixador_em_campanha(m, adm, c1, c4)
    lotacao(m, adm, embaixador, user_id, base)

    # Excluir campanha leva as inscrições junto
    assert adm.delete(f'/admin/api/campanhas/{c4}').get_json()['success']
    assert adm.delete(f'/admin/api/campanhas/{c4}').status_code == 404
    with m.app.app_context():
        assert m.InscricaoCampanha.query.filter_by(campanha_id=c4).count() == 0
    assert embaixador.get(f'/campanhas/{c4}').status_code == 404


MP4 = b'\x00\x00\x00\x18ftypmp42' + b'\x00' * 64  # começo de um MP4 de verdade


def cartao(cliente, campanha):
    """O <li> da campanha na lista de /campanhas ('' se ela não aparece)."""
    itens = cliente.get('/campanhas').get_data(as_text=True).split('<li>')[1:]
    return next((t.split('</li>')[0] for t in itens if f'/campanhas/{campanha}"' in t), '')


def video_campanha(m, embaixador, adm, c1, c2, c4, inscricao_id):
    """Aprovado: cartão verde, badge, "Minhas campanhas" e envio do vídeo até o "Obrigada por participar!"."""
    import io

    html = embaixador.get(f'/campanhas/{c1}').get_data(as_text=True)
    assert 'campanha--participando' in html and 'chip--participando' in html
    assert 'id="enviarVideo"' in html and 'img/enviar-video.svg' in html and 'Obrigada por participar' not in html

    lista = embaixador.get('/campanhas').get_data(as_text=True)
    minhas, abertas = lista.split('id="abertasTitulo"')
    assert 'Minhas campanhas' in minhas and f'/campanhas/{c1}"' in minhas and 'chip--participando' in minhas
    assert f'/campanhas/{c1}"' not in abertas and f'/campanhas/{c2}"' in abertas and 'chip--participando' not in abertas

    def enviar(campanha, dados, cabecalho=True):
        return embaixador.post(f'/campanhas/{campanha}/video', data={'video': (io.BytesIO(dados), 'meu.mp4')},
                               headers={'X-Requested-With': 'fetch'} if cabecalho else {},
                               content_type='multipart/form-data')
    assert enviar(c1, MP4, cabecalho=False).status_code == 415   # formulário forjado de outro site
    assert enviar(c1, b'<script>alert(1)</script>' * 4).status_code == 400  # o nome .mp4 não engana
    assert enviar(c2, MP4).status_code == 403                    # não está nessa campanha
    limite = m.VIDEO_MAX_BYTES
    m.VIDEO_MAX_BYTES = 10
    assert enviar(c1, MP4).status_code == 413
    m.VIDEO_MAX_BYTES = limite
    r = enviar(c1, MP4)
    assert r.status_code == 200 and r.get_json()['success'], r.get_json()

    html = embaixador.get(f'/campanhas/{c1}').get_data(as_text=True)
    assert 'Obrigada por participar!' in html and 'campanha--obrigada' in html and 'chip--participando' in html
    # Figma 94:7: o texto da campanha fica, mas sem o título 'Sobre a campanha' visível
    assert 'Enviar outro vídeo' in html and 'id="sobreTexto"' in html and 'id="sobreTitulo"' not in html

    # Admin vê e baixa; anônimo não
    insc = adm.get(f'/admin/api/campanhas/{c1}/inscricoes').get_json()[0]
    assert insc['video'] is True and insc['video_enviado_em']
    baixado = adm.get(f'/admin/inscricoes/{inscricao_id}/video')
    assert baixado.status_code == 200 and baixado.data == MP4 and 'attachment' in baixado.headers['Content-Disposition']
    baixado.close()
    assert m.app.test_client().get(f'/admin/inscricoes/{inscricao_id}/video').status_code == 302

    # Campanha encerrada: aprovado vê o aviso, não o botão, e o envio é recusado
    with m.app.app_context():
        user_id = m.db.session.get(m.InscricaoCampanha, inscricao_id).user_id
    adm.post(f'/admin/api/campanhas/{c4}/inscricoes', json={'user_id': user_id})
    html = embaixador.get(f'/campanhas/{c4}').get_data(as_text=True)
    assert 'O prazo para enviar o vídeo terminou' in html and 'id="enviarVideo"' not in html
    assert 'chip--encerrada' in html and 'campanha--participando' not in html and 'Campanha encerrada!' not in html
    assert enviar(c4, MP4).status_code == 409
    assert cartao(embaixador, c4) == ''  # encerrada sem vídeo sai de "Minhas"

    # Encerrada depois do vídeo: "Campanha encerrada!" (Figma 94:20) e o cartão fica no fim de "Minhas", cinza
    with m.app.app_context():
        m.InscricaoCampanha.query.filter_by(user_id=user_id, campanha_id=c4).one().video = 'teste.mp4'
        m.db.session.commit()
    html = embaixador.get(f'/campanhas/{c4}').get_data(as_text=True)
    assert 'Campanha encerrada!' in html and 'img/campanha-encerrada.svg' in html
    assert 'Enviar outro vídeo' not in html and 'Sobre a campanha' not in html
    item = cartao(embaixador, c4)
    assert 'chip--encerrada' in item and 'campanha--participando' not in item and 'chip--participando' not in item
    minhas = embaixador.get('/campanhas').get_data(as_text=True).split('id="abertasTitulo"')[0]
    assert minhas.index(f'/campanhas/{c1}"') < minhas.index(f'/campanhas/{c4}"')  # abertas antes das encerradas
    with m.app.app_context():  # o arquivo não existe: não deixar o resto do teste tentar apagá-lo
        m.InscricaoCampanha.query.filter_by(user_id=user_id, campanha_id=c4).one().video = None
        m.db.session.commit()


def lotacao(m, adm, embaixador, user_id, base):
    """Vagas: o chip mostra quantas restam; só aprovados ocupam vaga; lotada barra novos pedidos e aprovações."""
    from werkzeug.security import generate_password_hash
    hoje = m.hoje_brasil().isoformat()
    cid = adm.post('/admin/api/campanhas', json={**base, 'inicio': hoje, 'fim': hoje, 'vagas': 1}).get_json()['campanha']['id']
    assert '1<span class="sr-only"> vaga restante</span>' in cartao(embaixador, cid)
    with m.app.app_context():
        outro = m.User(name='Outra Vaga', cpf=cpf_valido_livre(m, 500000301), password=generate_password_hash('x'),
                       coupon='VAGATESTE01')
        m.db.session.add(outro)
        m.db.session.add(m.InscricaoCampanha(user_id=user_id, campanha_id=cid))  # pedido pendente não ocupa vaga
        m.db.session.commit()
        outro_id = outro.id
    assert '1<span class="sr-only">' in cartao(embaixador, cid)
    assert adm.post(f'/admin/api/campanhas/{cid}/inscricoes', json={'user_id': outro_id}).get_json()['success']

    assert 'Lotada' in cartao(embaixador, cid)
    pendente = next(i for i in adm.get(f'/admin/api/campanhas/{cid}/inscricoes').get_json() if i['user_id'] == user_id)
    assert adm.put(f'/admin/api/inscricoes/{pendente["id"]}', json={'status': 'aprovado'}).status_code == 409
    assert adm.post(f'/admin/api/campanhas/{cid}/inscricoes', json={'user_id': user_id}).status_code == 409
    assert adm.post(f'/admin/api/campanhas/{cid}/inscricoes', json={'user_id': outro_id}).get_json()['success']  # já aprovado
    assert f'<option value="{cid}">' not in adm.get('/admin/dashboard').get_data(as_text=True)
    adm.delete(f'/admin/api/inscricoes/{pendente["id"]}')
    html = embaixador.get(f'/campanhas/{cid}').get_data(as_text=True)
    assert 'Vagas esgotadas' in html and 'queroParticipar' not in html
    assert embaixador.post(f'/campanhas/{cid}/inscricao', json={}).status_code == 409

    editar = {**base, 'inicio': hoje, 'fim': hoje}
    r = adm.put(f'/admin/api/campanhas/{cid}', json={**editar, 'vagas': 0})
    assert r.status_code == 400
    assert adm.put(f'/admin/api/campanhas/{cid}', json={**editar, 'vagas': 2}).get_json()['campanha']['vagas'] == 2
    assert embaixador.post(f'/campanhas/{cid}/inscricao', json={}).get_json()['success']  # abriu vaga
    with m.app.app_context():
        assert m.db.session.get(m.Campanha, cid).vagas_restantes == 1
    adm.post(f'/admin/api/campanhas/{cid}/inscricoes', json={'user_id': user_id})  # admin aprova o pedido: lota de novo
    r = adm.put(f'/admin/api/campanhas/{cid}', json={**editar, 'vagas': 1})
    assert r.status_code == 400 and 'Já há 2 aprovados' in r.get_json()['message'], r.get_json()
    assert adm.delete(f'/admin/api/campanhas/{cid}').get_json()['success']
    with m.app.app_context():
        m.db.session.delete(m.db.session.get(m.User, outro_id))
        m.db.session.commit()


def novo_embaixador_em_campanha(m, adm, c1, c4):
    """Modal "Novo Embaixador": a campanha escolhida já recebe o embaixador aprovado."""
    html = adm.get('/admin/dashboard').get_data(as_text=True)
    assert 'id="createCampanha"' in html and f'<option value="{c1}">' in html
    assert f'<option value="{c4}">' not in html  # encerrada não aparece

    novo = lambda cpf, **extra: adm.post('/admin/api/user', json={'name': 'Bia Teste', 'cpf': cpf, 'password': 'segredo1', **extra})
    assert novo('52998224725', campanha_id=c4).status_code == 400       # encerrada
    assert novo('52998224725', campanha_id=999999).status_code == 400   # não existe
    with m.app.app_context():
        assert m.User.query.filter_by(cpf='529.982.247-25').first() is None  # nada criado pela metade
    r = novo('52998224725', campanha_id=str(c1))
    assert r.status_code == 200 and r.get_json()['success'], r.get_json()
    uid = r.get_json()['user']['id']
    inscritos = adm.get(f'/admin/api/campanhas/{c1}/inscricoes').get_json()
    assert any(i['user_id'] == uid and i['status'] == 'aprovado' for i in inscritos)
    r = novo('11144477735', campanha_id='')
    assert r.status_code == 200 and r.get_json()['success']  # sem campanha continua valendo


def admin_busca(m, adm, anonimo, cpf):
    """Busca do cabeçalho: embaixadores e campanhas, sem acento, CPF sem pontuação, com limite e total."""
    assert anonimo.get('/admin/api/busca?q=luana').status_code in (302, 401)
    vazio = {'embaixadores': [], 'total_embaixadores': 0, 'campanhas': [], 'total_campanhas': 0}
    assert adm.get('/admin/api/busca?q=a').get_json() == vazio  # 1 letra não busca

    r = adm.get('/admin/api/busca?q=LUÂNA campanha').get_json()  # maiúscula e acento a mais
    assert [u['cpf'] for u in r['embaixadores']] == [cpf], r
    r = adm.get('/admin/api/busca?q=' + cpf.replace('.', '').replace('-', '')).get_json()
    assert [u['cpf'] for u in r['embaixadores']] == [cpf], r
    r = adm.get('/admin/api/busca?q=campanhateste').get_json()  # cupom
    assert r['total_embaixadores'] == 1, r

    r = adm.get('/admin/api/busca?q=clinico').get_json()  # "Kit Clínico" sem acento
    assert r['total_campanhas'] >= 3 and len(r['campanhas']) == min(r['total_campanhas'], m.BUSCA_LIMITE), r
    assert {'id', 'titulo', 'resumo', 'situacao', 'inicio', 'fim'} <= set(r['campanhas'][0])
    with m.app.app_context():  # mais campanhas que o limite: lista corta, total não
        hoje = m.hoje_brasil()
        for _ in range(m.BUSCA_LIMITE):
            m.db.session.add(m.Campanha(**m.CAMPANHA_DEMO, inicio=hoje, fim=hoje))
        m.db.session.commit()
    r = adm.get('/admin/api/busca?q=daily').get_json()
    assert len(r['campanhas']) == m.BUSCA_LIMITE < r['total_campanhas'], r
    assert adm.get('/admin/api/busca?q=zzzzqqq').get_json() == vazio


def main():
    origem = os.path.join(RAIZ, 'database', 'users.db')
    if '--db' in sys.argv:
        origem = sys.argv[sys.argv.index('--db') + 1]
    with tempfile.TemporaryDirectory(prefix='campanhas_', ignore_cleanup_errors=True) as sandbox:
        shutil.copy2(os.path.join(RAIZ, 'app.py'), sandbox)
        for pasta in ('pages', 'assets', 'images'):
            shutil.copytree(os.path.join(RAIZ, pasta), os.path.join(sandbox, pasta))
        os.makedirs(os.path.join(sandbox, 'database'))
        shutil.copy2(origem, os.path.join(sandbox, 'database', 'users.db'))
        executar(sandbox)


if __name__ == '__main__':
    main()
