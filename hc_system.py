import os
import oracledb
import json
import requests
from flask import Flask, render_template, request, redirect, url_for, session, flash


# Configuração do Flask
app = Flask(__name__)
app.secret_key = 'shaolinmatadordeporco '


DB_USER = "rm563620"
DB_PASS = "200207"
DB_HOST = "oracle.fiap.com.br"
DB_PORT = "1521"
DB_SERVICE = "orcl"

def get_db_connection():
    """Cria e retorna uma conexão com o banco de dados Oracle (Padrão FIAP)."""
    try:
        conn = oracledb.connect(
            user=DB_USER,
            password=DB_PASS,
            host=DB_HOST,
            port=DB_PORT,
            service_name=DB_SERVICE
        )
        return conn
    except oracledb.DatabaseError as e:
        print(f"ERRO: Falha ao conectar ao banco de dados Oracle. Detalhes: {e}")
        flash('Erro de conexão com o Banco de Dados. Tente novamente mais tarde.', 'error')
        return None

# ==============================================================================
# Funções de Validação (Adaptadas)
# ==============================================================================
def eh_numerico(texto):
    """Verifica se uma string contém apenas dígitos."""
    return texto.isdigit()

def validar_data_manual(data_str):
    """Valida data (dd/mm/aaaa) e ano (>= 2025) sem usar datetime."""
    if len(data_str) != 10 or data_str[2] != '/' or data_str[5] != '/':
        return False
    try:
        partes = data_str.split('/')
        dia = int(partes[0])
        mes = int(partes[1])
        ano = int(partes[2])
        if not (1 <= dia <= 31 and 1 <= mes <= 12 and ano >= 2025):
             return False
        if mes in [4, 6, 9, 11] and dia > 30:
            return False
        if mes == 2 and dia > 29: # Simplificado
            return False
        return True
    except (ValueError, IndexError):
        return False

def validar_hora_manual(hora_str):
    """Valida hora (hh:mm) sem usar datetime."""
    if len(hora_str) != 5 or hora_str[2] != ':':
        return False
    try:
        partes = hora_str.split(':')
        h = int(partes[0])
        m = int(partes[1])
        if not (0 <= h <= 23 and 0 <= m <= 59):
            return False
        return True
    except (ValueError, IndexError):
        return False

# ==============================================================================
# Rotas FLASK
# ==============================================================================

# Rota Inicial / Login / Cadastro
@app.route('/', methods=['GET', 'POST'])
def index():
    if 'cpf_usuario' in session:
        return redirect(url_for('dashboard'))

    if request.method == 'POST':
        form_type = request.form.get('form_type')

        if form_type == 'login':
            return handle_login()
        elif form_type == 'register':
            return handle_register()
        
    return render_template('index.html', page_title="HealthSync | Login & Cadastro")

# Função Auxiliar: Login
def handle_login():
    cpf = request.form.get('cpf_login')
    senha = request.form.get('senha_login')
    conn = get_db_connection()
    if not conn: return redirect(url_for('index'))

    try:
        with conn.cursor() as cursor:
            query = "SELECT nome FROM TB_USUARIO WHERE cpf = :1 AND senha = :2"
            cursor.execute(query, [cpf, senha])
            resultado = cursor.fetchone()
            if resultado:
                session['cpf_usuario'] = cpf
                session['nome_usuario'] = resultado[0]
                flash(f'Bem-vindo(a), {resultado[0].split()[0]}!', 'success')
                return redirect(url_for('dashboard'))
            else:
                flash('CPF ou senha incorretos.', 'error')
    except oracledb.DatabaseError as e:
        flash(f'Erro no login: {e}', 'error')
    finally:
        if conn: conn.close()
    return redirect(url_for('index'))

# Função Auxiliar: Cadastro
def handle_register():
    nome = request.form.get('nome_cadastro').strip()
    cpf = request.form.get('cpf_cadastro')
    senha = request.form.get('senha_cadastro')

    # Validações
    if not (len(nome) > 1 and ' ' in nome):
        flash("Por favor, digite seu nome completo.", 'error')
    elif not (len(cpf) == 11 and eh_numerico(cpf)):
        flash("CPF inválido. Digite 11 números.", 'error')
    elif not (len(senha) >= 4):
        flash("A senha deve ter no mínimo 4 caracteres.", 'error')
    else:
        conn = get_db_connection()
        if not conn: return redirect(url_for('index'))
        try:
            with conn.cursor() as cursor:
                query = "INSERT INTO TB_USUARIO (cpf, nome, senha) VALUES (:1, :2, :3)"
                cursor.execute(query, [cpf, nome, senha])
                conn.commit()
                flash("Cadastro realizado com sucesso! Faça login.", 'success')
        except oracledb.IntegrityError:
            flash(f"O CPF {cpf} já está cadastrado.", 'error')
        except oracledb.DatabaseError as e:
            flash(f"Erro ao cadastrar: {e}", 'error')
        finally:
            if conn: conn.close()
    return redirect(url_for('index'))

# Rota do Dashboard (Menu de Consultas)
@app.route('/dashboard')
def dashboard():
    if 'cpf_usuario' not in session:
        flash('Faça login para acessar o painel.', 'warning')
        return redirect(url_for('index'))

    nome = session.get('nome_usuario', 'Usuário')
    primeiro_nome = nome.split()[0]
    
    # Busca todas as consultas para exibição imediata no dashboard
    consultas = listar_consultas_db(session['cpf_usuario'])

    return render_template('dashboard.html', 
                           page_title="HealthSync | Dashboard",
                           primeiro_nome=primeiro_nome,
                           cpf_usuario=session['cpf_usuario'],
                           consultas=consultas)

# Rota Agendar Consulta (Create)
@app.route('/agendar', methods=['POST'])
def agendar_consulta():
    if 'cpf_usuario' not in session: return redirect(url_for('index'))

    data_input = request.form.get('data_consulta')
    hora_input = request.form.get('hora_consulta')
    cpf_usuario = session['cpf_usuario']

    # Validações
    if not validar_data_manual(data_input):
        flash("ERRO: Data inválida. Use dd/mm/aaaa e ano >= 2025.", 'error')
        return redirect(url_for('dashboard'))
    if not validar_hora_manual(hora_input):
        flash("ERRO: Hora inválida. Use hh:mm (00:00 - 23:59).", 'error')
        return redirect(url_for('dashboard'))

    conn = get_db_connection()
    if not conn: return redirect(url_for('dashboard'))

    try:
        with conn.cursor() as cursor:
            query = """
            INSERT INTO TB_CONSULTA (cpf_usuario, data_consulta, hora_consulta) 
            VALUES (:1, TO_DATE(:2, 'DD/MM/YYYY'), :3)
            """
            cursor.execute(query, [cpf_usuario, data_input, hora_input])
            conn.commit()
            flash("Consulta agendada com sucesso!", 'success')
    except oracledb.DatabaseError as e:
        flash(f'ERRO ao agendar consulta: {e}', 'error')
    finally:
        if conn: conn.close()
        
    return redirect(url_for('dashboard'))

# Função auxiliar para buscar consultas (usada no dashboard e exportar)
def listar_consultas_db(cpf_usuario):
    conn = get_db_connection()
    if not conn: return []
    consultas = []
    try:
        with conn.cursor() as cursor:
            query = """
            SELECT id_consulta, TO_CHAR(data_consulta, 'DD/MM/YYYY'), hora_consulta 
            FROM TB_CONSULTA 
            WHERE cpf_usuario = :1
            ORDER BY data_consulta, hora_consulta
            """
            cursor.execute(query, [cpf_usuario])
            for row in cursor.fetchall():
                consultas.append({"id_db": row[0], "data": row[1], "hora": row[2]})
    except oracledb.DatabaseError as e:
        print(f"ERRO ao listar consultas: {e}")
        flash('Erro ao carregar suas consultas.', 'error')
    finally:
        if conn: conn.close()
    return consultas

# Rota Reagendar Consulta (Update)
@app.route('/reagendar/<int:id_consulta_db>', methods=['POST'])
def reagendar_consulta(id_consulta_db):
    if 'cpf_usuario' not in session: return redirect(url_for('index'))

    nova_data = request.form.get('nova_data')
    nova_hora = request.form.get('nova_hora')

    if not validar_data_manual(nova_data):
        flash("ERRO: Nova data inválida. Use dd/mm/aaaa e ano >= 2025.", 'error')
        return redirect(url_for('dashboard'))
    if not validar_hora_manual(nova_hora):
        flash("ERRO: Nova hora inválida. Use hh:mm (00:00 - 23:59).", 'error')
        return redirect(url_for('dashboard'))
    
    conn = get_db_connection()
    if not conn: return redirect(url_for('dashboard'))
    
    try:
        with conn.cursor() as cursor:
            query = """
            UPDATE TB_CONSULTA 
            SET data_consulta = TO_DATE(:1, 'DD/MM/YYYY'), hora_consulta = :2
            WHERE id_consulta = :3 AND cpf_usuario = :4
            """
            cursor.execute(query, [nova_data, nova_hora, id_consulta_db, session['cpf_usuario']])
            conn.commit()
            if cursor.rowcount > 0:
                flash("Consulta reagendada com sucesso!", 'success')
            else:
                flash("ERRO: Consulta não encontrada ou você não tem permissão.", 'error')
    except oracledb.DatabaseError as e:
        flash(f'ERRO ao reagendar consulta: {e}', 'error')
    finally:
        if conn: conn.close()
        
    return redirect(url_for('dashboard'))

# Rota Cancelar Consulta (Delete)
@app.route('/cancelar/<int:id_consulta_db>', methods=['POST'])
def cancelar_consulta(id_consulta_db):
    if 'cpf_usuario' not in session: return redirect(url_for('index'))

    conn = get_db_connection()
    if not conn: return redirect(url_for('dashboard'))

    try:
        with conn.cursor() as cursor:
            query = "DELETE FROM TB_CONSULTA WHERE id_consulta = :1 AND cpf_usuario = :2"
            cursor.execute(query, [id_consulta_db, session['cpf_usuario']])
            conn.commit()
            if cursor.rowcount > 0:
                flash("Consulta cancelada com sucesso!", 'success')
            else:
                flash("ERRO: Consulta não encontrada ou você não tem permissão.", 'error')
    except oracledb.DatabaseError as e:
        flash(f'ERRO ao cancelar consulta: {e}', 'error')
    finally:
        if conn: conn.close()

    return redirect(url_for('dashboard'))

# Rota Exportar para JSON
@app.route('/exportar-json', methods=['POST'])
def exportar_consultas_json():
    if 'cpf_usuario' not in session: return redirect(url_for('index'))
    
    consultas_data = listar_consultas_db(session['cpf_usuario'])
    if not consultas_data:
        flash("Nenhuma consulta para exportar.", 'warning')
        return redirect(url_for('dashboard'))
    
    # Cria o conteúdo JSON
    json_content = json.dumps(consultas_data, indent=4, ensure_ascii=False)
    
    # Adaptação para Flask: Retorna o JSON como um arquivo para download
    from flask import make_response
    response = make_response(json_content)
    file_name = f"consultas_{session['cpf_usuario']}.json"
    response.headers["Content-Disposition"] = f"attachment; filename={file_name}"
    response.headers["Content-Type"] = "application/json"
    
    flash(f'Consultas exportadas para o arquivo {file_name}!', 'success')
    return response

# Rota Consultar Feriados (API Externa)
@app.route('/feriados', methods=['GET', 'POST'])
def consultar_feriados_api():
    if 'cpf_usuario' not in session: return redirect(url_for('index'))
    
    feriados = []
    ano = None
    
    if request.method == 'POST':
        ano = request.form.get('ano_feriado')
        if not (len(ano) == 4 and eh_numerico(ano)):
            flash("ERRO: Digite um ano válido com 4 dígitos.", 'error')
            return render_template('feriados.html', page_title="HealthSync | Feriados")

        url_api = f"https://brasilapi.com.br/api/feriados/v1/{ano}"
        
        try:
            response = requests.get(url_api, timeout=10)
            if response.status_code == 200:
                feriados_raw = response.json()
                for feriado in feriados_raw:
                    try:
                        partes_data_api = feriado['date'].split('-')
                        data_formatada = f"{partes_data_api[2]}/{partes_data_api[1]}/{partes_data_api[0]}"
                        feriados.append({'data': data_formatada, 'nome': feriado['name']})
                    except (IndexError, TypeError, AttributeError):
                         continue # Ignora feriados mal formatados
                if not feriados:
                    flash(f"Nenhum feriado encontrado para {ano}.", 'warning')
            elif response.status_code == 404:
                flash(f"Não foram encontrados dados de feriados para o ano {ano}.", 'warning')
            else:
                flash(f"A API retornou um status inesperado: {response.status_code}", 'error')
        except requests.RequestException as e:
            flash(f"ERRO: Falha ao consultar a API de feriados. Detalhes: {e}", 'error')
        except json.JSONDecodeError:
            flash("ERRO: Falha ao processar a resposta da API (JSON inválido).", 'error')

    return render_template('feriados.html', 
                           page_title="HealthSync | Feriados",
                           feriados=feriados,
                           ano_consultado=ano)


# Rota de Logout
@app.route('/logout')
def logout():
    session.pop('cpf_usuario', None)
    session.pop('nome_usuario', None)
    flash('Logout realizado com sucesso.', 'info')
    return redirect(url_for('index'))

# Inicialização do App
if __name__ == '__main__':
    # Você pode mudar a porta se necessário
    app.run(debug=True, port=5000)