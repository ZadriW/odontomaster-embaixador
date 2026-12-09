from flask import Flask, render_template, request, redirect, url_for, flash, jsonify, session, send_from_directory, abort
from flask_sqlalchemy import SQLAlchemy
from werkzeug.security import generate_password_hash, check_password_hash
from functools import wraps
import os
from datetime import datetime, timedelta, timezone
from sqlalchemy import func
from sqlalchemy.exc import OperationalError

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

app.config['SECRET_KEY'] = os.environ.get('SECRET_KEY', 'odonto-master-secret-key-2025-dev-change-in-production')
app.config['SESSION_TYPE'] = 'filesystem'
app.config['PERMANENT_SESSION_LIFETIME'] = 3600  # 1 hora

# Rota para servir imagens da pasta images/
@app.route('/images/<path:filename>')
def images(filename):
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
class User(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(100), nullable=False)
    cpf = db.Column(db.String(14), unique=True, nullable=False)  # CPF com formatação (000.000.000-00)
    password = db.Column(db.String(200), nullable=False)
    coupon = db.Column(db.String(50), unique=True, nullable=False)
    total_sales = db.Column(db.Float, default=0.0)
    total_lists = db.Column(db.Integer, default=0)
    goal = db.Column(db.Float, default=50000.0)
    
    def to_dict(self):
        return {
            'id': self.id,
            'name': self.name,
            'cpf': self.cpf,
            'coupon': self.coupon,
            'totalSales': self.total_sales,
            'totalLists': self.total_lists,
            'goal': self.goal
        }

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


def get_sales_last_semester_by_user():
    """Soma as vendas (deltas) de cada embaixador nos últimos 6 meses."""
    cutoff = datetime.now() - timedelta(days=SEMESTER_DAYS)
    return get_sales_by_user_in_period(start_dt=cutoff)


def serialize_admin_user(user, semester_sales=0.0):
    return {
        'id': user.id,
        'name': user.name,
        'cpf': user.cpf,
        'coupon': user.coupon,
        'total_sales': user.total_sales,
        'total_lists': user.total_lists,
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
        return f(*args, **kwargs)
    return decorated_function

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
    clean_name = ''.join(name.upper().split())[:8]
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
    return redirect(url_for('login'))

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
        # Buscar os 3 usuários com maior total_sales, ordenados por total_sales descendente
        top_users = User.query.order_by(User.total_sales.desc()).limit(3).all()
        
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

# shortcut: textos e campanhas fixos de demonstração; trocar por tabelas editáveis no admin
# quando a Odonto Master definir o recadastro e as campanhas.
TEXTO_DEMO = ('Texto de demonstração. O conteúdo oficial será enviado pela Odonto Master. '
              'Aqui entram as regras de participação, os critérios de pontuação, os prazos do semestre, '
              'como as vendas com o seu cupom são contabilizadas e como os prêmios são entregues '
              'aos embaixadores que atingirem a meta.')
CAMPANHAS_DEMO = [
    {'id': i, 'titulo': 'Campanha daily', 'resumo': 'Grave sua rotina na faculdade', 'premio': 'Kit Clínico',
     'participantes': 5, 'prazo': '20/10', 'tarefa': '1 Reels em colab', 'descricao': TEXTO_DEMO}
    for i in (1, 2, 3)
]

@app.route('/acesso')
def acesso():
    return render_template('acesso.html')

@app.route('/recadastro')
@user_required
def recadastro():
    return render_template('recadastro.html', user=get_current_user(), regulamento=TEXTO_DEMO)

@app.route('/campanhas')
@user_required
def campanhas():
    return render_template('campanhas.html', campanhas=CAMPANHAS_DEMO)

@app.route('/campanhas/<int:campanha_id>')
@user_required
def campanha(campanha_id):
    escolhida = next((c for c in CAMPANHAS_DEMO if c['id'] == campanha_id), None)
    if escolhida is None:
        abort(404)
    return render_template('campanha.html', campanha=escolhida)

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
    for user in users:
        user.sales_last_semester = sales_map.get(user.id, 0.0)
    total_users = len(users)
    total_sales = sum(u.total_sales for u in users)
    total_lists = sum(u.total_lists for u in users)
    
    stats = {
        'total_users': total_users,
        'total_sales': total_sales,
        'total_lists': total_lists
    }
    
    return render_template('admin/dashboard.html', admin=admin, users=users, stats=stats)

@app.route('/admin/api/users')
@admin_required
def admin_get_users():
    users = User.query.order_by(User.id.desc()).all()
    sales_map = get_sales_last_semester_by_user()
    return jsonify([
        serialize_admin_user(u, sales_map.get(u.id, 0.0))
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
    
    try:
        hashed_password = generate_password_hash(password)
        coupon = generate_coupon(name)
        
        new_user = User(
            name=name,
            cpf=cpf_formatted,
            password=hashed_password,
            coupon=coupon,
            total_sales=0.0,
            total_lists=0,
            goal=50000.0
        )
        
        db.session.add(new_user)
        db.session.commit()
        
        return jsonify({
            'success': True,
            'message': 'Usuário cadastrado com sucesso!',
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
        'cpf': user.cpf,
        'coupon': user.coupon,
        'total_sales': user.total_sales,
        'total_lists': user.total_lists,
        'goal': user.goal
    })

@app.route('/admin/api/user/<int:user_id>', methods=['PUT'])
@admin_required
def admin_update_user(user_id):
    user = User.query.get_or_404(user_id)
    data = request.get_json()
    
    try:
        # Guardar valores anteriores para cálculo de histórico
        old_total_sales = float(user.total_sales or 0.0)
        old_total_lists = int(user.total_lists or 0)
        old_goal = float(user.goal or 0.0)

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
        
        # Atualizar valores numéricos se fornecidos
        if 'total_sales' in data:
            user.total_sales = float(data['total_sales'])
        if 'total_lists' in data:
            user.total_lists = int(data['total_lists'])
        if 'goal' in data:
            user.goal = float(data['goal'])

        # Calcular deltas apenas para campos efetivamente alterados
        new_total_sales = float(user.total_sales or 0.0)
        new_total_lists = int(user.total_lists or 0)
        new_goal = float(user.goal or 0.0)

        delta_sales = 0.0
        delta_lists = 0
        delta_goal = 0.0

        if 'total_sales' in data and new_total_sales != old_total_sales:
            delta_sales = new_total_sales - old_total_sales
        if 'total_lists' in data and new_total_lists != old_total_lists:
            delta_lists = new_total_lists - old_total_lists
        if 'goal' in data and new_goal != old_goal:
            delta_goal = new_goal - old_goal

        # Se houve alguma alteração relevante, registrar histórico
        if any([delta_sales != 0.0, delta_lists != 0, delta_goal != 0.0]):
            admin = get_current_admin()
            history_entry = UserHistory(
                user_id=user.id,
                admin_id=admin.id if admin else None,
                delta_total_sales=delta_sales,
                delta_total_lists=delta_lists,
                delta_goal=delta_goal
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
                'total_sales': user.total_sales,
                'total_lists': user.total_lists,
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
                'total_sales': user.total_sales,
                'total_lists': user.total_lists,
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
        db.session.delete(user)
        db.session.commit()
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

def create_tables():
    with app.app_context():
        # Executar migração antes de criar tabelas
        migrate_email_to_cpf()
        db.create_all()
        migrate_user_history_add_list_fields()
        create_default_admin()

# Garante que as tabelas existam tanto em ambiente local (execução direta)
# quanto em produção (quando o app é importado por um servidor WSGI, como gunicorn)
create_tables()

if __name__ == '__main__':
    # Em produção, usar variável de ambiente PORT
    port = int(os.environ.get('PORT', 5000))
    debug = os.environ.get('FLASK_ENV') == 'development'
    app.run(debug=debug, host='0.0.0.0', port=port)
