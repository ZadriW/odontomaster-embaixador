from flask import Flask, render_template, request, redirect, url_for, flash, jsonify, session, send_from_directory, abort
from flask_sqlalchemy import SQLAlchemy
from werkzeug.security import generate_password_hash, check_password_hash
from werkzeug.utils import secure_filename
from functools import wraps
from urllib.parse import quote
import json
import os
import re
import secrets
import unicodedata
from collections import Counter
from datetime import date, datetime, timedelta, timezone
from sqlalchemy import func
from sqlalchemy.exc import IntegrityError, OperationalError

app = Flask(__name__, 
            template_folder='pages',
            static_folder='assets')

# Configurações base
basedir = os.path.abspath(os.path.dirname(__file__))
LOGO_RANKING_FILENAME = 'logo-ranking.png'

def get_logo_ranking_path():
    return os.path.join(basedir, 'images', LOGO_RANKING_FILENAME)

def get_logo_version():
    logo_path = get_logo_ranking_path()
    if os.path.exists(logo_path):
        return int(os.path.getmtime(logo_path))
    return 0

@app.context_processor
def inject_branding():
    version = get_logo_version()
    logo_url = url_for('images', filename=LOGO_RANKING_FILENAME)
    return {
        'logo_version': version,
        'favicon_url': f'{logo_url}?v={version}',
    }

def get_secret_key():
    """Variável de ambiente; senão .secret_key (gerado na 1ª execução, fora do git). Chave fixa no código
    deixaria qualquer um que leia o repositório forjar a sessão de admin."""
    if os.environ.get('SECRET_KEY'):
        return os.environ['SECRET_KEY']
    arquivo = os.path.join(basedir, '.secret_key')
    try:
        with open(arquivo) as f:
            chave = f.read().strip()
        if chave:
            return chave
    except OSError:
        pass
    chave = secrets.token_hex(32)
    try:
        with open(arquivo, 'w') as f:
            f.write(chave)
        os.chmod(arquivo, 0o600)
    except OSError:
        pass  # sem gravar, vale só em memória: os logins caem a cada reinício
    return chave

app.config['SECRET_KEY'] = get_secret_key()
app.config['SESSION_TYPE'] = 'filesystem'
app.config['PERMANENT_SESSION_LIFETIME'] = 3600  # 1 hora

# Rota para servir imagens da pasta images/
@app.route('/images/<path:filename>')
def images(filename):
    # Só imagem: a pasta é pública e já recebeu um export com CPFs (images/export.json)
    if os.path.splitext(filename)[1].lower() not in ('.png', '.jpg', '.jpeg', '.svg', '.webp', '.gif', '.ico'):
        abort(404)
    images_dir = os.path.join(basedir, 'images')
    return send_from_directory(images_dir, filename)

# Rota para favicon
@app.route('/favicon.ico')
def favicon():
    """
    Retorna o favicon do sistema a partir de images/logo-ranking.png.
    """
    logo_dir = os.path.join(basedir, 'images')
    logo_path = get_logo_ranking_path()
    response = send_from_directory(
        logo_dir,
        LOGO_RANKING_FILENAME,
        mimetype='image/png'
    )
    if os.path.exists(logo_path):
        mtime = os.path.getmtime(logo_path)
        response.last_modified = datetime.fromtimestamp(mtime, tz=timezone.utc)
        response.headers['ETag'] = f'"{int(mtime)}"'
    return response

# Configuração do banco de dados
# Em produção, usar variável de ambiente DATABASE_URL (ex: PostgreSQL)
database_url = os.environ.get('DATABASE_URL')
if database_url:
    # Para PostgreSQL do Heroku/Render (formato: postgresql://user:pass@host/db)
    if database_url.startswith('postgres://'):
        database_url = database_url.replace('postgres://', 'postgresql://', 1)
    app.config['SQLALCHEMY_DATABASE_URI'] = database_url
else:
    # SQLite para desenvolvimento local
    database_dir = os.path.join(basedir, 'database')
    if not os.path.exists(database_dir):
        os.makedirs(database_dir)
    app.config['SQLALCHEMY_DATABASE_URI'] = 'sqlite:///' + os.path.join(database_dir, 'users.db')

app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False

# Inicialização
db = SQLAlchemy(app)

# ==================== MODELOS ====================

# Modelo de Usuário
SEMESTRE_MAX = 12  # teto: o semestre calculado não passa disso, senão o formulário mostraria um valor que ele recusa

class SemestreMixin:
    """Semestre da faculdade: guarda o que a pessoa informou e quando; avança 1 a cada 6 meses dessa data."""
    semestre_informado = db.Column(db.Integer, nullable=True)
    semestre_em = db.Column(db.Date, nullable=True)

    @property
    def semestre(self):
        if not self.semestre_informado:
            return None
        hoje, em = hoje_brasil(), self.semestre_em
        meses = (hoje.year - em.year) * 12 + hoje.month - em.month - (hoje.day < em.day)
        return min(self.semestre_informado + meses // 6, SEMESTRE_MAX)

    @semestre.setter
    def semestre(self, valor):
        # Reenviar o mesmo valor (Recadastro, Dados Pessoais) não reinicia a contagem dos 6 meses
        if valor != self.semestre:
            self.semestre_informado, self.semestre_em = valor, (hoje_brasil() if valor else None)

class User(SemestreMixin, db.Model):
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(100), nullable=False)
    cpf = db.Column(db.String(14), unique=True, nullable=False)  # CPF com formatação (000.000.000-00)
    password = db.Column(db.String(200), nullable=False)
    coupon = db.Column(db.String(50), unique=True, nullable=False)
    total_sales = db.Column(db.Float, default=0.0)
    total_lists = db.Column(db.Integer, default=0)
    goal_antiga = db.Column('goal', db.Float, default=50000.0)  # sem uso: a meta agora é única (Configurações)
    foto = db.Column(db.String(100), nullable=True)  # arquivo em database/fotos/, herdado do pedido de cadastro
    # Contato e dados pessoais: vêm do pedido de cadastro ao liberar o acesso; o admin edita na ficha.
    # Opcionais porque quem foi criado direto pelo admin não tem pedido.
    # A coluna NÃO pode se chamar "email": migrate_email_to_cpf trata user com email como banco antigo
    # e recria a tabela só com as colunas originais, apagando foto e contato a cada inicialização.
    email = db.Column('email_contato', db.String(120), nullable=True)
    telefone = db.Column(db.String(20), nullable=True)    # só dígitos, com DDD
    endereco = db.Column(db.String(200), nullable=True)
    numero = db.Column(db.String(10), nullable=True)      # número do endereço, à parte da rua ("S/N" vale)
    cep = db.Column(db.String(9), nullable=True)          # 00000-000
    bairro = db.Column(db.String(100), nullable=True)
    nascimento = db.Column(db.Date, nullable=True)
    faculdade = db.Column(db.String(150), nullable=True)
    instagram = db.Column(db.String(30), nullable=True)   # sem o @
    card = db.Column(db.String(100), nullable=True)       # arte enviada pelo admin, em database/cards/ ("Baixar meu card")
    # Inativo = desativou no Recadastro (ou o admin inativou): sai do ranking e só vê o Recadastro para voltar
    ativo = db.Column(db.Boolean, nullable=False, default=True)

    @property
    def goal(self):
        return meta_vendas()

    def to_dict(self):
        return {
            'id': self.id,
            'name': self.name,
            'cpf': self.cpf,
            'coupon': self.coupon,
            'totalSales': self.totais()[0],
            'totalLists': self.totais()[1],
            'goal': self.goal
        }

    def totais(self, chave=None):
        """(vendas, listas) do período; sem chave, o ano atual (é o que o embaixador vê e o que o admin edita)."""
        return totais_no_periodo(chave or periodo_atual()).get(self.id, (0.0, 0))

# Pedido de cadastro de um novo embaixador (tela "Quero ser Embaixador").
# Fica pendente até a Odonto Master liberar o acesso; não cria User sozinho.
class Cadastro(SemestreMixin, db.Model):
    id = db.Column(db.Integer, primary_key=True)
    nome = db.Column(db.String(100), nullable=False)
    endereco = db.Column(db.String(200), nullable=False)
    numero = db.Column(db.String(10), nullable=True)       # nullable: pedidos de antes do campo não têm
    cep = db.Column(db.String(9), nullable=False)          # 00000-000
    bairro = db.Column(db.String(100), nullable=False)
    email = db.Column(db.String(120), nullable=False)
    cpf = db.Column(db.String(14), unique=True, nullable=False)  # 000.000.000-00
    telefone = db.Column(db.String(20), nullable=False)    # só dígitos, com DDD
    nascimento = db.Column(db.Date, nullable=False)
    faculdade = db.Column(db.String(150), nullable=False)
    instagram = db.Column(db.String(30), nullable=True)    # sem o @
    foto = db.Column(db.String(100), nullable=True)        # arquivo em database/fotos/
    status = db.Column(db.String(20), nullable=False, default='pendente')
    termos_aceitos_em = db.Column(db.DateTime, nullable=False)
    created_at = db.Column(db.DateTime, default=db.func.current_timestamp())

# Brasília não tem horário de verão desde 2019; sem isso, num servidor em UTC a campanha virava às 21h
FUSO_BRASIL = timezone(timedelta(hours=-3))

def hoje_brasil():
    return datetime.now(FUSO_BRASIL).date()

# Campanha criada pelo admin. A situação vem das datas: ainda não começou → 'pendente',
# entre início e fim → 'ativa' (aparece para os embaixadores), fim já passou → 'encerrada'.
class Campanha(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    titulo = db.Column(db.String(80), nullable=False)
    resumo = db.Column(db.String(120), nullable=False)
    premio = db.Column(db.String(60), nullable=False)
    tarefa = db.Column(db.String(60), nullable=False)
    rede = db.Column(db.String(20), nullable=True)   # onde a tarefa é postada; 'instagram' mostra o logo no badge
    descricao = db.Column(db.Text, nullable=False)
    inicio = db.Column(db.Date, nullable=False)
    fim = db.Column(db.Date, nullable=False)          # último dia da campanha
    vagas = db.Column(db.Integer, nullable=True)      # quantos aprovados cabem; None = sem limite (criada antes do campo)
    created_at = db.Column(db.DateTime, default=db.func.current_timestamp())

    @property
    def situacao(self):
        hoje = hoje_brasil()
        if self.inicio > hoje:
            return 'pendente'
        return 'encerrada' if self.fim < hoje else 'ativa'

    @property
    def prazo(self):
        return self.fim.strftime('%d/%m')

    @property
    def participantes(self):  # só quem o admin aprovou ocupa vaga
        return sum(1 for i in self.inscricoes if i.status == 'aprovado')

    @property
    def vagas_restantes(self):  # o chip de pessoa no cartão
        return None if self.vagas is None else max(self.vagas - self.participantes, 0)

    @property
    def lotada(self):
        return self.vagas_restantes == 0

CAMPANHA_LOTADA = 'Campanha lotada: aumente as vagas para aprovar mais alguém.'

# Pedido do embaixador para entrar numa campanha ("Quero participar!").
# Fica 'pendente' até o admin aprovar ou recusar na seção Campanhas do painel.
INSCRICAO_STATUS = ('pendente', 'aprovado', 'recusado')

class InscricaoCampanha(db.Model):
    __table_args__ = (db.UniqueConstraint('user_id', 'campanha_id'),)
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    campanha_id = db.Column(db.Integer, db.ForeignKey('campanha.id'), nullable=False)
    status = db.Column(db.String(20), nullable=False, default='pendente')
    created_at = db.Column(db.DateTime, default=db.func.current_timestamp())
    video = db.Column(db.String(100), nullable=True)   # arquivo em database/videos/ ("Enviar vídeo para o time")
    video_enviado_em = db.Column(db.DateTime, nullable=True)

    # Excluir o embaixador ou a campanha apaga também as inscrições
    user = db.relationship('User', backref=db.backref('inscricoes', cascade='all, delete-orphan'))
    campanha = db.relationship('Campanha', backref=db.backref('inscricoes', cascade='all, delete-orphan'))

# Alteração de dados pedida pelo embaixador em "Dados Pessoais" (menu lateral, Figma 94:191).
# Só muda o User quando o admin aprova; uma nova solicitação substitui a pendente.
class AlteracaoDados(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    dados = db.Column(db.Text, nullable=False)          # JSON só com os campos que mudam, já validados
    status = db.Column(db.String(20), nullable=False, default='pendente')  # pendente | aprovado | recusado
    created_at = db.Column(db.DateTime, default=db.func.current_timestamp())
    decidido_em = db.Column(db.DateTime, nullable=True)

    user = db.relationship('User', backref=db.backref('alteracoes', cascade='all, delete-orphan',
                                                      order_by='AlteracaoDados.id'))

    @property
    def campos(self):
        dados = json.loads(self.dados)
        if dados.get('nascimento'):
            dados['nascimento'] = date.fromisoformat(dados['nascimento'])
        return dados

# Recadastro do semestre: o admin abre um período com prazo; enquanto estiver aberto, quem não respondeu
# só vê a tela Recadastro. Um aberto por vez.
class PeriodoRecadastro(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    nome = db.Column(db.String(20), nullable=False)     # ex.: "2027.1"
    inicio = db.Column(db.Date, nullable=False)
    fim = db.Column(db.Date, nullable=False)            # prazo: último dia para responder
    created_at = db.Column(db.DateTime, default=db.func.current_timestamp())

    @property
    def aberto(self):
        return self.inicio <= hoje_brasil() <= self.fim

# Resposta do embaixador no Recadastro. Só acrescenta (é o histórico); periodo_id vazio = voltou de
# "desativado" fora de um período aberto.
class RespostaRecadastro(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    periodo_id = db.Column(db.Integer, db.ForeignKey('periodo_recadastro.id'), nullable=True)
    resposta = db.Column(db.String(20), nullable=False)   # continuar | desativar
    mudancas = db.Column(db.Text, nullable=True)          # JSON {rótulo: [antes, depois]}, como a pessoa lê
    termos_aceitos_em = db.Column(db.DateTime, nullable=True)
    created_at = db.Column(db.DateTime, default=db.func.current_timestamp())

    user = db.relationship('User', backref=db.backref('respostas_recadastro', cascade='all, delete-orphan',
                                                      order_by='RespostaRecadastro.id'))
    periodo = db.relationship('PeriodoRecadastro')

    @property
    def linhas(self):
        return json.loads(self.mudancas) if self.mudancas else {}

# Configurações editadas no admin (chave → valor): WhatsApp do "Conversar com o time" e o regulamento.
class Configuracao(db.Model):
    chave = db.Column(db.String(50), primary_key=True)
    valor = db.Column(db.Text, nullable=True)  # Text: o regulamento passa de 500 caracteres

# Modelo de Administrador
class Admin(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(50), unique=True, nullable=False)
    email = db.Column(db.String(120), unique=True, nullable=False)
    password = db.Column(db.String(200), nullable=False)
    name = db.Column(db.String(100), nullable=False)
    created_at = db.Column(db.DateTime, default=db.func.current_timestamp())


# Modelo de Histórico de Alterações do Usuário
class UserHistory(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    admin_id = db.Column(db.Integer, db.ForeignKey('admin.id'), nullable=True)
    delta_total_sales = db.Column(db.Float, default=0.0)
    delta_total_lists = db.Column(db.Integer, default=0)
    delta_goal = db.Column(db.Float, default=0.0)
     # Informações opcionais sobre a lista cadastrada (se a alteração veio de uma nova lista)
    list_name = db.Column(db.String(150), nullable=True)
    list_value = db.Column(db.Float, nullable=True)
    invoice_number = db.Column(db.String(100), nullable=True)  # Número da nota fiscal
    created_at = db.Column(db.DateTime, default=db.func.current_timestamp())

    # Quando um usuário é excluído, também remove automaticamente o histórico
    user = db.relationship(
        'User',
        backref=db.backref(
            'history_entries',
            lazy='select',
            cascade='all, delete-orphan'
        )
    )
    admin = db.relationship('Admin', backref=db.backref('history_entries', lazy=True))

SEMESTER_DAYS = 182  # ~6 meses


def parse_filter_date(value, end_of_day=False):
    """Converte YYYY-MM-DD em datetime. Retorna None se vazio ou inválido."""
    if not value:
        return None
    try:
        parsed = datetime.strptime(str(value).strip(), '%Y-%m-%d')
        if end_of_day:
            return parsed.replace(hour=23, minute=59, second=59, microsecond=999999)
        return parsed
    except (TypeError, ValueError):
        return None


def get_sales_by_user_in_period(start_dt=None, end_dt=None):
    """Soma as vendas (deltas) de cada embaixador em um intervalo de datas."""
    try:
        query = db.session.query(
            UserHistory.user_id,
            func.coalesce(func.sum(UserHistory.delta_total_sales), 0.0)
        )
        if start_dt:
            query = query.filter(UserHistory.created_at >= start_dt)
        if end_dt:
            query = query.filter(UserHistory.created_at <= end_dt)
        rows = query.group_by(UserHistory.user_id).all()
        return {user_id: float(total or 0) for user_id, total in rows}
    except OperationalError:
        return {}


# ---- Períodos (ano e semestre): os valores vêm da soma do histórico, então "zerar" em 1º de janeiro
# é só o ano novo começar sem lançamentos; os anos anteriores continuam consultáveis no admin.
# Chaves: '2026' (ano), '2026/1' (jan a jun), '2026/2' (jul a dez).

@app.template_global()
def periodo_atual():
    return str(hoje_brasil().year)

def intervalo_periodo(chave):
    """[início, fim) do período em UTC sem fuso, como o created_at do histórico (CURRENT_TIMESTAMP do SQLite)."""
    ano, _, semestre = chave.partition('/')
    meses = {'': (1, 13), '1': (1, 7), '2': (7, 13)}[semestre]
    inicio, fim = [datetime(int(ano) + (m == 13), 1 if m == 13 else m, 1, tzinfo=FUSO_BRASIL) for m in meses]
    return [d.astimezone(timezone.utc).replace(tzinfo=None) for d in (inicio, fim)]

def periodos_disponiveis():
    """Do ano mais recente ao mais antigo com lançamento; cada ano seguido dos semestres que já começaram."""
    hoje = hoje_brasil()
    primeiro = db.session.query(func.min(UserHistory.created_at)).scalar()
    ano_inicial = min(hoje.year, primeiro.replace(tzinfo=timezone.utc).astimezone(FUSO_BRASIL).year if primeiro else hoje.year)
    chaves = []
    for ano in range(hoje.year, ano_inicial - 1, -1):
        chaves.append(str(ano))
        chaves += [f'{ano}/{s}' for s in (2, 1) if ano < hoje.year or s == 1 or hoje.month >= 7]
    return chaves

def rotulo_periodo(chave):
    ano, _, semestre = chave.partition('/')
    return {'': f'{ano} · ano inteiro', '1': f'{ano}/1 · jan a jun', '2': f'{ano}/2 · jul a dez'}[semestre]

def totais_no_periodo(chave):
    """{user_id: (vendas, listas)} lançados no período."""
    inicio, fim = intervalo_periodo(chave)
    linhas = (db.session.query(UserHistory.user_id, func.sum(UserHistory.delta_total_sales),
                               func.sum(UserHistory.delta_total_lists))
              .filter(UserHistory.created_at >= inicio, UserHistory.created_at < fim)
              .group_by(UserHistory.user_id).all())
    return {uid: (float(vendas or 0), int(listas or 0)) for uid, vendas, listas in linhas}

def get_sales_last_semester_by_user():
    """Soma as vendas (deltas) de cada embaixador nos últimos 6 meses."""
    cutoff = datetime.now() - timedelta(days=SEMESTER_DAYS)
    return get_sales_by_user_in_period(start_dt=cutoff)


def serialize_admin_user(user, semester_sales=0.0, totais=(0.0, 0)):
    return {
        'id': user.id,
        'name': user.name,
        'foto': bool(user.foto),
        'cpf': user.cpf,
        'coupon': user.coupon,
        'total_sales': totais[0],  # do período escolhido no admin (ano atual por padrão)
        'total_lists': totais[1],
        'goal': user.goal,
        'sales_last_semester': semester_sales,
        'sales_in_period': 0.0
    }

# ==================== FUNÇÕES DE AUTENTICAÇÃO ====================

def get_current_user():
    """Retorna o usuário atualmente logado ou None"""
    user_id = session.get('user_id')
    if user_id:
        return User.query.get(user_id)
    return None

# Foto + "Nome Sobrenome" na faixa azul do app logado (pages/_perfil.html)
@app.context_processor
def inject_embaixador():
    user = get_current_user() if session.get('user_id') else None
    # bloqueado: deve o Recadastro; a navegação some porque tudo levaria de volta para ele
    return {'embaixador': user, 'bloqueado': bool(user) and precisa_recadastro(user)}

@app.template_filter('nome_curto')
def nome_curto(nome):
    """'Maria da Silva Souza' → 'Maria Souza': primeiro e último nome."""
    partes = (nome or '').split()
    return ' '.join(partes[:1] + partes[1:][-1:])

@app.template_filter('iniciais')
def iniciais(nome):
    return ''.join(p[0] for p in nome_curto(nome).split()).upper()

@app.template_filter('moeda')
def moeda(valor):
    return f'{valor or 0:,.2f}'.replace(',', 'X').replace('.', ',').replace('X', '.')

@app.template_filter('telefone')
def formatar_telefone(digitos):
    """'11987654321' → '(11) 98765-4321'; fixo com 10 dígitos → '(11) 3456-7890'."""
    return f'({digitos[:2]}) {digitos[2:-4]}-{digitos[-4:]}' if digitos else ''

@app.template_filter('idade')
def idade(nascimento):
    hoje = hoje_brasil()
    return hoje.year - nascimento.year - ((hoje.month, hoje.day) < (nascimento.month, nascimento.day))

@app.template_filter('data_hora')
def data_hora(momento):
    """Horários são gravados em UTC; Brasília é UTC-3 o ano todo (ver hoje_brasil)."""
    return (momento - timedelta(hours=3)).strftime('%d/%m/%Y às %H:%M') if momento else ''

@app.template_global()
def pedidos_aguardando():  # selo no item Embaixadores do menu do admin: pedidos + alterações de dados
    return (Cadastro.query.filter_by(status='pendente').count()
            + AlteracaoDados.query.filter_by(status='pendente').count())

def configuracao(chave):
    item = db.session.get(Configuracao, chave)
    return item.valor if item else None

META_PADRAO = 50000.0

def meta_vendas():
    """Meta de vendas única para todos os embaixadores, definida em Configurações."""
    return float(configuracao('meta_vendas') or META_PADRAO)

def regulamento_texto():
    return configuracao('regulamento') or TEXTO_DEMO

@app.template_global()
def whatsapp_time(mensagem=None):
    """Link do "Conversar com o time", com mensagem pronta opcional. Sem número no admin, o link não aparece."""
    numero = configuracao('whatsapp_time')
    if not numero:
        return None
    return f'https://wa.me/55{numero}' + (f'?text={quote(mensagem)}' if mensagem else '')

def get_current_admin():
    """Retorna o admin atualmente logado ou None"""
    admin_id = session.get('admin_id')
    if admin_id:
        return Admin.query.get(admin_id)
    return None

def login_user_session(user):
    """Faz login do usuário na sessão (sem afetar sessão do admin)"""
    # Define chaves do usuário sem remover chaves do admin
    # Permite que ambos (user e admin) estejam logados simultaneamente
    session['user_id'] = user.id
    # user_type não é necessário para verificação, mas pode ser usado para informação
    # Como podemos ter ambos logados, não sobrescrevemos user_type
    if 'user_type' not in session:
        session['user_type'] = 'user'
    session.permanent = True

def login_admin_session(admin):
    """Faz login do admin na sessão (sem afetar sessão do user)"""
    # Define chaves do admin sem remover chaves do user
    # Permite que ambos (user e admin) estejam logados simultaneamente
    session['admin_id'] = admin.id
    # user_type não é necessário para verificação, mas pode ser usado para informação
    # Como podemos ter ambos logados, não sobrescrevemos user_type
    if 'user_type' not in session:
        session['user_type'] = 'admin'
    session.permanent = True

def logout_user_session():
    """Faz logout do usuário (remove apenas chaves do user)"""
    session.pop('user_id', None)
    # Remove user_type apenas se for 'user' (não afeta se for 'admin')
    if session.get('user_type') == 'user':
        session.pop('user_type', None)
    # Se ainda há admin_id na sessão, admin continua logado

def logout_admin_session():
    """Faz logout do admin (remove apenas chaves do admin)"""
    session.pop('admin_id', None)
    # Remove user_type apenas se for 'admin' (não afeta se for 'user')
    if session.get('user_type') == 'admin':
        session.pop('user_type', None)
    # Se ainda há user_id na sessão, user continua logado

def logout_session():
    """Faz logout completo (limpa toda a sessão) - usar apenas quando necessário"""
    session.clear()

# ==================== DECORATORS ====================

def user_required(f):
    """Decorator para rotas que requerem autenticação de usuário"""
    @wraps(f)
    def decorated_function(*args, **kwargs):
        user = get_current_user()
        if not user:
            # Se for requisição JSON, retornar erro JSON
            if request.is_json or request.headers.get('Content-Type') == 'application/json':
                return jsonify({'success': False, 'message': 'Não autenticado. Faça login.', 'redirect': '/login'}), 401
            return redirect(url_for('login'))
        if request.endpoint not in LIVRES_NO_RECADASTRO and precisa_recadastro(user):
            if request.is_json or request.headers.get('X-Requested-With'):
                return jsonify({'success': False, 'message': 'Confirme seu recadastro para continuar.',
                                'redirect': url_for('recadastro')}), 403
            return redirect(url_for('recadastro'))
        return f(*args, **kwargs)
    return decorated_function

# O que o embaixador ainda acessa enquanto deve o Recadastro (ou está inativo)
LIVRES_NO_RECADASTRO = {'recadastro', 'regulamento', 'logout', 'minha_foto'}

def periodo_aberto():
    hoje = hoje_brasil()
    return PeriodoRecadastro.query.filter(PeriodoRecadastro.inicio <= hoje, PeriodoRecadastro.fim >= hoje).first()

def resposta_no_periodo(user, periodo):
    return next((r for r in reversed(user.respostas_recadastro) if periodo and r.periodo_id == periodo.id), None)

def precisa_recadastro(user):
    if not user.ativo:
        return True
    periodo = periodo_aberto()
    return bool(periodo) and resposta_no_periodo(user, periodo) is None

def admin_required(f):
    """Decorator para rotas que requerem autenticação de admin"""
    @wraps(f)
    def decorated_function(*args, **kwargs):
        admin = get_current_admin()
        if not admin:
            # Se for requisição JSON, retornar erro JSON
            if request.is_json or request.headers.get('Content-Type') == 'application/json':
                return jsonify({'success': False, 'message': 'Não autenticado. Faça login como administrador.', 'redirect': '/admin/login'}), 401
            return redirect(url_for('admin_login'))
        return f(*args, **kwargs)
    return decorated_function

# ==================== FUNÇÕES AUXILIARES ====================

# Validar CPF
def validate_cpf(cpf):
    """
    Valida CPF brasileiro
    Remove formatação e verifica se é válido
    """
    # Remove caracteres não numéricos
    cpf = ''.join(filter(str.isdigit, str(cpf)))
    
    # Verifica se tem 11 dígitos
    if len(cpf) != 11:
        return False
    
    # Verifica se todos os dígitos são iguais (CPF inválido)
    if cpf == cpf[0] * 11:
        return False
    
    # Validação dos dígitos verificadores
    def calculate_digit(cpf, positions):
        sum = 0
        for i, pos in enumerate(positions):
            sum += int(cpf[i]) * pos
        remainder = sum % 11
        return 0 if remainder < 2 else 11 - remainder
    
    # Verifica primeiro dígito
    first_digit = calculate_digit(cpf[:9], range(10, 1, -1))
    if int(cpf[9]) != first_digit:
        return False
    
    # Verifica segundo dígito
    second_digit = calculate_digit(cpf[:10], range(11, 1, -1))
    if int(cpf[10]) != second_digit:
        return False
    
    return True

# Formatar CPF (000.000.000-00)
def format_cpf(cpf):
    """
    Formata CPF removendo caracteres não numéricos e adicionando formatação
    """
    cpf = ''.join(filter(str.isdigit, str(cpf)))
    if len(cpf) == 11:
        return f"{cpf[:3]}.{cpf[3:6]}.{cpf[6:9]}-{cpf[9:]}"
    return cpf

# Gerar cupom único
def generate_coupon(name):
    import random
    # Só A-Z e 0-9: "Jéssica" virava ODONTOJÉSSICA, que o cliente digita errado ou o checkout recusa
    clean_name = re.sub(r'[^A-Z0-9]', '', normalizar_busca(name).upper())[:8]
    random_num = random.randint(10, 99)
    coupon = f"ODONTO{clean_name}{random_num}"
    
    while User.query.filter_by(coupon=coupon).first():
        random_num = random.randint(10, 99)
        coupon = f"ODONTO{clean_name}{random_num}"
    
    return coupon

# Criar admin padrão se não existir
def create_default_admin():
    with app.app_context():
        if not Admin.query.filter_by(username='admin').first():
            admin = Admin(
                username='admin',
                email='admin@odontomaster.com',
                password=generate_password_hash('adminmaster123'),
                name='Administrador'
            )
            db.session.add(admin)
            db.session.commit()
            print('Admin padrão criado: admin / adminmaster123')

# ==================== ROTAS DO USUÁRIO ====================

@app.route('/')
def home():
    user = get_current_user()
    admin = get_current_admin()
    
    if admin:
        return redirect(url_for('admin_dashboard'))
    if user:
        return redirect(url_for('dashboard'))
    return redirect(url_for('acesso'))  # visitante escolhe: "Já sou" ou "Quero ser" Embaixador

@app.route('/login', methods=['GET', 'POST'])
def login():
    # Se já está logado como User, redireciona
    user = get_current_user()
    if user:
        return redirect(url_for('dashboard'))
    
    if request.method == 'POST':
        data = request.get_json() if request.is_json else request.form
        cpf = data.get('cpf')
        password = data.get('password')
        
        # Validar e formatar CPF
        if not cpf:
            if request.is_json:
                return jsonify({'success': False, 'message': 'CPF é obrigatório!'}), 400
            flash('CPF é obrigatório!', 'error')
            return render_template('login.html')
        
        # Remover formatação e validar CPF
        cpf_clean = ''.join(filter(str.isdigit, str(cpf)))
        if not validate_cpf(cpf_clean):
            if request.is_json:
                return jsonify({'success': False, 'message': 'CPF inválido!'}), 400
            flash('CPF inválido!', 'error')
            return render_template('login.html')
        
        cpf_formatted = format_cpf(cpf_clean)
        user = User.query.filter_by(cpf=cpf_formatted).first()
        
        if user and check_password_hash(user.password, password):
            login_user_session(user)
            if request.is_json:
                return jsonify({'success': True, 'message': 'Login realizado com sucesso!', 'redirect': url_for('dashboard')})
            return redirect(url_for('dashboard'))
        else:
            if request.is_json:
                return jsonify({'success': False, 'message': 'CPF ou senha incorretos!'}), 401
            flash('CPF ou senha incorretos!', 'error')
    
    return render_template('login.html')

@app.route('/dashboard')
@user_required
def dashboard():
    user = get_current_user()
    return render_template('index.html', user=user)

@app.route('/api/user')
@user_required
def get_user():
    user = get_current_user()
    return jsonify(user.to_dict())

@app.route('/api/user/coupon')
@user_required
def get_user_coupon():
    """Retorna apenas o cupom atual do usuário logado"""
    user = get_current_user()
    return jsonify({
        'coupon': user.coupon
    })

@app.route('/api/ranking/top3')
@user_required
def api_ranking_top3():
    """Retorna os 3 usuários com maior total_sales (apenas nome e posição)"""
    try:
        # Top 3 do ano atual: em 1º de janeiro recomeça vazio (só entra quem já vendeu no ano)
        inicio, fim = intervalo_periodo(periodo_atual())
        vendas = func.sum(UserHistory.delta_total_sales)
        top_users = (db.session.query(User).join(UserHistory, UserHistory.user_id == User.id)
                     .filter(User.ativo.is_(True), UserHistory.created_at >= inicio, UserHistory.created_at < fim)
                     .group_by(User.id).having(vendas > 0).order_by(vendas.desc(), User.id).limit(3).all())
        
        # Preparar dados para retorno (apenas nome e posição)
        ranking = []
        positions = ['1º', '2º', '3º']
        
        for index, user in enumerate(top_users):
            ranking.append({
                'position': positions[index],
                'name': user.name
            })
        
        return jsonify(ranking)
    except Exception as e:
        return jsonify({'success': False, 'message': f'Erro ao buscar ranking: {str(e)}'}), 500

# ==================== TELAS DA REPAGINADA (conteúdo de demonstração) ====================

# Regulamento de reserva enquanto o admin não salva o oficial em Configurações (regulamento_texto()).
TEXTO_DEMO = ('Texto de demonstração. O conteúdo oficial será enviado pela Odonto Master. '
              'Aqui entram as regras de participação, os critérios de pontuação, os prazos do semestre, '
              'como as vendas com o seu cupom são contabilizadas e como os prêmios são entregues '
              'aos embaixadores que atingirem a meta.')
# Semeadas uma única vez, quando a tabela campanha nasce: mantém os ids 1–3 das inscrições
# feitas antes dela. O admin edita ou exclui como qualquer outra.
CAMPANHA_DEMO = {'titulo': 'Campanha daily', 'vagas': 10, 'resumo': 'Grave sua rotina na faculdade', 'premio': 'Kit Clínico',
                 'tarefa': '1 Reels em colab', 'descricao': TEXTO_DEMO, 'rede': 'instagram'}

@app.route('/acesso')
def acesso():
    return render_template('acesso.html')

# ==================== CADASTRO DE NOVOS EMBAIXADORES ====================

EMAIL_RE = re.compile(r'^[^@\s]+@[^@\s]+\.[^@\s]+$')
INSTAGRAM_RE = re.compile(r'^[A-Za-z0-9._]{1,30}$')
FOTOS_DIR = os.path.join(basedir, 'database', 'fotos')  # fora de images/, que é público
FOTO_MAX_BYTES = 5 * 1024 * 1024
FOTO_TIPOS = ((b'\xff\xd8\xff', 'jpg'), (b'\x89PNG\r\n\x1a\n', 'png'))  # assinatura → extensão

def validar_cadastro(data, admin=False):
    """Confere o formulário de cadastro. Retorna (campos, None) ou (None, (campo, mensagem)).
    admin=True é a edição na ficha do admin: só o nome é obrigatório (quem foi criado direto pelo
    admin não tem os outros dados), o que vier preenchido passa pelas mesmas regras; sem CPF nem termos."""
    texto = lambda chave: str(data.get(chave) or '').strip()
    digitos = lambda chave: ''.join(filter(str.isdigit, texto(chave)))
    vazio_ok = lambda chave: admin and not texto(chave)

    obrigatorios = (('nome', 'Nome completo', 100), ('endereco', 'Endereço completo', 200),
                    ('numero', 'Número', 10), ('bairro', 'Bairro', 100), ('faculdade', 'Faculdade', 150))
    campos = {}
    for chave, rotulo, limite in obrigatorios:
        valor = ' '.join(texto(chave).split())
        if not valor and chave != 'nome' and admin:
            campos[chave] = None
            continue
        if not valor:
            return None, (chave, f'Preencha o campo {rotulo}.')
        if len(valor) > limite:
            return None, (chave, f'{rotulo}: use no máximo {limite} caracteres.')
        campos[chave] = valor
    if not admin and len(campos['nome'].split()) < 2:
        return None, ('nome', 'Informe nome e sobrenome.')

    cep = digitos('cep')
    if vazio_ok('cep'):
        campos['cep'] = None
    elif len(cep) != 8:
        return None, ('cep', 'CEP deve ter 8 números.')
    else:
        campos['cep'] = f'{cep[:5]}-{cep[5:]}'

    email = texto('email').lower()
    if vazio_ok('email'):
        campos['email'] = None
    elif not EMAIL_RE.match(email) or len(email) > 120:
        return None, ('email', 'Informe um e-mail válido, como nome@exemplo.com.')
    else:
        campos['email'] = email

    if not admin:  # o CPF é o login: o admin não troca pela ficha
        cpf = digitos('cpf')
        if not validate_cpf(cpf):
            return None, ('cpf', 'CPF inválido. Confira os 11 números.')
        campos['cpf'] = format_cpf(cpf)

    telefone = digitos('telefone')
    if vazio_ok('telefone'):
        campos['telefone'] = None
    elif len(telefone) not in (10, 11):
        return None, ('telefone', 'Telefone deve ter DDD e número (10 ou 11 dígitos).')
    else:
        campos['telefone'] = telefone

    if vazio_ok('nascimento'):
        campos['nascimento'] = None
    else:
        nascimento = None
        for formato in ('%d/%m/%Y', '%Y-%m-%d'):  # o que a pessoa digita, ou ISO
            try:
                nascimento = datetime.strptime(texto('nascimento'), formato).date()
                break
            except ValueError:
                pass
        if nascimento is None:
            return None, ('nascimento', 'Informe a data de nascimento no formato dd/mm/aaaa.')
        if not (datetime(1900, 1, 1).date() <= nascimento < datetime.now().date()):
            return None, ('nascimento', 'Data de nascimento inválida.')
        campos['nascimento'] = nascimento

    semestre = texto('semestre')
    if not semestre and admin:
        campos['semestre'] = None
    elif not re.fullmatch(r'[0-9]{1,2}', semestre) or not 1 <= int(semestre) <= SEMESTRE_MAX:
        return None, ('semestre', f'Informe o semestre da faculdade, de 1 a {SEMESTRE_MAX}.')
    else:
        campos['semestre'] = int(semestre)

    instagram = texto('instagram').lstrip('@')
    if instagram and not INSTAGRAM_RE.match(instagram):
        return None, ('instagram', 'Instagram: use só letras, números, ponto e _.')
    campos['instagram'] = instagram or None

    if not admin and data.get('termos') is not True:
        return None, ('termos', 'Para continuar, aceite os termos e condições.')
    return campos, None

@app.route('/cadastro', methods=['GET', 'POST'])
def cadastro():
    if request.method == 'GET':
        return render_template('cadastro.html', regulamento=regulamento_texto())

    if not request.is_json:  # JSON exige preflight em outra origem: barra envio forjado de formulário
        return jsonify({'success': False, 'message': 'Envie o formulário pela página de cadastro.'}), 415
    campos, erro = validar_cadastro(request.get_json(silent=True) or {})
    if erro:
        return jsonify({'success': False, 'campo': erro[0], 'message': erro[1]}), 400

    if User.query.filter_by(cpf=campos['cpf']).first():
        return jsonify({'success': False, 'campo': 'cpf',
                        'message': 'Este CPF já é de um embaixador. Entre por "Já sou Embaixador".'}), 409
    if Cadastro.query.filter_by(cpf=campos['cpf']).first():
        return jsonify({'success': False, 'campo': 'cpf',
                        'message': 'Já recebemos um cadastro com este CPF. Aguarde a confirmação.'}), 409

    # shortcut: sem limite de envios por IP; se aparecer spam, pôr rate limit nesta rota.
    novo = Cadastro(termos_aceitos_em=datetime.now(timezone.utc).replace(tzinfo=None), **campos)  # UTC, como o resto
    db.session.add(novo)
    db.session.commit()
    session['cadastro_id'] = novo.id
    return jsonify({'success': True, 'redirect': url_for('cadastro_concluido')}), 201

@app.route('/cadastro/concluido')
def cadastro_concluido():
    pedido = Cadastro.query.get(session['cadastro_id']) if session.get('cadastro_id') else None
    if pedido is None:
        return redirect(url_for('cadastro'))
    return render_template('cadastro_concluido.html', pedido=pedido)

def ler_foto():
    """Foto do campo 'foto' do envio. Retorna ((bytes, extensão), None) ou (None, resposta de erro)."""
    if (request.content_length or 0) > FOTO_MAX_BYTES + 64 * 1024:
        return None, (jsonify({'success': False, 'message': 'A foto deve ter no máximo 5 MB.'}), 413)
    arquivo = request.files.get('foto')
    conteudo = arquivo.read(FOTO_MAX_BYTES + 1) if arquivo else b''
    if not conteudo:
        return None, (jsonify({'success': False, 'message': 'Escolha uma foto.'}), 400)
    if len(conteudo) > FOTO_MAX_BYTES:
        return None, (jsonify({'success': False, 'message': 'A foto deve ter no máximo 5 MB.'}), 413)
    # O tipo vem dos bytes do arquivo, nunca do nome ou do Content-Type enviados
    extensao = next((ext for assinatura, ext in FOTO_TIPOS if conteudo.startswith(assinatura)), None)
    if extensao is None and conteudo[:4] == b'RIFF' and conteudo[8:12] == b'WEBP':
        extensao = 'webp'
    if extensao is None:
        return None, (jsonify({'success': False, 'message': 'Envie a foto em JPG, PNG ou WebP.'}), 400)
    return (conteudo, extensao), None

@app.route('/cadastro/foto', methods=['GET', 'POST'])
def cadastro_foto():
    pedido = Cadastro.query.get(session['cadastro_id']) if session.get('cadastro_id') else None
    if pedido is None:
        return jsonify({'success': False, 'message': 'Faça o cadastro antes de enviar a foto.'}), 403
    if request.method == 'GET':
        # Só quem fez o cadastro (pela sessão) vê a própria foto; a pasta não é pública
        return enviar_foto(pedido.foto, 'private, no-store')
    foto, erro = ler_foto()
    if erro:
        return erro
    conteudo, extensao = foto

    os.makedirs(FOTOS_DIR, exist_ok=True)
    nome = f'cadastro-{pedido.id}.{extensao}'
    for antigo in os.listdir(FOTOS_DIR):  # reenvio troca a foto anterior
        if antigo.startswith(f'cadastro-{pedido.id}.') and antigo != nome:
            os.remove(os.path.join(FOTOS_DIR, antigo))
    with open(os.path.join(FOTOS_DIR, nome), 'wb') as destino:
        destino.write(conteudo)
    pedido.foto = nome
    db.session.commit()
    return jsonify({'success': True, 'message': 'Foto recebida! Obrigado.'})

# ==================== RECADASTRO DO SEMESTRE ====================
# Continuar = confere os dados (gravados na hora, regras do cadastro) + aceita o regulamento.
# Desativar = fica inativo: sai do ranking e das campanhas, e volta por esta mesma tela, quando quiser.

@app.route('/recadastro', methods=['GET', 'POST'])
@user_required
def recadastro():
    user = get_current_user()
    periodo = periodo_aberto()
    if request.method == 'GET':
        if not precisa_recadastro(user):
            return redirect(url_for('dashboard'))
        return render_template('recadastro.html', user=user, periodo=periodo, regulamento=regulamento_texto(),
                               valores=valores_dados(user, alteracao_pendente(user)))

    if not request.is_json:  # JSON exige preflight em outra origem: barra envio forjado de formulário
        return jsonify({'success': False, 'message': 'Envie pela tela Recadastro.'}), 415
    if not precisa_recadastro(user):  # já respondeu neste período (ou clique duplo)
        return jsonify({'success': False, 'message': 'Seu recadastro já foi confirmado.',
                        'redirect': url_for('dashboard')}), 409
    enviados = request.get_json(silent=True) or {}
    agora = datetime.now(timezone.utc).replace(tzinfo=None)  # UTC, como o resto

    if enviados.get('resposta') == 'desativar':
        if not user.ativo:
            return jsonify({'success': False, 'message': 'Seu cadastro já está pausado.'}), 409
        user.ativo = False
        db.session.add(RespostaRecadastro(user_id=user.id, periodo_id=periodo.id if periodo else None,
                                          resposta='desativar'))
        db.session.commit()
        return jsonify({'success': True, 'redirect': url_for('recadastro')})
    if enviados.get('resposta') != 'continuar':
        return jsonify({'success': False, 'message': 'Resposta inválida.'}), 400

    campos, erro = validar_cadastro({**{c: enviados.get(c) for c in CAMPOS_EDITAVEIS}, 'nome': user.name}, admin=True)
    if erro:
        return jsonify({'success': False, 'campo': erro[0], 'message': erro[1]}), 400
    # No recadastro os dados de contato são obrigatórios (o admin=True acima deixa todos opcionais)
    vazio = next((c for c in CAMPOS_EDITAVEIS if c != 'instagram' and not campos[c]), None)
    if vazio:
        return jsonify({'success': False, 'campo': vazio, 'message': f'Preencha o campo {CAMPOS_EDITAVEIS[vazio]}.'}), 400
    if enviados.get('termos') is not True:
        return jsonify({'success': False, 'campo': 'termos', 'message': 'Para continuar, aceite o regulamento.'}), 400

    mudancas = {CAMPOS_EDITAVEIS[c]: [exibir_dado(c, getattr(user, c)), exibir_dado(c, campos[c])]
                for c in CAMPOS_EDITAVEIS if campos[c] != getattr(user, c)}
    for campo in CAMPOS_EDITAVEIS:
        setattr(user, campo, campos[campo])
    pendente = alteracao_pendente(user)
    if pendente:  # o formulário veio preenchido com ela: o recadastro a substitui
        db.session.delete(pendente)
    user.ativo = True
    db.session.add(RespostaRecadastro(user_id=user.id, periodo_id=periodo.id if periodo else None, resposta='continuar',
                                      mudancas=json.dumps(mudancas, ensure_ascii=False) if mudancas else None,
                                      termos_aceitos_em=agora))
    db.session.commit()
    return jsonify({'success': True, 'redirect': url_for('dashboard', recadastro='ok')})

@app.route('/campanhas')
@user_required
def campanhas():
    hoje = hoje_brasil()
    inscricoes = get_current_user().inscricoes
    # "Minhas campanhas": aprovado e ainda não acabou (inclui as que vão começar); depois as encerradas
    # em que ele mandou o vídeo, que levam ao "Campanha encerrada!" (Figma 94:20)
    aceitas = [i for i in inscricoes if i.status == 'aprovado']
    minhas = (sorted((i.campanha for i in aceitas if i.campanha.fim >= hoje), key=lambda c: (c.fim, c.id))
              + sorted((i.campanha for i in aceitas if i.campanha.fim < hoje and i.video),
                       key=lambda c: (c.fim, c.id), reverse=True))
    aprovadas = {i.campanha_id for i in aceitas}
    pendentes = {i.campanha_id for i in inscricoes if i.status == 'pendente'}  # selo "Solicitado" (Figma 26:34)
    ativas = Campanha.query.filter(Campanha.inicio <= hoje, Campanha.fim >= hoje).order_by(Campanha.fim, Campanha.id)
    return render_template('campanhas.html', minhas=minhas, pendentes=pendentes,
                           campanhas=[c for c in ativas if c.id not in aprovadas])

@app.route('/campanhas/<int:campanha_id>')
@user_required
def campanha(campanha_id):
    escolhida = db.session.get(Campanha, campanha_id)
    if escolhida is None:
        abort(404)
    inscricao = InscricaoCampanha.query.filter_by(user_id=get_current_user().id, campanha_id=campanha_id).first()
    if escolhida.situacao != 'ativa' and not inscricao:  # fora do prazo, só quem já se inscreveu ainda vê
        abort(404)
    return render_template('campanha.html', campanha=escolhida, inscricao=inscricao,
                           video_max_mb=VIDEO_MAX_BYTES // (1024 * 1024))

@app.route('/campanhas/<int:campanha_id>/inscricao', methods=['POST'])
@user_required
def inscrever_campanha(campanha_id):
    if not request.is_json:  # JSON exige preflight em outra origem: barra envio forjado de formulário
        return jsonify({'success': False, 'message': 'Envie pela página da campanha.'}), 415
    escolhida = db.session.get(Campanha, campanha_id)
    if escolhida is None:
        return jsonify({'success': False, 'message': 'Campanha não encontrada.'}), 404
    if escolhida.situacao != 'ativa':
        return jsonify({'success': False, 'message': 'As inscrições desta campanha estão fechadas.'}), 409
    if escolhida.lotada:
        return jsonify({'success': False, 'message': 'As vagas desta campanha acabaram.'}), 409

    user_id = get_current_user().id
    if not InscricaoCampanha.query.filter_by(user_id=user_id, campanha_id=campanha_id).first():
        db.session.add(InscricaoCampanha(user_id=user_id, campanha_id=campanha_id))
        try:
            db.session.commit()
        except IntegrityError:  # clique duplo: a outra requisição já gravou a mesma inscrição
            db.session.rollback()
    return jsonify({'success': True})

# shortcut: limite de 200 MB pensado para um Reels de celular; com vídeos maiores ou muitos
# embaixadores, mandar direto para um armazenamento de arquivos (S3 ou similar) em vez do disco.
VIDEOS_DIR = os.path.join(basedir, 'database', 'videos')  # fora de images/, que é público
VIDEO_MAX_BYTES = 200 * 1024 * 1024

def tipo_video(inicio):
    """Extensão pelo começo do arquivo (MP4/MOV têm 'ftyp' no byte 4; WebM começa com EBML)."""
    if inicio[4:8] == b'ftyp':
        return 'mov' if inicio[8:12] == b'qt  ' else 'mp4'
    if inicio.startswith(b'\x1a\x45\xdf\xa3'):
        return 'webm'
    return None

@app.route('/campanhas/<int:campanha_id>/video', methods=['POST'])
@user_required
def enviar_video(campanha_id):
    # Formulário de outro site não consegue mandar este cabeçalho (exigiria permissão de CORS)
    if request.headers.get('X-Requested-With') != 'fetch':
        return jsonify({'success': False, 'message': 'Envie pela página da campanha.'}), 415
    inscricao = InscricaoCampanha.query.filter_by(user_id=get_current_user().id, campanha_id=campanha_id).first()
    if inscricao is None or inscricao.status != 'aprovado':
        return jsonify({'success': False, 'message': 'Só quem está participando pode enviar o vídeo.'}), 403
    if inscricao.campanha.situacao != 'ativa':
        return jsonify({'success': False, 'message': 'O envio de vídeos desta campanha está fechado.'}), 409
    if (request.content_length or 0) > VIDEO_MAX_BYTES + 64 * 1024:
        return jsonify({'success': False, 'message': 'O vídeo deve ter no máximo 200 MB.'}), 413

    arquivo = request.files.get('video')
    extensao = tipo_video(arquivo.stream.read(12)) if arquivo else None
    if not arquivo:
        return jsonify({'success': False, 'message': 'Escolha um vídeo.'}), 400
    if extensao is None:  # o tipo vem dos bytes, nunca do nome ou do Content-Type enviados
        return jsonify({'success': False, 'message': 'Envie o vídeo em MP4, MOV ou WebM.'}), 400
    arquivo.stream.seek(0)

    os.makedirs(VIDEOS_DIR, exist_ok=True)
    nome = f'inscricao-{inscricao.id}.{extensao}'
    caminho = os.path.join(VIDEOS_DIR, nome)
    arquivo.save(caminho)
    if os.path.getsize(caminho) > VIDEO_MAX_BYTES:  # content_length pode faltar (envio em partes)
        os.remove(caminho)
        return jsonify({'success': False, 'message': 'O vídeo deve ter no máximo 200 MB.'}), 413
    if inscricao.video and inscricao.video != nome:  # reenvio com outro formato troca o arquivo anterior
        antigo = os.path.join(VIDEOS_DIR, inscricao.video)
        if os.path.exists(antigo):
            os.remove(antigo)
    inscricao.video = nome
    inscricao.video_enviado_em = datetime.now(timezone.utc).replace(tzinfo=None)
    db.session.commit()
    return jsonify({'success': True, 'message': 'Vídeo enviado! Obrigada por participar.'})

@app.route('/minha-foto', methods=['GET', 'POST'])
@user_required
def minha_foto():
    """GET mostra a foto do perfil; POST troca (menu lateral e Dados Pessoais). Vale na hora, sem aprovação."""
    user = get_current_user()
    if request.method == 'GET':
        return enviar_foto(user.foto)
    if request.headers.get('X-Requested-With') != 'fetch':  # outro site não manda este cabeçalho sem CORS
        return jsonify({'success': False, 'message': 'Envie pelo app.'}), 415
    foto, erro = ler_foto()
    if erro:
        return erro
    conteudo, extensao = foto
    os.makedirs(FOTOS_DIR, exist_ok=True)
    nome = f'user-{user.id}-{secrets.token_hex(4)}.{extensao}'
    with open(os.path.join(FOTOS_DIR, nome), 'wb') as destino:
        destino.write(conteudo)
    trocar_foto(user, nome)
    return jsonify({'success': True, 'message': 'Foto atualizada!'})

def trocar_foto(user, nome):
    """Troca (ou tira, com None) a foto do embaixador e apaga o arquivo antigo."""
    antigo = user.foto
    user.foto = nome
    if antigo:  # o pedido de cadastro aprovado aponta para o mesmo arquivo da foto herdada
        Cadastro.query.filter_by(foto=antigo).update({'foto': None})
    db.session.commit()
    apagar_foto(antigo)

def apagar_arquivo(pasta, arquivo):
    """Sempre chamada DEPOIS do commit. Se falhar (no Windows, arquivo aberto por um download ou antivírus),
    não pode virar "Erro ao excluir" de algo que já saiu do banco: registra e segue.
    shortcut: o arquivo que falhou fica órfão em disco; limpar à mão se o log acusar muitos."""
    if not arquivo:
        return
    try:
        os.remove(os.path.join(pasta, arquivo))
    except FileNotFoundError:
        pass
    except OSError as erro:
        app.logger.warning('Arquivo não apagado (%s): %s', os.path.join(pasta, arquivo), erro)

def apagar_foto(arquivo):
    apagar_arquivo(FOTOS_DIR, arquivo)

def enviar_foto(arquivo, cache='private, no-cache'):
    """Foto de database/fotos/ (pasta não pública). no-cache revalida pelo ETag: troca de foto aparece na hora."""
    if not arquivo or not os.path.exists(os.path.join(FOTOS_DIR, arquivo)):
        abort(404)
    resposta = send_from_directory(FOTOS_DIR, arquivo, max_age=0)
    resposta.headers['Cache-Control'] = cache
    resposta.headers['X-Content-Type-Options'] = 'nosniff'
    return resposta

# ==================== MENU LATERAL DO EMBAIXADOR (Figma 94:191) ====================

CARDS_DIR = os.path.join(basedir, 'database', 'cards')  # fora de images/, que é público
CARD_MAX_BYTES = 15 * 1024 * 1024
# O que o embaixador pode mudar em "Dados Pessoais". Nome e CPF (o login) só o admin troca.
CAMPOS_EDITAVEIS = {'email': 'E-mail', 'telefone': 'Telefone', 'nascimento': 'Nascimento', 'instagram': 'Instagram',
                    'faculdade': 'Faculdade', 'semestre': 'Semestre', 'cep': 'CEP', 'bairro': 'Bairro', 'endereco': 'Endereço', 'numero': 'Número'}

def exibir_dado(campo, valor):
    """Valor de contato como a pessoa lê: telefone com máscara, data dd/mm/aaaa, Instagram com @."""
    if not valor:
        return ''
    if campo == 'telefone':
        return formatar_telefone(valor)
    if campo == 'nascimento':
        return valor.strftime('%d/%m/%Y')
    if campo == 'instagram':
        return '@' + valor
    return valor

def linhas_alteracao(alteracao):
    """[(rótulo, valor atual, valor pedido)] para mostrar a alteração ao admin e ao embaixador."""
    return [(CAMPOS_EDITAVEIS[campo], exibir_dado(campo, getattr(alteracao.user, campo)), exibir_dado(campo, valor))
            for campo, valor in alteracao.campos.items()]

def alteracao_pendente(user):
    return next((a for a in reversed(user.alteracoes) if a.status == 'pendente'), None)

def valores_dados(user, pendente):
    """Valores do formulário de dados: a alteração pendente, se houver, senão o que está gravado."""
    return {c: exibir_dado(c, (pendente.campos if pendente else {}).get(c, getattr(user, c))) for c in CAMPOS_EDITAVEIS}

@app.route('/dados', methods=['GET', 'POST'])
@user_required
def dados_pessoais():
    user = get_current_user()
    pendente = alteracao_pendente(user)
    if request.method == 'GET':
        ultima = user.alteracoes[-1] if user.alteracoes else None
        return render_template('dados.html', user=user, pendente=pendente,
                               recusada=ultima if ultima and ultima.status == 'recusado' else None,
                               linhas=linhas_alteracao(pendente) if pendente else [],
                               valores=valores_dados(user, pendente))

    if not request.is_json:  # JSON exige preflight em outra origem: barra envio forjado de formulário
        return jsonify({'success': False, 'message': 'Envie pela tela Dados Pessoais.'}), 415
    enviados = request.get_json(silent=True) or {}
    campos, erro = validar_cadastro({**{c: enviados.get(c) for c in CAMPOS_EDITAVEIS}, 'nome': user.name}, admin=True)
    if erro:
        return jsonify({'success': False, 'campo': erro[0], 'message': erro[1]}), 400
    mudancas = {c: campos[c] for c in CAMPOS_EDITAVEIS if campos[c] != getattr(user, c)}
    if not mudancas:
        return jsonify({'success': False, 'message': 'Nenhum dado foi alterado.'}), 400
    if pendente:  # a nova solicitação substitui a que ainda não foi analisada
        db.session.delete(pendente)
    if mudancas.get('nascimento'):
        mudancas['nascimento'] = mudancas['nascimento'].isoformat()
    db.session.add(AlteracaoDados(user_id=user.id, dados=json.dumps(mudancas, ensure_ascii=False)))
    db.session.commit()
    return jsonify({'success': True, 'redirect': url_for('dados_pessoais')})

@app.route('/dados/alteracao', methods=['DELETE'])
@user_required
def cancelar_alteracao():
    pendente = alteracao_pendente(get_current_user())
    if pendente is None:
        return jsonify({'success': False, 'message': 'Não há solicitação pendente.'}), 404
    db.session.delete(pendente)
    db.session.commit()
    return jsonify({'success': True, 'message': 'Solicitação cancelada.'})

@app.route('/regulamento')
@user_required
def regulamento():
    return render_template('regulamento.html', regulamento=regulamento_texto())

def enviar_card(user, baixar):
    if not user.card or not os.path.exists(os.path.join(CARDS_DIR, user.card)):
        abort(404)
    extensao = user.card.rsplit('.', 1)[-1]
    resposta = send_from_directory(CARDS_DIR, user.card, max_age=0, as_attachment=baixar,
                                   download_name=f'card-embaixamaster-{user.coupon}.{extensao}'.lower())
    resposta.headers['Cache-Control'] = 'private, no-cache'
    resposta.headers['X-Content-Type-Options'] = 'nosniff'
    return resposta

def apagar_card(arquivo):
    apagar_arquivo(CARDS_DIR, arquivo)

@app.route('/meu-card')
@user_required
def meu_card():
    return enviar_card(get_current_user(), baixar=True)

@app.route('/logout')
def logout():
    logout_user_session()  # Remove apenas sessão do user
    return redirect(url_for('login'))

# ==================== ROTAS DO ADMINISTRADOR ====================

@app.route('/admin')
def admin_home():
    return redirect(url_for('admin_login'))

@app.route('/admin/login', methods=['GET', 'POST'])
def admin_login():
    # Se já está logado como Admin, redireciona
    admin = get_current_admin()
    if admin:
        return redirect(url_for('admin_dashboard'))
    
    if request.method == 'POST':
        data = request.get_json() if request.is_json else request.form
        username = data.get('username')
        password = data.get('password')
        
        admin = Admin.query.filter_by(username=username).first()
        
        if admin and check_password_hash(admin.password, password):
            login_admin_session(admin)
            if request.is_json:
                return jsonify({'success': True, 'message': 'Login realizado com sucesso!', 'redirect': url_for('admin_dashboard')})
            return redirect(url_for('admin_dashboard'))
        else:
            if request.is_json:
                return jsonify({'success': False, 'message': 'Usuário ou senha incorretos!'}), 401
            flash('Usuário ou senha incorretos!', 'error')
    
    return render_template('admin/login.html')

@app.route('/admin/dashboard')
@admin_required
def admin_dashboard():
    admin = get_current_admin()
    users = User.query.order_by(User.id.desc()).all()
    sales_map = get_sales_last_semester_by_user()
    periodos = periodos_disponiveis()
    periodo = request.args.get('periodo') if request.args.get('periodo') in periodos else periodo_atual()
    totais = totais_no_periodo(periodo)
    for user in users:
        user.sales_last_semester = sales_map.get(user.id, 0.0)
        user.vendas_periodo, user.listas_periodo = totais.get(user.id, (0.0, 0))
    total_users = len(users)
    total_sales = sum(u.vendas_periodo for u in users)
    total_lists = sum(u.listas_periodo for u in users)
    
    stats = {
        'total_users': total_users,
        'total_sales': total_sales,
        'total_lists': total_lists
    }
    
    # Para o "Novo Embaixador" já entrar numa campanha: só as que ainda aceitam participantes
    campanhas = [c for c in Campanha.query.order_by(Campanha.inicio) if c.situacao != 'encerrada' and not c.lotada]
    inicio, fim = intervalo_periodo(periodo)
    return render_template('admin/dashboard.html', admin=admin, users=users, stats=stats, campanhas=campanhas,
                           periodo=periodo, periodos=[(c, rotulo_periodo(c)) for c in periodos],
                           # registrar lista e editar sempre lançam agora: no período passado, só leitura
                           periodo_editavel=inicio <= datetime.now(timezone.utc).replace(tzinfo=None) < fim)

@app.route('/admin/api/users')
@admin_required
def admin_get_users():
    users = User.query.order_by(User.id.desc()).all()
    sales_map = get_sales_last_semester_by_user()
    periodo = request.args.get('periodo')
    totais = totais_no_periodo(periodo if periodo in periodos_disponiveis() else periodo_atual())
    return jsonify([
        serialize_admin_user(u, sales_map.get(u.id, 0.0), totais.get(u.id, (0.0, 0)))
        for u in users
    ])

@app.route('/admin/api/users/sales-period')
@admin_required
def admin_get_sales_period():
    """Soma vendas do histórico por embaixador no intervalo informado (YYYY-MM-DD)."""
    start_raw = (request.args.get('start') or '').strip()
    end_raw = (request.args.get('end') or '').strip()

    start_dt = parse_filter_date(start_raw) if start_raw else None
    end_dt = parse_filter_date(end_raw, end_of_day=True) if end_raw else None

    if start_raw and start_dt is None:
        return jsonify({'success': False, 'message': 'Data inicial inválida!'}), 400
    if end_raw and end_dt is None:
        return jsonify({'success': False, 'message': 'Data final inválida!'}), 400
    if start_dt and end_dt and start_dt > end_dt:
        return jsonify({'success': False, 'message': 'A data inicial deve ser anterior à data final!'}), 400

    sales_map = get_sales_by_user_in_period(start_dt, end_dt)
    return jsonify({str(user_id): total for user_id, total in sales_map.items()})

@app.route('/admin/api/user', methods=['POST'])
@admin_required
def admin_create_user():
    data = request.get_json()
    
    # Verificar se os dados foram recebidos
    if not data:
        return jsonify({'success': False, 'message': 'Dados não fornecidos!'}), 400
    
    name = data.get('name')
    cpf = data.get('cpf')
    password = data.get('password')
    
    if not all([name, cpf, password]):
        return jsonify({'success': False, 'message': 'Todos os campos são obrigatórios!'}), 400
    
    if len(password) < 6:
        return jsonify({'success': False, 'message': 'A senha deve ter pelo menos 6 caracteres!'}), 400
    
    # Validar e formatar CPF
    cpf_clean = ''.join(filter(str.isdigit, str(cpf)))
    if not validate_cpf(cpf_clean):
        return jsonify({'success': False, 'message': 'CPF inválido!'}), 400
    
    cpf_formatted = format_cpf(cpf_clean)
    
    if User.query.filter_by(cpf=cpf_formatted).first():
        return jsonify({'success': False, 'message': 'Este CPF já está cadastrado!'}), 400

    campanha = None
    if data.get('campanha_id'):
        try:
            campanha = db.session.get(Campanha, int(data['campanha_id']))
        except (TypeError, ValueError):
            pass
        if campanha is None or campanha.situacao == 'encerrada':
            return jsonify({'success': False, 'message': 'Escolha uma campanha que ainda não terminou.'}), 400
        if campanha.lotada:
            return jsonify({'success': False, 'message': CAMPANHA_LOTADA}), 409
    
    try:
        hashed_password = generate_password_hash(password)
        coupon = generate_coupon(name)
        
        new_user = User(
            name=name,
            cpf=cpf_formatted,
            password=hashed_password,
            coupon=coupon,
            total_sales=0.0,
            total_lists=0
        )
        
        db.session.add(new_user)
        # Quem veio do formulário "Quero ser Embaixador" leva a foto e tem o pedido aprovado
        pedido = Cadastro.query.filter_by(cpf=cpf_formatted).first()
        if pedido:
            new_user.foto = pedido.foto
            copiar_contato_do_pedido(new_user, pedido)
            pedido.status = 'aprovado'
        if campanha:  # entra já aprovado, como no "Adicionar participante" da campanha
            db.session.add(InscricaoCampanha(user=new_user, campanha=campanha, status='aprovado'))
        db.session.commit()
        
        return jsonify({
            'success': True,
            'message': f'Embaixador cadastrado e incluído em "{campanha.titulo}"!' if campanha else 'Usuário cadastrado com sucesso!',
            'user': {
                'id': new_user.id,
                'name': new_user.name,
                'cpf': new_user.cpf,
                'coupon': new_user.coupon,
                'total_sales': new_user.total_sales,
                'total_lists': new_user.total_lists,
                'goal': new_user.goal
            }
        })
    except Exception as e:
        db.session.rollback()
        import traceback
        print(f"Erro ao criar usuário: {str(e)}")
        print(traceback.format_exc())
        return jsonify({'success': False, 'message': f'Erro ao criar usuário: {str(e)}'}), 500

@app.route('/admin/api/user/<int:user_id>', methods=['GET'])
@admin_required
def admin_get_user(user_id):
    user = User.query.get_or_404(user_id)
    return jsonify({
        'id': user.id,
        'name': user.name,
        'foto': bool(user.foto),
        'cpf': user.cpf,
        'coupon': user.coupon,
        'total_sales': user.totais()[0],
        'total_lists': user.totais()[1],
        'goal': user.goal
    })

@app.route('/admin/api/user/<int:user_id>', methods=['PUT'])
@admin_required
def admin_update_user(user_id):
    user = User.query.get_or_404(user_id)
    data = request.get_json()
    
    try:
        # O modal mostra e edita os valores do ano atual; a diferença vira um lançamento de agora
        vendas_ano, listas_ano = user.totais()

        # Validar e atualizar cupom se fornecido
        if 'coupon' in data:
            new_coupon = data['coupon'].strip().upper()
            if not new_coupon:
                return jsonify({'success': False, 'message': 'O cupom não pode estar vazio!'}), 400
            
            # Verificar se o cupom já existe em outro usuário
            existing_user = User.query.filter_by(coupon=new_coupon).first()
            if existing_user and existing_user.id != user.id:
                return jsonify({'success': False, 'message': f'Cupom "{new_coupon}" já está em uso por outro embaixador!'}), 400
            
            user.coupon = new_coupon
        
        delta_sales = float(data['total_sales']) - vendas_ano if 'total_sales' in data else 0.0
        delta_lists = int(data['total_lists']) - listas_ano if 'total_lists' in data else 0
        user.total_sales = float(user.total_sales or 0.0) + delta_sales  # acumulado de todos os anos
        user.total_lists = int(user.total_lists or 0) + delta_lists

        # Se houve alguma alteração relevante, registrar histórico
        if delta_sales != 0.0 or delta_lists != 0:
            admin = get_current_admin()
            history_entry = UserHistory(
                user_id=user.id,
                admin_id=admin.id if admin else None,
                delta_total_sales=delta_sales,
                delta_total_lists=delta_lists
            )
            db.session.add(history_entry)
        
        db.session.commit()
        
        return jsonify({
            'success': True,
            'message': 'Dados atualizados com sucesso!',
            'user': {
                'id': user.id,
                'name': user.name,
                'coupon': user.coupon,
                'total_sales': user.totais()[0],
                'total_lists': user.totais()[1],
                'goal': user.goal
            }
        })
    except Exception as e:
        db.session.rollback()
        return jsonify({'success': False, 'message': f'Erro ao atualizar: {str(e)}'}), 500


@app.route('/admin/api/user/<int:user_id>/history')
@admin_required
def admin_get_user_history(user_id):
    """
    Retorna o histórico de alterações de vendas, listas e meta de um usuário,
    ordenado da alteração mais recente para a mais antiga.
    """
    # Garante que o usuário existe (404 caso contrário)
    User.query.get_or_404(user_id)

    try:
        consulta = UserHistory.query.filter_by(user_id=user_id)
        if request.args.get('periodo') in periodos_disponiveis():  # o período escolhido na seção Listas
            inicio, fim = intervalo_periodo(request.args['periodo'])
            consulta = consulta.filter(UserHistory.created_at >= inicio, UserHistory.created_at < fim)
        history_entries = consulta.order_by(UserHistory.created_at.desc()).all()

        return jsonify([
            {
                'id': entry.id,
                'created_at': entry.created_at.isoformat() if entry.created_at else None,
                'delta_total_sales': entry.delta_total_sales,
                'delta_total_lists': entry.delta_total_lists,
                'delta_goal': entry.delta_goal,
                'list_name': entry.list_name,
                'list_value': entry.list_value,
                'invoice_number': entry.invoice_number
            }
            for entry in history_entries
        ])
    except OperationalError as e:
        error_msg = str(e)
        # Se a tabela de histórico ainda não existir (ex: após deploy),
        # ou se as novas colunas ainda não existirem, criamos/ajustamos a estrutura
        if 'no such table: user_history' in error_msg:
            with app.app_context():
                db.create_all()
                migrate_user_history_add_list_fields()
            return jsonify([])
        if 'no such column: list_name' in error_msg or 'no such column: list_value' in error_msg or 'no such column: invoice_number' in error_msg:
            with app.app_context():
                migrate_user_history_add_list_fields()
            # Tenta novamente após migração
            history_entries = (
                UserHistory.query
                .filter_by(user_id=user_id)
                .order_by(UserHistory.created_at.desc())
                .all()
            )
            return jsonify([
                {
                    'id': entry.id,
                    'created_at': entry.created_at.isoformat() if entry.created_at else None,
                    'delta_total_sales': entry.delta_total_sales,
                    'delta_total_lists': entry.delta_total_lists,
                    'delta_goal': entry.delta_goal,
                    'list_name': entry.list_name,
                    'list_value': entry.list_value,
                    'invoice_number': entry.invoice_number
                }
                for entry in history_entries
            ])
        raise


@app.route('/admin/api/user/<int:user_id>/list', methods=['POST'])
@admin_required
def admin_add_list(user_id):
    """
    Cadastra uma nova lista para o embaixador:
    - Soma o valor informado em total_sales
    - Incrementa total_lists em 1
    - Registra entrada no histórico com nome e valor da lista
    """
    user = User.query.get_or_404(user_id)
    data = request.get_json() or {}

    list_name = (data.get('name') or '').strip()
    list_value_raw = data.get('value')
    invoice_number = (data.get('invoice_number') or '').strip()

    if not list_name:
        return jsonify({'success': False, 'message': 'O nome da lista é obrigatório!'}), 400

    try:
        list_value = float(list_value_raw)
    except (TypeError, ValueError):
        return jsonify({'success': False, 'message': 'Valor da lista inválido!'}), 400

    if list_value <= 0:
        return jsonify({'success': False, 'message': 'O valor da lista deve ser maior que zero!'}), 400

    try:
        # Atualizar usuário
        old_total_sales = float(user.total_sales or 0.0)
        old_total_lists = int(user.total_lists or 0)

        user.total_sales = old_total_sales + list_value
        user.total_lists = old_total_lists + 1

        # Registrar histórico desta lista
        admin = get_current_admin()
        history_entry = UserHistory(
            user_id=user.id,
            admin_id=admin.id if admin else None,
            delta_total_sales=list_value,
            delta_total_lists=1,
            delta_goal=0.0,
            list_name=list_name,
            list_value=list_value,
            invoice_number=invoice_number if invoice_number else None
        )
        db.session.add(history_entry)

        db.session.commit()

        return jsonify({
            'success': True,
            'message': 'Lista cadastrada com sucesso!',
            'user': {
                'id': user.id,
                'name': user.name,
                'cpf': user.cpf,
                'coupon': user.coupon,
                'total_sales': user.totais()[0],
                'total_lists': user.totais()[1],
                'goal': user.goal
            }
        })
    except OperationalError as e:
        error_msg = str(e)
        # Se a tabela de histórico ainda não tiver as novas colunas,
        # ajusta a estrutura e informa erro amigável para tentar novamente.
        if 'no such column: list_name' in error_msg or 'no such column: list_value' in error_msg or 'no such column: invoice_number' in error_msg:
            db.session.rollback()
            with app.app_context():
                migrate_user_history_add_list_fields()
            return jsonify({'success': False, 'message': 'Estrutura de histórico atualizada. Tente cadastrar a lista novamente.'}), 500
        db.session.rollback()
        return jsonify({'success': False, 'message': f'Erro ao cadastrar lista: {str(e)}'}), 500
    except Exception as e:
        db.session.rollback()
        return jsonify({'success': False, 'message': f'Erro ao cadastrar lista: {str(e)}'}), 500

@app.route('/admin/api/user/<int:user_id>', methods=['DELETE'])
@admin_required
def admin_delete_user(user_id):
    user = User.query.get_or_404(user_id)
    
    try:
        # A relação User.history_entries está configurada com
        # cascade='all, delete-orphan', então o histórico será
        # removido automaticamente junto com o usuário.
        inscricoes = list(user.inscricoes)
        foto, card = user.foto, user.card
        # O pedido de cadastro vai junto: senão o CPF fica barrado no "Quero ser Embaixador"
        Cadastro.query.filter_by(cpf=user.cpf).delete()
        db.session.delete(user)
        db.session.commit()
        for inscricao in inscricoes:  # os vídeos das campanhas ficam em disco, fora do banco
            apagar_video(inscricao)
        apagar_foto(foto)
        apagar_card(card)
        return jsonify({'success': True, 'message': 'Usuário excluído com sucesso!'})
    except OperationalError as e:
        # Caso a tabela de histórico ainda não exista em algum ambiente,
        # criamos as tabelas e tentamos novamente uma única vez.
        if 'no such table: user_history' in str(e):
            db.session.rollback()
            with app.app_context():
                db.create_all()
            try:
                user = User.query.get_or_404(user_id)
                db.session.delete(user)
                db.session.commit()
                return jsonify({'success': True, 'message': 'Usuário excluído com sucesso!'})
            except Exception as inner_e:
                db.session.rollback()
                return jsonify({'success': False, 'message': f'Erro ao excluir: {str(inner_e)}'}), 500
        db.session.rollback()
        return jsonify({'success': False, 'message': f'Erro ao excluir: {str(e)}'}), 500
    except Exception as e:
        db.session.rollback()
        return jsonify({'success': False, 'message': f'Erro ao excluir: {str(e)}'}), 500

# ==================== EMBAIXADORES (ADMIN) ====================
# Lista de embaixadores e de pedidos do "Quero ser Embaixador" aguardando liberação, e a ficha de cada um.
# Liberar um pedido usa o POST /admin/api/user, que herda foto e contato do pedido pelo CPF.

def resumo_embaixador(u):
    return {'id': u.id, 'nome': u.name, 'cpf': u.cpf, 'cupom': u.coupon, 'email': u.email,
            'telefone': formatar_telefone(u.telefone), 'faculdade': u.faculdade, 'semestre': u.semestre, 'foto': bool(u.foto),
            'vendas': u.total_sales or 0, 'campanhas': sum(1 for i in u.inscricoes if i.status == 'aprovado'),
            'ativo': u.ativo}

SITUACAO_RECADASTRO = {'confirmou': 'Confirmou', 'desativou': 'Desativou', 'sem_resposta': 'Não respondeu',
                       'inativo': 'Inativo'}

def resumo_recadastro(u, periodo):
    situacao, resposta = situacao_recadastro(u, periodo)
    return {'id': u.id, 'nome': u.name, 'cpf': u.cpf, 'foto': bool(u.foto), 'situacao': situacao,
            'situacao_rotulo': SITUACAO_RECADASTRO[situacao],
            'respondido_em': data_hora(resposta.created_at) if resposta else '',
            'campos': ', '.join(resposta.linhas) if resposta else ''}

def resumo_pedido(p):
    return {'id': p.id, 'nome': p.nome, 'cpf': p.cpf, 'email': p.email, 'telefone': formatar_telefone(p.telefone),
            'faculdade': p.faculdade, 'semestre': p.semestre, 'foto': bool(p.foto), 'enviado_em': data_hora(p.created_at)}

@app.route('/admin/embaixadores')
@admin_required
def admin_embaixadores():
    dados = {'embaixadores': [resumo_embaixador(u) for u in User.query.order_by(User.name)],
             'pedidos': [resumo_pedido(p) for p in
                         Cadastro.query.filter_by(status='pendente').order_by(Cadastro.created_at, Cadastro.id)],
             'alteracoes': [{'id': a.id, 'user_id': a.user_id, 'nome': a.user.name, 'cpf': a.user.cpf,
                             'foto': bool(a.user.foto), 'enviado_em': data_hora(a.created_at),
                             'campos': ', '.join(CAMPOS_EDITAVEIS[c] for c in a.campos)}
                            for a in AlteracaoDados.query.filter_by(status='pendente').order_by(AlteracaoDados.id)]}
    # Aba Recadastro: o período aberto ou, sem ele, o último (para ver quem respondeu)
    periodo = periodo_aberto() or PeriodoRecadastro.query.order_by(PeriodoRecadastro.fim.desc(),
                                                                   PeriodoRecadastro.id.desc()).first()
    dados['recadastro'] = [resumo_recadastro(u, periodo) for u in User.query.order_by(User.name)] if periodo else []
    return render_template('admin/embaixadores.html', admin=get_current_admin(), dados=dados, periodo=periodo)

@app.route('/admin/embaixadores/<int:user_id>')
@admin_required
def admin_embaixador(user_id):
    user = db.session.get(User, user_id) or abort(404)
    inscricoes = sorted(user.inscricoes, key=lambda i: i.campanha.fim, reverse=True)
    historico = (UserHistory.query.filter_by(user_id=user.id)
                 .order_by(UserHistory.created_at.desc(), UserHistory.id.desc()).limit(10).all())
    alteracao = alteracao_pendente(user)
    return render_template('admin/embaixador.html', admin=get_current_admin(), pessoa=user, nome=user.name,
                           pedido=Cadastro.query.filter_by(cpf=user.cpf).first(),
                           inscricoes=inscricoes, historico=historico, alteracao=alteracao,
                           linhas_alteracao=linhas_alteracao(alteracao) if alteracao else [],
                           respostas=list(reversed(user.respostas_recadastro)))

@app.route('/admin/pedidos/<int:pedido_id>')
@admin_required
def admin_pedido(pedido_id):
    pedido = db.session.get(Cadastro, pedido_id) or abort(404)
    user = User.query.filter_by(cpf=pedido.cpf).first()
    if user:  # já liberado: a ficha certa é a do embaixador
        return redirect(url_for('admin_embaixador', user_id=user.id))
    campanhas = [c for c in Campanha.query.order_by(Campanha.inicio) if c.situacao != 'encerrada' and not c.lotada]
    return render_template('admin/embaixador.html', admin=get_current_admin(), pessoa=pedido, nome=pedido.nome,
                           pedido=pedido, campanhas=campanhas)

@app.route('/admin/embaixadores/<int:user_id>/foto')
@admin_required
def admin_foto_embaixador(user_id):
    return enviar_foto((db.session.get(User, user_id) or abort(404)).foto)

@app.route('/admin/api/embaixadores/<int:user_id>/foto', methods=['DELETE'])
@admin_required
def admin_remover_foto(user_id):
    """A foto do perfil vale sem aprovação; o admin tira a que for inadequada."""
    user = db.session.get(User, user_id)
    if user is None or not user.foto:
        return jsonify({'success': False, 'message': 'Este embaixador não tem foto.'}), 404
    trocar_foto(user, None)
    return jsonify({'success': True, 'message': 'Foto removida. O embaixador pode enviar outra pelo app.'})

@app.route('/admin/pedidos/<int:pedido_id>/foto')
@admin_required
def admin_foto_pedido(pedido_id):
    return enviar_foto((db.session.get(Cadastro, pedido_id) or abort(404)).foto)

@app.route('/admin/api/embaixadores/<int:user_id>', methods=['PUT'])
@admin_required
def admin_editar_embaixador(user_id):
    """Ficha: nome e dados de contato. Cupom, vendas, listas e meta seguem no modal da seção Listas."""
    user = db.session.get(User, user_id)
    if user is None:
        return jsonify({'success': False, 'message': 'Embaixador não encontrado.'}), 404
    if not request.is_json:
        return jsonify({'success': False, 'message': 'Envie pela ficha do embaixador.'}), 415
    campos, erro = validar_cadastro(request.get_json(silent=True) or {}, admin=True)
    if erro:
        return jsonify({'success': False, 'campo': erro[0], 'message': erro[1]}), 400
    user.name = campos.pop('nome')
    for campo, valor in campos.items():
        setattr(user, campo, valor)
    db.session.commit()
    return jsonify({'success': True, 'message': 'Dados atualizados!'})

@app.route('/admin/api/alteracoes/<int:alteracao_id>', methods=['PUT'])
@admin_required
def admin_decidir_alteracao(alteracao_id):
    """Aprovar aplica os campos pedidos no embaixador; recusar só registra a decisão (ele vê o aviso)."""
    alteracao = db.session.get(AlteracaoDados, alteracao_id)
    if alteracao is None or alteracao.status != 'pendente':
        return jsonify({'success': False, 'message': 'Solicitação não encontrada ou já analisada.'}), 404
    decisao = (request.get_json(silent=True) or {}).get('decisao')
    if decisao not in ('aprovado', 'recusado'):
        return jsonify({'success': False, 'message': 'Decisão inválida.'}), 400
    if decisao == 'aprovado':
        for campo, valor in alteracao.campos.items():
            setattr(alteracao.user, campo, valor)
    alteracao.status = decisao
    alteracao.decidido_em = datetime.now(timezone.utc).replace(tzinfo=None)
    db.session.commit()
    return jsonify({'success': True,
                    'message': 'Alteração aprovada: dados atualizados!' if decisao == 'aprovado' else 'Alteração recusada.'})

@app.route('/admin/embaixadores/<int:user_id>/card')
@admin_required
def admin_card_embaixador(user_id):
    return enviar_card(db.session.get(User, user_id) or abort(404), baixar=False)

@app.route('/admin/api/embaixadores/<int:user_id>/card', methods=['POST', 'DELETE'])
@admin_required
def admin_enviar_card(user_id):
    """Arte do card feita pelo time; o embaixador baixa pelo menu ("Baixar meu card")."""
    user = db.session.get(User, user_id)
    if user is None:
        return jsonify({'success': False, 'message': 'Embaixador não encontrado.'}), 404
    if request.headers.get('X-Requested-With') != 'fetch':  # outro site não manda este cabeçalho sem CORS
        return jsonify({'success': False, 'message': 'Envie pela ficha do embaixador.'}), 415
    antigo = user.card
    if request.method == 'DELETE':
        user.card = None
        db.session.commit()
        apagar_card(antigo)
        return jsonify({'success': True, 'message': 'Card removido.'})

    if (request.content_length or 0) > CARD_MAX_BYTES + 64 * 1024:
        return jsonify({'success': False, 'message': 'O card deve ter no máximo 15 MB.'}), 413
    arquivo = request.files.get('card')
    conteudo = arquivo.read(CARD_MAX_BYTES + 1) if arquivo else b''
    if not conteudo:
        return jsonify({'success': False, 'message': 'Escolha a imagem do card.'}), 400
    if len(conteudo) > CARD_MAX_BYTES:
        return jsonify({'success': False, 'message': 'O card deve ter no máximo 15 MB.'}), 413
    extensao = next((ext for assinatura, ext in FOTO_TIPOS if conteudo.startswith(assinatura)), None)
    if extensao is None:  # o tipo vem dos bytes, nunca do nome ou do Content-Type enviados
        return jsonify({'success': False, 'message': 'Envie o card em PNG ou JPG.'}), 400
    os.makedirs(CARDS_DIR, exist_ok=True)
    # Nome novo a cada envio: o navegador do embaixador nunca baixa a arte antiga do cache
    nome = f'card-{user.id}-{secrets.token_hex(4)}.{extensao}'
    with open(os.path.join(CARDS_DIR, nome), 'wb') as destino:
        destino.write(conteudo)
    user.card = nome
    db.session.commit()
    apagar_card(antigo)
    return jsonify({'success': True, 'message': 'Card enviado! O embaixador já pode baixar.'})

# ==================== CONFIGURAÇÕES (ADMIN) ====================

@app.route('/admin/configuracoes')
@admin_required
def admin_configuracoes():
    numero = configuracao('whatsapp_time')
    periodo = periodo_aberto()
    return render_template('admin/configuracoes.html', admin=get_current_admin(),
                           whatsapp=formatar_telefone(numero) if numero else '', meta=meta_vendas(),
                           regulamento=configuracao('regulamento') or '', regulamento_demo=TEXTO_DEMO,
                           periodo=periodo, contagem=contagem_recadastro(periodo) if periodo else None)

@app.route('/admin/api/configuracoes', methods=['PUT'])
@admin_required
def admin_salvar_configuracoes():
    if not request.is_json:
        return jsonify({'success': False, 'message': 'Envie pela tela de configurações.'}), 415
    enviados = request.get_json(silent=True) or {}
    if 'meta' in enviados:
        try:
            meta = round(float(enviados['meta']), 2)
        except (TypeError, ValueError):
            meta = 0
        if not 1 <= meta <= 1_000_000_000:  # também barra NaN e infinito
            return jsonify({'success': False, 'campo': 'meta', 'message': 'Informe uma meta maior que zero.'}), 400
        salvar_configuracao('meta_vendas', str(meta))
        db.session.commit()
        return jsonify({'success': True, 'message': 'Meta salva! Vale para todos os embaixadores.'})
    if 'regulamento' in enviados:  # cada cartão da tela salva só a sua chave
        texto = str(enviados.get('regulamento') or '').strip()
        if len(texto) > 20000:
            return jsonify({'success': False, 'campo': 'regulamento',
                            'message': 'Regulamento: use no máximo 20.000 caracteres.'}), 400
        salvar_configuracao('regulamento', texto)
        db.session.commit()
        return jsonify({'success': True, 'message': 'Regulamento salvo!' if texto
                        else 'Regulamento apagado: o app volta a mostrar o texto de demonstração.'})
    digitos = ''.join(filter(str.isdigit, str(enviados.get('whatsapp') or '')))
    if len(digitos) in (12, 13) and digitos.startswith('55'):  # colado com o código do país
        digitos = digitos[2:]
    if digitos and len(digitos) not in (10, 11):
        return jsonify({'success': False, 'campo': 'whatsapp',
                        'message': 'WhatsApp deve ter DDD e número (10 ou 11 dígitos).'}), 400
    salvar_configuracao('whatsapp_time', digitos)
    db.session.commit()
    return jsonify({'success': True, 'message': 'Configurações salvas!' if digitos
                    else 'WhatsApp removido: o link sai do menu dos embaixadores.'})

def salvar_configuracao(chave, valor):
    item = db.session.get(Configuracao, chave) or Configuracao(chave=chave)
    item.valor = valor or None
    db.session.add(item)

# ---- Recadastro (admin): período em Configurações, situação na lista e na ficha ----

def situacao_recadastro(user, periodo):
    """(situação, resposta) do embaixador no período: confirmou | desativou | sem_resposta | inativo."""
    resposta = resposta_no_periodo(user, periodo)
    if not user.ativo:
        return 'inativo' if resposta is None or resposta.resposta != 'desativar' else 'desativou', resposta
    if resposta is None:
        return 'sem_resposta', None
    return ('confirmou' if resposta.resposta == 'continuar' else 'desativou'), resposta

def contagem_recadastro(periodo):
    contagem = Counter(situacao_recadastro(u, periodo)[0] for u in User.query)
    return {'confirmou': contagem['confirmou'], 'desativou': contagem['desativou'] + contagem['inativo'],
            'sem_resposta': contagem['sem_resposta']}

def ler_periodo(enviados, parcial=False):
    """Nome e prazo do período. Retorna (dados, None) ou (None, (campo, mensagem))."""
    dados = {}
    if not parcial or 'nome' in enviados:
        nome = ' '.join(str(enviados.get('nome') or '').split())
        if not nome or len(nome) > 20:
            return None, ('nome', 'Dê um nome ao recadastro, como 2027.1 (até 20 caracteres).')
        dados['nome'] = nome
    if not parcial or 'fim' in enviados:
        try:
            fim = datetime.strptime(str(enviados.get('fim') or '').strip(), '%d/%m/%Y').date()
        except ValueError:
            return None, ('fim', 'Informe o prazo no formato dd/mm/aaaa.')
        if fim < hoje_brasil():
            return None, ('fim', 'O prazo não pode ser uma data que já passou.')
        dados['fim'] = fim
    return dados, None

@app.route('/admin/api/recadastro', methods=['POST'])
@admin_required
def admin_abrir_recadastro():
    if not request.is_json:
        return jsonify({'success': False, 'message': 'Envie pela tela de configurações.'}), 415
    if periodo_aberto():
        return jsonify({'success': False, 'message': 'Já existe um recadastro aberto. Encerre-o antes.'}), 409
    dados, erro = ler_periodo(request.get_json(silent=True) or {})
    if erro:
        return jsonify({'success': False, 'campo': erro[0], 'message': erro[1]}), 400
    db.session.add(PeriodoRecadastro(inicio=hoje_brasil(), **dados))
    db.session.commit()
    return jsonify({'success': True, 'message': f'Recadastro {dados["nome"]} aberto!'}), 201

@app.route('/admin/api/recadastro/<int:periodo_id>', methods=['PUT'])
@admin_required
def admin_editar_recadastro(periodo_id):
    if not request.is_json:
        return jsonify({'success': False, 'message': 'Envie pela tela de configurações.'}), 415
    periodo = db.session.get(PeriodoRecadastro, periodo_id)
    if periodo is None or not periodo.aberto:
        return jsonify({'success': False, 'message': 'Este recadastro não está aberto.'}), 404
    enviados = request.get_json(silent=True) or {}
    if enviados.get('encerrar') is True:
        # Prazo = ontem: sai do ar na hora (aberto exige fim >= hoje). Aberto e encerrado no mesmo dia
        # fica registrado como de ontem, para as datas não ficarem invertidas.
        periodo.fim = hoje_brasil() - timedelta(days=1)
        periodo.inicio = min(periodo.inicio, periodo.fim)
        db.session.commit()
        return jsonify({'success': True, 'message': f'Recadastro {periodo.nome} encerrado.'})
    dados, erro = ler_periodo(enviados, parcial=True)
    if erro:
        return jsonify({'success': False, 'campo': erro[0], 'message': erro[1]}), 400
    for campo, valor in dados.items():
        setattr(periodo, campo, valor)
    db.session.commit()
    return jsonify({'success': True, 'message': 'Recadastro atualizado!'})

@app.route('/admin/api/embaixadores/<int:user_id>/ativo', methods=['PUT'])
@admin_required
def admin_ativar_embaixador(user_id):
    if not request.is_json:
        return jsonify({'success': False, 'message': 'Envie pela ficha do embaixador.'}), 415
    user = db.session.get(User, user_id)
    if user is None:
        return jsonify({'success': False, 'message': 'Embaixador não encontrado.'}), 404
    ativo = (request.get_json(silent=True) or {}).get('ativo')
    if not isinstance(ativo, bool):
        return jsonify({'success': False, 'message': 'Informe ativo: true ou false.'}), 400
    user.ativo = ativo
    db.session.commit()
    return jsonify({'success': True, 'message': 'Embaixador reativado.' if ativo
                    else 'Embaixador inativado: sai do ranking e só vê o Recadastro.'})

@app.route('/admin/api/pedidos/<int:pedido_id>', methods=['DELETE'])
@admin_required
def admin_recusar_pedido(pedido_id):
    """Recusa = apaga o pedido e a foto: a pessoa pode se cadastrar de novo com o mesmo CPF."""
    pedido = db.session.get(Cadastro, pedido_id)
    if pedido is None or pedido.status != 'pendente':
        return jsonify({'success': False, 'message': 'Pedido não encontrado.'}), 404
    foto = pedido.foto
    db.session.delete(pedido)
    db.session.commit()
    apagar_foto(foto)
    return jsonify({'success': True, 'message': 'Pedido recusado e removido.'})

# ==================== CAMPANHAS (ADMIN) ====================

CAMPANHA_LIMITES = {'titulo': 80, 'resumo': 120, 'premio': 60, 'tarefa': 60, 'descricao': 5000}
CAMPANHA_ROTULOS = {'titulo': 'o título', 'resumo': 'o resumo', 'premio': 'o prêmio',
                    'tarefa': 'a tarefa', 'descricao': 'a descrição'}
CAMPANHA_REDES = ('instagram',)

def validar_campanha(data):
    """Devolve (campos, None) ou (None, mensagem de erro)."""
    if not isinstance(data, dict):
        return None, 'Dados não fornecidos!'
    campos = {}
    for chave, limite in CAMPANHA_LIMITES.items():
        valor = str(data.get(chave) or '').strip()
        if not valor:
            return None, f'Preencha {CAMPANHA_ROTULOS[chave]}.'
        if len(valor) > limite:
            return None, f'{CAMPANHA_ROTULOS[chave].split(" ", 1)[1].capitalize()}: no máximo {limite} caracteres.'
        campos[chave] = valor
    rede = str(data.get('rede') or '').strip().lower() or None
    if rede is not None and rede not in CAMPANHA_REDES:
        return None, 'Rede inválida.'
    campos['rede'] = rede
    for chave, rotulo in (('inicio', 'início'), ('fim', 'fim')):
        try:
            campos[chave] = date.fromisoformat(str(data.get(chave) or ''))
        except ValueError:
            return None, f'Informe a data de {rotulo}.'
    if campos['fim'] < campos['inicio']:
        return None, 'A data de fim deve ser igual ou posterior à de início.'
    try:
        campos['vagas'] = int(data.get('vagas'))
    except (TypeError, ValueError):
        campos['vagas'] = 0
    if not 1 <= campos['vagas'] <= 9999:
        return None, 'Informe as vagas: de 1 a 9999 embaixadores.'
    return campos, None

def serializar_campanha(c):
    contagem = Counter(i.status for i in c.inscricoes)
    return {'id': c.id, 'titulo': c.titulo, 'resumo': c.resumo, 'premio': c.premio, 'tarefa': c.tarefa,
            'rede': c.rede, 'descricao': c.descricao, 'inicio': c.inicio.isoformat(), 'fim': c.fim.isoformat(),
            'vagas': c.vagas, 'situacao': c.situacao, 'aprovados': contagem['aprovado'], 'pendentes': contagem['pendente'],
            'recusados': contagem['recusado']}

def serializar_inscricao(i):
    return {'id': i.id, 'user_id': i.user_id, 'nome': i.user.name, 'cpf': i.user.cpf, 'cupom': i.user.coupon,
            'foto': bool(i.user.foto),
            'status': i.status, 'created_at': i.created_at.isoformat() if i.created_at else None,
            'video': bool(i.video),
            'video_enviado_em': i.video_enviado_em.isoformat() if i.video_enviado_em else None}

def listar_campanhas():
    return [serializar_campanha(c) for c in Campanha.query.order_by(Campanha.inicio.desc(), Campanha.id.desc())]

@app.route('/admin/campanhas')
@admin_required
def admin_campanhas():
    embaixadores = [{'id': u.id, 'name': u.name, 'cpf': u.cpf} for u in User.query.order_by(User.name)]
    return render_template('admin/campanhas.html', admin=get_current_admin(),
                           campanhas=listar_campanhas(), embaixadores=embaixadores)

@app.route('/admin/api/campanhas')
@admin_required
def admin_api_campanhas():
    return jsonify(listar_campanhas())

@app.route('/admin/api/campanhas', methods=['POST'])
@admin_required
def admin_criar_campanha():
    campos, erro = validar_campanha(request.get_json(silent=True))
    if erro:
        return jsonify({'success': False, 'message': erro}), 400
    nova = Campanha(**campos)
    db.session.add(nova)
    db.session.commit()
    return jsonify({'success': True, 'message': 'Campanha criada!', 'campanha': serializar_campanha(nova)})

@app.route('/admin/api/campanhas/<int:campanha_id>', methods=['PUT'])
@admin_required
def admin_editar_campanha(campanha_id):
    campanha = db.get_or_404(Campanha, campanha_id)
    campos, erro = validar_campanha(request.get_json(silent=True))
    if erro:
        return jsonify({'success': False, 'message': erro}), 400
    if campos['vagas'] < campanha.participantes:
        return jsonify({'success': False, 'message': f'Já há {campanha.participantes} aprovados: as vagas '
                                                     'não podem ser menos que isso.'}), 400
    for chave, valor in campos.items():
        setattr(campanha, chave, valor)
    db.session.commit()
    return jsonify({'success': True, 'message': 'Campanha atualizada!', 'campanha': serializar_campanha(campanha)})

@app.route('/admin/api/campanhas/<int:campanha_id>', methods=['DELETE'])
@admin_required
def admin_excluir_campanha(campanha_id):
    campanha = db.get_or_404(Campanha, campanha_id)
    inscricoes = list(campanha.inscricoes)
    db.session.delete(campanha)  # leva junto as inscrições (cascade)
    db.session.commit()
    for inscricao in inscricoes:
        apagar_video(inscricao)
    return jsonify({'success': True, 'message': 'Campanha excluída!'})

@app.route('/admin/api/campanhas/<int:campanha_id>/inscricoes')
@admin_required
def admin_inscricoes(campanha_id):
    campanha = db.get_or_404(Campanha, campanha_id)
    ordem = {s: n for n, s in enumerate(INSCRICAO_STATUS)}  # pendentes primeiro: são as que pedem ação
    inscricoes = sorted(campanha.inscricoes, key=lambda i: (ordem.get(i.status, 9), i.user.name.lower()))
    return jsonify([serializar_inscricao(i) for i in inscricoes])

@app.route('/admin/api/campanhas/<int:campanha_id>/inscricoes', methods=['POST'])
@admin_required
def admin_adicionar_participante(campanha_id):
    """O admin coloca um embaixador direto na campanha, já aprovado."""
    campanha = db.get_or_404(Campanha, campanha_id)
    data = request.get_json(silent=True) or {}
    try:
        user = db.session.get(User, int(data.get('user_id')))
    except (TypeError, ValueError):
        user = None
    if user is None:
        return jsonify({'success': False, 'message': 'Escolha um embaixador.'}), 400
    inscricao = InscricaoCampanha.query.filter_by(user_id=user.id, campanha_id=campanha.id).first()
    if campanha.lotada and not (inscricao and inscricao.status == 'aprovado'):
        return jsonify({'success': False, 'message': CAMPANHA_LOTADA}), 409
    if inscricao is None:
        inscricao = InscricaoCampanha(user_id=user.id, campanha_id=campanha.id)
        db.session.add(inscricao)
    inscricao.status = 'aprovado'
    db.session.commit()
    return jsonify({'success': True, 'message': f'{user.name} está participando.',
                    'inscricao': serializar_inscricao(inscricao)})

@app.route('/admin/api/inscricoes/<int:inscricao_id>', methods=['PUT'])
@admin_required
def admin_decidir_inscricao(inscricao_id):
    inscricao = db.get_or_404(InscricaoCampanha, inscricao_id)
    status = (request.get_json(silent=True) or {}).get('status')
    if status not in INSCRICAO_STATUS:
        return jsonify({'success': False, 'message': 'Situação inválida.'}), 400
    if status == 'aprovado' and inscricao.status != 'aprovado' and inscricao.campanha.lotada:
        return jsonify({'success': False, 'message': CAMPANHA_LOTADA}), 409
    inscricao.status = status
    db.session.commit()
    mensagens = {'aprovado': 'Participação aprovada!', 'recusado': 'Participação recusada.',
                 'pendente': 'Inscrição voltou para análise.'}
    return jsonify({'success': True, 'message': mensagens[status], 'inscricao': serializar_inscricao(inscricao)})

@app.route('/admin/inscricoes/<int:inscricao_id>/video')
@admin_required
def admin_video_inscricao(inscricao_id):
    inscricao = db.get_or_404(InscricaoCampanha, inscricao_id)
    if not inscricao.video or not os.path.exists(os.path.join(VIDEOS_DIR, inscricao.video)):
        abort(404)
    nome = f"{secure_filename(inscricao.user.name) or 'embaixador'}-campanha-{inscricao.campanha_id}"
    resposta = send_from_directory(VIDEOS_DIR, inscricao.video, as_attachment=True,
                                   download_name=f'{nome}.{inscricao.video.rsplit(".", 1)[1]}')
    resposta.headers['Cache-Control'] = 'private, no-store'
    return resposta

def apagar_video(inscricao):
    apagar_arquivo(VIDEOS_DIR, inscricao.video)

@app.route('/admin/api/inscricoes/<int:inscricao_id>', methods=['DELETE'])
@admin_required
def admin_remover_inscricao(inscricao_id):
    inscricao = db.get_or_404(InscricaoCampanha, inscricao_id)
    db.session.delete(inscricao)
    db.session.commit()
    apagar_video(inscricao)
    return jsonify({'success': True, 'message': 'Embaixador removido da campanha.'})

# ==================== BUSCA DO ADMIN ====================

BUSCA_LIMITE = 6  # por grupo no painel de resultados; o resto fica no "Ver todos"

def normalizar_busca(texto):
    """Minúsculas e sem acento: "Clínico" casa com "clinico"."""
    return unicodedata.normalize('NFKD', texto or '').encode('ascii', 'ignore').decode().lower()

@app.route('/admin/api/busca')
@admin_required
def admin_busca():
    termo = normalizar_busca(request.args.get('q', '').strip())
    if len(termo) < 2:
        return jsonify({'embaixadores': [], 'total_embaixadores': 0, 'campanhas': [], 'total_campanhas': 0})
    digitos = re.sub(r'\D', '', termo)

    # shortcut: filtra em Python (acentos e CPF sem pontuação, igual em SQLite e PostgreSQL);
    # passar para o banco se houver milhares de embaixadores ou campanhas.
    def casa_embaixador(u):
        return (termo in normalizar_busca(f'{u.name} {u.cpf} {u.coupon}')
                or (len(digitos) >= 3 and digitos in re.sub(r'\D', '', u.cpf)))
    embaixadores = [u for u in User.query.order_by(User.name) if casa_embaixador(u)]
    campanhas = [c for c in Campanha.query.order_by(Campanha.inicio.desc(), Campanha.id.desc())
                 if termo in normalizar_busca(' '.join((c.titulo, c.resumo, c.premio, c.tarefa)))]

    return jsonify({
        'embaixadores': [{'id': u.id, 'name': u.name, 'cpf': u.cpf, 'coupon': u.coupon, 'foto': bool(u.foto)}
                         for u in embaixadores[:BUSCA_LIMITE]],
        'total_embaixadores': len(embaixadores),
        'campanhas': [{'id': c.id, 'titulo': c.titulo, 'resumo': c.resumo, 'situacao': c.situacao,
                       'inicio': c.inicio.isoformat(), 'fim': c.fim.isoformat()} for c in campanhas[:BUSCA_LIMITE]],
        'total_campanhas': len(campanhas),
    })

@app.route('/admin/logout')
def admin_logout():
    logout_admin_session()  # Remove apenas sessão do admin
    return redirect(url_for('admin_login'))

# ==================== INICIALIZAÇÃO ====================

def migrate_email_to_cpf():
    """
    Migra a coluna email para cpf na tabela user
    """
    import sqlite3
    from sqlalchemy import inspect
    
    db_path = os.path.join(database_dir, 'users.db')
    if not os.path.exists(db_path):
        return  # Banco não existe ainda, será criado com a estrutura correta
    
    try:
        # Verificar se a tabela user existe
        inspector = inspect(db.engine)
        if 'user' not in inspector.get_table_names():
            return  # Tabela não existe ainda
        
        columns = [col['name'] for col in inspector.get_columns('user')]
        
        # Se já tem cpf e não tem email, já está migrado
        if 'cpf' in columns and 'email' not in columns:
            return
        
        # Se não tem email e não tem cpf, não precisa migrar (tabela vazia ou já atualizada)
        if 'email' not in columns and 'cpf' not in columns:
            return
        
        # Conectar diretamente ao SQLite para fazer a migração
        conn = sqlite3.connect(db_path)
        cursor = conn.cursor()
        
        # Recriar a tabela sem a coluna email
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS user_new (
                id INTEGER PRIMARY KEY,
                name VARCHAR(100) NOT NULL,
                cpf VARCHAR(14) NOT NULL UNIQUE,
                password VARCHAR(200) NOT NULL,
                coupon VARCHAR(50) NOT NULL UNIQUE,
                total_sales FLOAT,
                total_lists INTEGER,
                goal FLOAT
            )
        ''')
        
        # Se já tem cpf na tabela antiga, copiar dados incluindo cpf
        if 'cpf' in columns:
            # Verificar se há CPFs válidos (não o padrão)
            cursor.execute("SELECT COUNT(*) FROM user WHERE cpf IS NOT NULL AND cpf != '000.000.000-00'")
            valid_cpf_count = cursor.fetchone()[0]
            
            if valid_cpf_count > 0:
                # Copiar apenas usuários com CPF válido
                cursor.execute('''
                    INSERT INTO user_new (id, name, cpf, password, coupon, total_sales, total_lists, goal)
                    SELECT id, name, cpf, password, coupon, total_sales, total_lists, goal
                    FROM user
                    WHERE cpf IS NOT NULL AND cpf != '000.000.000-00'
                ''')
            # Se não há CPFs válidos, tabela nova fica vazia (admin precisará recriar usuários)
        else:
            # Se não tem cpf na tabela antiga, não podemos migrar (não há como converter email para CPF)
            # A tabela nova ficará vazia e o admin precisará recriar os usuários com CPF
            print('Aviso: Usuários existentes serão removidos pois não há como converter email para CPF.')
            print('O administrador precisará recriar os usuários com CPF.')
        
        # Remover tabela antiga e renomear nova
        cursor.execute('DROP TABLE user')
        cursor.execute('ALTER TABLE user_new RENAME TO user')
        
        conn.commit()
        conn.close()
        print('Migração de email para cpf concluída com sucesso!')
        
    except Exception as e:
        import traceback
        print(f'Erro na migração: {str(e)}')
        print(traceback.format_exc())
        # Se der erro, deixa o db.create_all() criar a estrutura correta


def migrate_user_history_add_list_fields():
    """
    Garante que a tabela user_history possua as colunas list_name e list_value.
    Necessário porque elas foram adicionadas depois da criação inicial da tabela.
    """
    import sqlite3
    from sqlalchemy import inspect

    # Só faz sentido para SQLite local; em produção com DATABASE_URL (PostgreSQL),
    # db.create_all() já deve ter criado a estrutura correta
    if os.environ.get('DATABASE_URL'):
        return

    db_path = os.path.join(database_dir, 'users.db')
    if not os.path.exists(db_path):
        return

    try:
        inspector = inspect(db.engine)
        if 'user_history' not in inspector.get_table_names():
            return

        existing_columns = [col['name'] for col in inspector.get_columns('user_history')]

        conn = sqlite3.connect(db_path)
        cursor = conn.cursor()

        if 'list_name' not in existing_columns:
            cursor.execute("ALTER TABLE user_history ADD COLUMN list_name VARCHAR(150)")
        if 'list_value' not in existing_columns:
            cursor.execute("ALTER TABLE user_history ADD COLUMN list_value FLOAT")
        if 'invoice_number' not in existing_columns:
            cursor.execute("ALTER TABLE user_history ADD COLUMN invoice_number VARCHAR(100)")

        conn.commit()
        conn.close()
    except Exception as e:
        import traceback
        print(f'Erro na migração de user_history: {str(e)}')
        print(traceback.format_exc())

def migrate_user_add_foto():
    """Adiciona user.foto em bancos criados antes dela (create_all não altera tabela existente)."""
    from sqlalchemy import inspect, text
    if 'foto' not in [c['name'] for c in inspect(db.engine).get_columns('user')]:
        with db.engine.begin() as conexao:
            conexao.execute(text('ALTER TABLE "user" ADD COLUMN foto VARCHAR(100)'))

CAMPOS_CONTATO = ('email', 'telefone', 'endereco', 'numero', 'cep', 'bairro', 'nascimento', 'faculdade', 'instagram')

def migrate_user_add_contato():
    """Colunas de contato em user (bancos criados antes delas). Devolve True se acabou de criá-las."""
    from sqlalchemy import inspect, text
    colunas = {'email_contato': 'VARCHAR(120)', 'telefone': 'VARCHAR(20)', 'endereco': 'VARCHAR(200)',
               'cep': 'VARCHAR(9)', 'bairro': 'VARCHAR(100)', 'nascimento': 'DATE', 'faculdade': 'VARCHAR(150)',
               'instagram': 'VARCHAR(30)'}
    existentes = [c['name'] for c in inspect(db.engine).get_columns('user')]
    faltando = [nome for nome in colunas if nome not in existentes]
    with db.engine.begin() as conexao:
        for nome in faltando:
            conexao.execute(text(f'ALTER TABLE "user" ADD COLUMN {nome} {colunas[nome]}'))
    return bool(faltando)

def copiar_contato_do_pedido(user, pedido):
    for campo in CAMPOS_CONTATO:
        setattr(user, campo, getattr(pedido, campo))
    user.semestre_informado, user.semestre_em = pedido.semestre_informado, pedido.semestre_em

def preencher_contato_dos_pedidos():
    """Embaixadores liberados antes de o contato existir em user: copia do pedido aprovado (mesmo CPF)."""
    for pedido in Cadastro.query.filter_by(status='aprovado'):
        user = User.query.filter_by(cpf=pedido.cpf).first()
        if user and all(getattr(user, campo) is None for campo in CAMPOS_CONTATO):
            copiar_contato_do_pedido(user, pedido)
    db.session.commit()

def semear_campanhas_demo():
    hoje = hoje_brasil()
    for _ in range(3):  # sem id explícito: no PostgreSQL, id fixo não avança a sequência
        db.session.add(Campanha(**CAMPANHA_DEMO, inicio=hoje, fim=hoje + timedelta(days=60)))
    db.session.commit()

def migrate_add_semestre_numero():
    """Semestre da faculdade e número do endereço em user e cadastro (bancos criados antes deles)."""
    from sqlalchemy import inspect, text
    colunas = {'semestre_informado': 'INTEGER', 'semestre_em': 'DATE', 'numero': 'VARCHAR(10)'}
    for tabela in ('user', 'cadastro'):
        existentes = [c['name'] for c in inspect(db.engine).get_columns(tabela)]
        with db.engine.begin() as conexao:
            for nome in colunas.keys() - existentes:
                conexao.execute(text(f'ALTER TABLE "{tabela}" ADD COLUMN {nome} {colunas[nome]}'))

def migrate_campanha_add_vagas():
    from sqlalchemy import inspect, text
    if 'vagas' not in [c['name'] for c in inspect(db.engine).get_columns('campanha')]:
        with db.engine.begin() as conexao:
            conexao.execute(text('ALTER TABLE campanha ADD COLUMN vagas INTEGER'))

# Decisão do cliente: o que foi lançado antes de o histórico existir conta em 01/01/2026 (00h de Brasília)
SALDO_SEM_DATA = datetime(2026, 1, 1, 3, 0)

def lancar_saldo_sem_data():
    """Vendas e listas sem lançamento no histórico (bancos de antes dele) viram um lançamento de SALDO_SEM_DATA,
    para os períodos fecharem com o total. Roda a cada boot, mas depois do 1º a diferença é zero."""
    somas = {uid: (v or 0, l or 0) for uid, v, l in db.session.query(
        UserHistory.user_id, func.sum(UserHistory.delta_total_sales), func.sum(UserHistory.delta_total_lists))
        .group_by(UserHistory.user_id)}
    for user in User.query:
        vendas, listas = somas.get(user.id, (0, 0))
        falta_vendas, falta_listas = (user.total_sales or 0) - vendas, (user.total_lists or 0) - listas
        if abs(falta_vendas) >= 0.005 or falta_listas:
            db.session.add(UserHistory(user_id=user.id, delta_total_sales=round(falta_vendas, 2),
                                       delta_total_lists=falta_listas, delta_goal=0.0,
                                       list_name='Saldo anterior ao histórico', created_at=SALDO_SEM_DATA))
    db.session.commit()

def migrate_user_add_card():
    from sqlalchemy import inspect, text
    if 'card' not in [c['name'] for c in inspect(db.engine).get_columns('user')]:
        with db.engine.begin() as conexao:
            conexao.execute(text('ALTER TABLE "user" ADD COLUMN card VARCHAR(100)'))

def migrate_user_add_ativo():
    from sqlalchemy import inspect, text
    if 'ativo' not in [c['name'] for c in inspect(db.engine).get_columns('user')]:
        with db.engine.begin() as conexao:
            conexao.execute(text('ALTER TABLE "user" ADD COLUMN ativo BOOLEAN NOT NULL DEFAULT TRUE'))

def migrate_configuracao_valor_text():
    """configuracao.valor era VARCHAR(500); o regulamento é maior. O SQLite não impõe o tamanho, o PostgreSQL sim."""
    from sqlalchemy import text
    if db.engine.dialect.name == 'postgresql':
        with db.engine.begin() as conexao:
            conexao.execute(text('ALTER TABLE configuracao ALTER COLUMN valor TYPE TEXT'))

def migrate_inscricao_add_video():
    """Colunas do vídeo da campanha em bancos criados antes delas."""
    from sqlalchemy import inspect, text
    existentes = [c['name'] for c in inspect(db.engine).get_columns('inscricao_campanha')]
    with db.engine.begin() as conexao:
        if 'video' not in existentes:
            conexao.execute(text('ALTER TABLE inscricao_campanha ADD COLUMN video VARCHAR(100)'))
        if 'video_enviado_em' not in existentes:
            conexao.execute(text('ALTER TABLE inscricao_campanha ADD COLUMN video_enviado_em TIMESTAMP'))

def create_tables():
    with app.app_context():
        from sqlalchemy import inspect
        # Executar migração antes de criar tabelas
        migrate_email_to_cpf()
        campanha_nova = not inspect(db.engine).has_table('campanha')
        db.create_all()
        migrate_add_semestre_numero()  # antes de qualquer consulta do ORM em user/cadastro
        migrate_campanha_add_vagas()
        if campanha_nova:
            semear_campanhas_demo()
        migrate_user_add_foto()
        if migrate_user_add_contato():
            preencher_contato_dos_pedidos()
        migrate_user_add_card()
        migrate_user_add_ativo()
        migrate_configuracao_valor_text()
        migrate_inscricao_add_video()
        migrate_user_history_add_list_fields()
        lancar_saldo_sem_data()
        create_default_admin()

# Garante que as tabelas existam tanto em ambiente local (execução direta)
# quanto em produção (quando o app é importado por um servidor WSGI, como gunicorn)
create_tables()

if __name__ == '__main__':
    # Em produção, usar variável de ambiente PORT
    port = int(os.environ.get('PORT', 5000))
    debug = os.environ.get('FLASK_ENV') == 'development'
    app.run(debug=debug, host='0.0.0.0', port=port)
