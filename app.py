import sqlite3
import re
from datetime import datetime
from flask import Flask, render_template, request, jsonify

app = Flask(__name__)
DB_NAME = "estacionamento.db"

def get_db():
    conn = sqlite3.connect(DB_NAME)
    conn.row_factory = sqlite3.Row
    return conn

def init_db():
    conn = get_db()
    cursor = conn.cursor()

    cursor.execute('''
        CREATE TABLE IF NOT EXISTS clientes (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            nome TEXT NOT NULL,
            cpf TEXT UNIQUE NOT NULL,
            telefone TEXT NOT NULL,
            plano TEXT NOT NULL DEFAULT 'Avulso'
        )
    ''')

    cursor.execute('''
        CREATE TABLE IF NOT EXISTS veiculos (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            placa TEXT UNIQUE NOT NULL,
            marca_modelo TEXT NOT NULL,
            cor TEXT NOT NULL,
            tipo TEXT NOT NULL,
            tamanho TEXT NOT NULL,
            ano INTEGER NOT NULL,
            cliente_id INTEGER NOT NULL,
            FOREIGN KEY (cliente_id) REFERENCES clientes(id)
        )
    ''')

    cursor.execute('''
        CREATE TABLE IF NOT EXISTS vagas (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            codigo TEXT UNIQUE NOT NULL,
            categoria TEXT NOT NULL,
            ocupada INTEGER DEFAULT 0
        )
    ''')

    cursor.execute('''
        CREATE TABLE IF NOT EXISTS precos (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            modalidade TEXT UNIQUE NOT NULL,
            valor REAL NOT NULL
        )
    ''')

    cursor.execute('''
        CREATE TABLE IF NOT EXISTS movimentacoes (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            placa TEXT NOT NULL,
            vaga_codigo TEXT NOT NULL,
            entrada TEXT NOT NULL,
            saida TEXT,
            modalidade TEXT NOT NULL,
            valor_pago REAL DEFAULT 0.0,
            status TEXT DEFAULT 'ATIVO'
        )
    ''')

    cursor.execute("SELECT COUNT(*) FROM precos")
    if cursor.fetchone()[0] == 0:
        precos_iniciais = [
            ('Hora', 12.00),
            ('Diaria', 55.00),
            ('Mensal', 350.00),
            ('Anual', 3600.00)
        ]
        cursor.executemany("INSERT INTO precos (modalidade, valor) VALUES (?, ?)", precos_iniciais)

    cursor.execute("SELECT COUNT(*) FROM vagas")
    if cursor.fetchone()[0] == 0:
        vagas_iniciais = []
        for i in range(1, 11):
            vagas_iniciais.append((f"N-{i:02d}", "Normal"))
        for i in range(1, 5):
            vagas_iniciais.append((f"P-{i:02d}", "Preferencial"))
        for i in range(1, 5):
            vagas_iniciais.append((f"M-{i:02d}", "Moto"))
        for i in range(1, 3):
            vagas_iniciais.append((f"G-{i:02d}", "Grande"))
        cursor.executemany("INSERT INTO vagas (codigo, categoria) VALUES (?, ?)", vagas_iniciais)

    conn.commit()
    conn.close()

# --- FUNÇÕES DE VALIDAÇÃO ---
def validar_placa(placa):
    padrao = r'^[A-Z]{3}[0-9][A-Z0-9][0-9]{2}$'
    return bool(re.match(padrao, placa.upper().replace("-", "").strip()))

def validar_cpf(cpf):
    cpf_limpo = re.sub(r'\D', '', cpf)
    if len(cpf_limpo) != 11 or cpf_limpo == cpf_limpo[0] * 11:
        return False
    for i in range(9, 11):
        soma = sum(int(cpf_limpo[num]) * ((i + 1) - num) for num in range(0, i))
        digito = ((soma * 10) % 11) % 10
        if digito != int(cpf_limpo[i]):
            return False
    return True

def validar_telefone(tel):
    tel_limpo = re.sub(r'\D', '', tel)
    return 10 <= len(tel_limpo) <= 11

# --- ROTAS ---
@app.route('/')
def index():
    return render_template('index.html')

@app.route('/api/dados', methods=['GET'])
def carregar_dados():
    conn = get_db()
    vagas = [dict(row) for row in conn.execute("SELECT * FROM vagas").fetchall()]
    precos = [dict(row) for row in conn.execute("SELECT * FROM precos").fetchall()]
    
    # Consulta unificada de Veículos + Clientes
    cadastros = [dict(row) for row in conn.execute('''
        SELECT v.id as veiculo_id, v.placa, v.marca_modelo, v.cor, v.tipo, v.tamanho, v.ano,
               c.id as cliente_id, c.nome, c.cpf, c.telefone, c.plano
        FROM veiculos v
        INNER JOIN clientes c ON v.cliente_id = c.id
        ORDER BY v.id DESC
    ''').fetchall()]
    
    movs = [dict(row) for row in conn.execute("SELECT * FROM movimentacoes ORDER BY id DESC").fetchall()]
    conn.close()
    return jsonify({
        "vagas": vagas,
        "precos": precos,
        "cadastros": cadastros,
        "movimentacoes": movs
    })

@app.route('/api/cadastro-completo', methods=['POST'])
def cadastrar_cliente_e_veiculo():
    data = request.json
    
    # Dados do Cliente
    nome = data.get('nome', '').strip()
    cpf = data.get('cpf', '').strip()
    telefone = data.get('telefone', '').strip()
    plano = data.get('plano', 'Avulso')

    # Dados do Veículo
    placa = data.get('placa', '').upper().replace("-", "").strip()
    marca_modelo = data.get('marca_modelo', '').strip()
    cor = data.get('cor', '').strip()
    tipo = data.get('tipo', '')
    tamanho = data.get('tamanho', '')
    ano = data.get('ano', 0)

    # 1. Validações do Cliente
    if len(nome) < 3 or any(char.isdigit() for char in nome):
        return jsonify({"erro": "Nome inválido. Deve ter ao menos 3 letras e nenhum número."}), 400
    if not validar_cpf(cpf):
        return jsonify({"erro": "CPF inválido. Verifique os dígitos."}), 400
    if not validar_telefone(telefone):
        return jsonify({"erro": "Telefone inválido. Informe DDD + 8 ou 9 dígitos."}), 400
    if plano not in ['Avulso', 'Mensal', 'Anual']:
        return jsonify({"erro": "Plano selecionado é inválido."}), 400

    # 2. Validações do Veículo
    ano_atual = datetime.now().year
    if not validar_placa(placa):
        return jsonify({"erro": "Placa inválida! Use o formato ABC1234 ou ABC1D23."}), 400
    if len(marca_modelo) < 2:
        return jsonify({"erro": "Informe a Marca/Modelo corretamente."}), 400
    if len(cor) < 3 or any(char.isdigit() for char in cor):
        return jsonify({"erro": "Cor inválida. Use apenas letras."}), 400
    if tipo not in ['Carro', 'Moto', 'Utilitário', 'Caminhonete']:
        return jsonify({"erro": "Tipo de veículo inválido."}), 400
    if tamanho not in ['Pequeno', 'Médio', 'Grande']:
        return jsonify({"erro": "Tamanho de veículo inválido."}), 400
    try:
        ano = int(ano)
        if ano < 1920 or ano > ano_atual + 1:
            return jsonify({"erro": f"Ano inválido. Deve estar entre 1920 e {ano_atual + 1}."}), 400
    except ValueError:
        return jsonify({"erro": "O ano deve ser um número inteiro."}), 400

    cpf_limpo = re.sub(r'\D', '', cpf)
    conn = get_db()
    try:
        # Verifica se a placa já existe antes de criar/atualizar cliente
        placa_existente = conn.execute("SELECT id FROM veiculos WHERE placa = ?", (placa,)).fetchone()
        if placa_existente:
            return jsonify({"erro": "Esta placa já está cadastrada no sistema."}), 400

        # Verifica se o cliente já existe pelo CPF para vincular outro carro a ele, ou cria um novo
        cliente_existente = conn.execute("SELECT id FROM clientes WHERE cpf = ?", (cpf_limpo,)).fetchone()
        
        if cliente_existente:
            cliente_id = cliente_existente['id']
            conn.execute("UPDATE clientes SET nome = ?, telefone = ?, plano = ? WHERE id = ?",
                         (nome, telefone, plano, cliente_id))
            msg = "Novo veículo vinculado ao cliente já cadastrado!"
        else:
            cursor = conn.execute("INSERT INTO clientes (nome, cpf, telefone, plano) VALUES (?, ?, ?, ?)",
                                  (nome, cpf_limpo, telefone, plano))
            cliente_id = cursor.lastrowid
            msg = "Cliente e veículo cadastrados com sucesso!"

        conn.execute('''
            INSERT INTO veiculos (placa, marca_modelo, cor, tipo, tamanho, ano, cliente_id)
            VALUES (?, ?, ?, ?, ?, ?, ?)
        ''', (placa, marca_modelo, cor, tipo, tamanho, ano, cliente_id))
        
        conn.commit()
        return jsonify({"mensagem": msg})
    except Exception as e:
        conn.rollback()
        return jsonify({"erro": "Erro ao salvar cadastro no banco de dados."}), 500
    finally:
        conn.close()

@app.route('/api/precos', methods=['PUT'])
def atualizar_precos():
    data = request.json
    modalidade = data.get('modalidade')
    try:
        valor = float(data.get('valor', -1))
        if valor <= 0:
            return jsonify({"erro": "O valor deve ser maior que zero."}), 400
    except ValueError:
        return jsonify({"erro": "Valor numérico inválido."}), 400

    conn = get_db()
    conn.execute("UPDATE precos SET valor = ? WHERE modalidade = ?", (valor, modalidade))
    conn.commit()
    conn.close()
    return jsonify({"mensagem": f"Preço de {modalidade} atualizado!"})

@app.route('/api/entrada', methods=['POST'])
def registrar_entrada():
    data = request.json
    placa = data.get('placa', '').upper().replace("-", "").strip()
    vaga_codigo = data.get('vaga_codigo', '').strip()
    modalidade = data.get('modalidade', 'Hora')

    if not validar_placa(placa):
        return jsonify({"erro": "Placa inválida para entrada."}), 400

    conn = get_db()
    ativo = conn.execute("SELECT * FROM movimentacoes WHERE placa = ? AND status = 'ATIVO'", (placa,)).fetchone()
    if ativo:
        conn.close()
        return jsonify({"erro": f"Veículo {placa} já se encontra estacionado na vaga {ativo['vaga_codigo']}."}), 400

    vaga = conn.execute("SELECT * FROM vagas WHERE codigo = ?", (vaga_codigo,)).fetchone()
    if not vaga or vaga['ocupada'] == 1:
        conn.close()
        return jsonify({"erro": "Vaga indisponível ou inexistente."}), 400

    agora = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    conn.execute("UPDATE vagas SET ocupada = 1 WHERE codigo = ?", (vaga_codigo,))
    conn.execute('''
        INSERT INTO movimentacoes (placa, vaga_codigo, entrada, modalidade, status)
        VALUES (?, ?, ?, ?, 'ATIVO')
    ''', (placa, vaga_codigo, agora, modalidade))
    conn.commit()
    conn.close()
    return jsonify({"mensagem": f"Entrada registrada na vaga {vaga_codigo}!"})

@app.route('/api/saida/<int:mov_id>', methods=['POST'])
def registrar_saida(mov_id):
    conn = get_db()
    mov = conn.execute("SELECT * FROM movimentacoes WHERE id = ? AND status = 'ATIVO'", (mov_id,)).fetchone()
    if not mov:
        conn.close()
        return jsonify({"erro": "Movimentação não encontrada ou já encerrada."}), 400

    preco_row = conn.execute("SELECT valor FROM precos WHERE modalidade = ?", (mov['modalidade'],)).fetchone()
    valor_base = preco_row['valor'] if preco_row else 10.0

    entrada_dt = datetime.strptime(mov['entrada'], "%Y-%m-%d %H:%M:%S")
    saida_dt = datetime.now()
    horas = max(1, int((saida_dt - entrada_dt).total_seconds() // 3600) + 1)

    if mov['modalidade'] == 'Hora':
        valor_total = horas * valor_base
    else:
        valor_total = valor_base

    conn.execute('''
        UPDATE movimentacoes 
        SET saida = ?, valor_pago = ?, status = 'CONCLUIDO' 
        WHERE id = ?
    ''', (saida_dt.strftime("%Y-%m-%d %H:%M:%S"), valor_total, mov_id))
    conn.execute("UPDATE vagas SET ocupada = 0 WHERE codigo = ?", (mov['vaga_codigo'],))
    conn.commit()
    conn.close()
    return jsonify({"mensagem": f"Saída liberada! Total a pagar: R$ {valor_total:.2f}"})

if __name__ == '__main__':
    init_db()
    app.run(debug=True)