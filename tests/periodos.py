"""Filtro anual e semestral: os valores vêm da soma do histórico por período (fuso de Brasília), o app do
embaixador mostra o ano atual (Top 3 e Métricas zeram em 1º de janeiro) e o admin consulta anos e semestres
anteriores. Roda numa CÓPIA isolada do projeto e do banco.

Uso:
    python tests/periodos.py [--db caminho/para/users.db]
"""
import contextlib
import os
import shutil
import sys
import tempfile
from datetime import datetime

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from contrato_api import RAIZ, cpf_valido_livre  # noqa: E402


def executar(sandbox):
    sys.path.insert(0, sandbox)
    with contextlib.redirect_stdout(sys.stderr):
        import app as m
    from werkzeug.security import generate_password_hash

    # Limites em UTC (como o created_at): 00h de Brasília = 03h UTC
    assert m.intervalo_periodo('2026') == [datetime(2026, 1, 1, 3), datetime(2027, 1, 1, 3)]
    assert m.intervalo_periodo('2026/1') == [datetime(2026, 1, 1, 3), datetime(2026, 7, 1, 3)]
    assert m.intervalo_periodo('2026/2') == [datetime(2026, 7, 1, 3), datetime(2027, 1, 1, 3)]

    with m.app.app_context():
        ano = m.hoje_brasil().year
        anterior = ano - 1
        m.RespostaRecadastro.query.delete()  # período de recadastro aberto na cópia bloquearia o Top 3
        m.PeriodoRecadastro.query.delete()
        m.db.session.add(m.Admin(username='per_admin', email='per@teste.local',
                                 password=generate_password_hash('senha-admin'), name='Per'))
        # Antiga: vendas lançadas antes do histórico existir (só o total, sem lançamento)
        antiga = m.User(name='Ana Antiga Periodo', cpf=cpf_valido_livre(m, 810000001),
                        password=generate_password_hash('x'), coupon='PERANTIGA01', total_sales=1000.0, total_lists=2)
        # Passada: vendeu muito, mas só no ano anterior; Atual: vende neste ano
        passada = m.User(name='Paula Passada Periodo', cpf=cpf_valido_livre(m, 820000001),
                         password=generate_password_hash('x'), coupon='PERPASSADA01', total_sales=10 ** 10, total_lists=1)
        atual = m.User(name='Alice Atual Periodo', cpf=cpf_valido_livre(m, 830000001),
                       password=generate_password_hash('y'), coupon='PERATUAL01', total_sales=10 ** 9 + 10 ** 8, total_lists=3)
        m.db.session.add_all([antiga, passada, atual])
        m.db.session.commit()
        ids = {'antiga': antiga.id, 'passada': passada.id, 'atual': atual.id}
        H = lambda uid, v, l, quando: m.UserHistory(user_id=uid, delta_total_sales=v, delta_total_lists=l,
                                                     list_name='Lista teste', created_at=quando)
        m.db.session.add_all([
            H(passada.id, 10 ** 10, 1, datetime(anterior, 8, 10, 15)),           # ano anterior, 2º semestre
            H(atual.id, 10 ** 9, 1, datetime(ano, 1, 1, 2, 30)),                 # 31/12 23h30 em Brasília: ano anterior
            H(atual.id, 10 ** 8, 2, datetime(ano, 1, 1, 3, 0)),                  # 01/01 00h em Brasília: ano atual
        ])
        m.db.session.commit()
        # O lançamento de 31/12 às 23h30: em UTC já era o ano novo, mas em Brasília ainda não
        totais = m.totais_no_periodo(str(ano))
        assert totais[atual.id] == (10 ** 8, 2), totais.get(atual.id)
        assert m.totais_no_periodo(str(anterior))[atual.id] == (10 ** 9, 1)
        assert m.totais_no_periodo(f'{anterior}/2')[passada.id] == (10 ** 10, 1)
        assert passada.id not in m.totais_no_periodo(f'{anterior}/1')

        # Saldo sem data: vira um lançamento de 01/01/2026, uma vez só
        m.lancar_saldo_sem_data()
        m.lancar_saldo_sem_data()
        saldo = m.UserHistory.query.filter_by(user_id=antiga.id).all()
        assert [(h.delta_total_sales, h.delta_total_lists, h.created_at) for h in saldo] == \
            [(1000.0, 2, m.SALDO_SEM_DATA)], saldo
        assert m.totais_no_periodo('2026')[antiga.id] == (1000.0, 2)
        assert m.totais_no_periodo('2026/1')[antiga.id] == (1000.0, 2)
        assert antiga.id not in m.totais_no_periodo('2026/2')
        assert m.UserHistory.query.filter_by(user_id=atual.id).count() == 2  # quem já fecha com o total fica igual

        periodos = m.periodos_disponiveis()
        assert periodos[:2] == [str(ano), f'{ano}/2' if m.hoje_brasil().month >= 7 else f'{ano}/1'], periodos
        assert [str(anterior), f'{anterior}/2', f'{anterior}/1'] == periodos[periodos.index(str(anterior)):][:3]

    # App do embaixador: ano atual (Métricas e Top 3)
    emb = m.app.test_client()
    with m.app.app_context():
        cpf_atual = m.db.session.get(m.User, ids['atual']).cpf
    assert emb.post('/login', json={'cpf': cpf_atual, 'password': 'y'}).get_json()['success']
    assert '"totalSales": 100000000.0' in emb.get('/dashboard').get_data(as_text=True)
    top3 = [p['name'] for p in emb.get('/api/ranking/top3').get_json()]
    assert top3[0] == 'Alice Atual Periodo' and 'Paula Passada Periodo' not in top3, top3  # Paula vendeu mais, mas no ano passado

    # Admin: período escolhido muda cartões, tabela, API e histórico; passado é só consulta
    adm = m.app.test_client()
    assert adm.post('/admin/login', json={'username': 'per_admin', 'password': 'senha-admin'}).get_json()['success']
    html = adm.get('/admin/dashboard').get_data(as_text=True)
    assert f'<option value="{ano}" selected>' in html and 'periodo-passado' not in html
    html = adm.get(f'/admin/dashboard?periodo={anterior}').get_data(as_text=True)
    assert f'<option value="{anterior}" selected>' in html and 'periodo-passado' in html
    assert f'Vendas em {anterior}' in html and 'window.__PERIODO__ = "%d"' % anterior in html
    assert f'<option value="{ano}" selected>' in adm.get('/admin/dashboard?periodo=1999').get_data(as_text=True)

    por_id = lambda periodo: {u['id']: u for u in adm.get(f'/admin/api/users?periodo={periodo}').get_json()}
    assert por_id(anterior)[ids['passada']]['total_sales'] == 10 ** 10
    assert por_id(ano)[ids['passada']]['total_sales'] == 0
    assert por_id(f'{anterior}/1')[ids['passada']]['total_sales'] == 0
    historico = adm.get(f'/admin/api/user/{ids["atual"]}/history?periodo={ano}').get_json()
    assert [h['delta_total_sales'] for h in historico] == [10 ** 8], historico
    assert len(adm.get(f'/admin/api/user/{ids["atual"]}/history').get_json()) == 2  # sem período: tudo

    # Edição pelo modal: mostra e grava o ano atual; o acumulado anda junto
    assert adm.get(f'/admin/api/user/{ids["atual"]}').get_json()['total_sales'] == 10 ** 8
    r = adm.put(f'/admin/api/user/{ids["atual"]}', json={'total_sales': 10 ** 8 + 500, 'total_lists': 4, 'coupon': 'PERATUAL01'})
    assert r.get_json()['user']['total_sales'] == 10 ** 8 + 500 and r.get_json()['user']['total_lists'] == 4, r.get_json()
    with m.app.app_context():
        u = m.db.session.get(m.User, ids['atual'])
        assert u.total_sales == 10 ** 9 + 10 ** 8 + 500 and u.total_lists == 5
        assert m.totais_no_periodo(str(anterior))[u.id] == (10 ** 9, 1)  # o ano anterior não muda
    assert 'Desempenho em %d' % ano in adm.get(f'/admin/embaixadores/{ids["atual"]}').get_data(as_text=True)
    print('periodos: todos os testes passaram')


def main():
    origem = os.path.join(RAIZ, 'database', 'users.db')
    if '--db' in sys.argv:
        origem = sys.argv[sys.argv.index('--db') + 1]
    with tempfile.TemporaryDirectory(prefix='periodos_', ignore_cleanup_errors=True) as sandbox:
        shutil.copy2(os.path.join(RAIZ, 'app.py'), sandbox)
        for pasta in ('pages', 'assets', 'images'):
            shutil.copytree(os.path.join(RAIZ, pasta), os.path.join(sandbox, pasta))
        os.makedirs(os.path.join(sandbox, 'database'))
        shutil.copy2(origem, os.path.join(sandbox, 'database', 'users.db'))
        executar(sandbox)


if __name__ == '__main__':
    main()
