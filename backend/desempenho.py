from flask import Blueprint, render_template, request, jsonify
from .conexao import criar_conexao
from .login import token_obrigatorio, papel_obrigatorio
from .percentuais import calcular_percentual

desempenho_bp = Blueprint("desempenho", __name__)

PAPEIS_PERMITIDOS = ("coordenador", "admin", "adm", "professor")


def _papel(usuario):
    return str(usuario.get("papel", "")).lower()


def _eh_coordenacao(usuario):
    return _papel(usuario) in ("coordenador", "admin", "adm")


def _professor_tem_acesso(cursor, usuario_id, turma_id, materia_id=None):
    params = [turma_id, usuario_id]
    filtro_materia = ""
    if materia_id:
        filtro_materia = " AND fk_materia_id = %s"
        params.append(materia_id)

    cursor.execute(f"""
        SELECT 1
        FROM professor_turma_materia
        WHERE fk_turma_id = %s
          AND fk_usuario_id = %s
          {filtro_materia}
        LIMIT 1
    """, tuple(params))
    return cursor.fetchone() is not None


def _parametro_id(nome):
    valor = request.args.get(nome)
    return valor if valor not in (None, "") else None

@desempenho_bp.route("/desempenho")
def desempenho():
    conexao = criar_conexao()
    cursor = conexao.cursor(dictionary=True)

    alunos = []
    aluno_id = request.args.get("aluno")
    dados = None

    if aluno_id:
        # Dados do aluno e turma
        cursor.execute("""
            SELECT u.nome, t.nome AS turma_nome, t.periodo
            FROM usuario u
            LEFT JOIN usuario_turma ut ON ut.fk_usuario_id = u.id
            LEFT JOIN turma t ON t.id = ut.fk_turma_id
            WHERE u.id = %s
            LIMIT 1
        """, (aluno_id,))
        aluno = cursor.fetchone()

        # Frequência
        cursor.execute("""
            SELECT
                COUNT(*) AS total_aulas,
                COALESCE(SUM(CASE WHEN presente = 1 THEN 1 ELSE 0 END), 0) AS presencas,
                COALESCE(SUM(CASE WHEN presente = 0 THEN 1 ELSE 0 END), 0) AS faltas
            FROM frequencia
            WHERE fk_usuario_id = %s
              AND presente IN (0, 1)
        """, (aluno_id,))
        freq = cursor.fetchone()

        total = int(freq["total_aulas"] or 0)
        presencas = int(freq["presencas"] or 0)
        faltas = int(freq["faltas"] or 0)
        pct_frequencia = calcular_percentual(presencas, total)
        pct_faltas = calcular_percentual(faltas, total)

        # Notas por matéria (para o gráfico)
        cursor.execute("""
            SELECT m.nome AS materia, AVG(n.valor) AS media
            FROM nota n
            INNER JOIN materia m ON m.id = n.fk_materia_id
            WHERE n.fk_usuario_id = %s
            GROUP BY m.nome
            ORDER BY m.nome
        """, (aluno_id,))
        notas_por_materia = cursor.fetchall()

        # Média geral
        cursor.execute("""
            SELECT AVG(valor) AS media_geral
            FROM nota
            WHERE fk_usuario_id = %s
        """, (aluno_id,))
        media_row = cursor.fetchone()
        media_geral = round(float(media_row["media_geral"]), 1) if media_row["media_geral"] else 0

        dados = {
            "nome": aluno["nome"] if aluno else "—",
            "turma": aluno.get("turma_nome") or "—" if aluno else "—",
            "total_aulas": total,
            "presencas": presencas,
            "faltas": faltas,
            "pct_frequencia": pct_frequencia,
            "pct_faltas": pct_faltas,
            "media_geral": media_geral,
            "notas_por_materia": notas_por_materia,
        }

    cursor.close()
    conexao.close()

    return render_template(
        "pages/desempenho.html",
        alunos=alunos,
        dados=dados,
        aluno_id=aluno_id,
        active_page="desempenho"
    )


@desempenho_bp.route("/api/desempenho/turmas")
@token_obrigatorio
@papel_obrigatorio(*PAPEIS_PERMITIDOS)
def api_desempenho_turmas(usuario):
    papel = _papel(usuario)
    usuario_id = usuario.get("id")
    curso_id = _parametro_id("curso_id")
    professor_id = _parametro_id("professor_id")

    conexao = criar_conexao()
    cursor = conexao.cursor(dictionary=True)

    joins = ["INNER JOIN curso c ON c.id = t.fk_curso_id"]
    filtros = ["t.ativo = 1"]
    params = []

    if papel == "professor":
        joins.append("INNER JOIN professor_turma_materia ptm ON ptm.fk_turma_id = t.id")
        filtros.append("ptm.fk_usuario_id = %s")
        params.append(usuario_id)
    elif professor_id:
        joins.append("INNER JOIN professor_turma_materia ptm ON ptm.fk_turma_id = t.id")
        filtros.append("ptm.fk_usuario_id = %s")
        params.append(professor_id)

    if curso_id:
        filtros.append("t.fk_curso_id = %s")
        params.append(curso_id)

    cursor.execute(f"""
        SELECT DISTINCT t.id, t.nome, t.periodo, c.nome AS curso_nome, c.id AS curso_id
        FROM turma t
        {' '.join(joins)}
        WHERE {' AND '.join(filtros)}
        ORDER BY c.nome, t.periodo, t.nome
    """, tuple(params))

    turmas = cursor.fetchall()
    cursor.close()
    conexao.close()
    return jsonify(turmas)


@desempenho_bp.route("/api/desempenho/cursos")
@token_obrigatorio
@papel_obrigatorio(*PAPEIS_PERMITIDOS)
def api_desempenho_cursos(usuario):
    papel = _papel(usuario)
    usuario_id = usuario.get("id")

    conexao = criar_conexao()
    cursor = conexao.cursor(dictionary=True)

    if papel == "professor":
        cursor.execute("""
            SELECT DISTINCT c.id, c.nome
            FROM curso c
            INNER JOIN turma t ON t.fk_curso_id = c.id
            INNER JOIN professor_turma_materia ptm ON ptm.fk_turma_id = t.id
            WHERE ptm.fk_usuario_id = %s
              AND c.ativo = 1
              AND t.ativo = 1
            ORDER BY c.nome
        """, (usuario_id,))
    else:
        cursor.execute("""
            SELECT id, nome
            FROM curso
            WHERE ativo = 1
            ORDER BY nome
        """)

    cursos = cursor.fetchall()
    cursor.close()
    conexao.close()
    return jsonify(cursos)


@desempenho_bp.route("/api/desempenho/professores")
@token_obrigatorio
@papel_obrigatorio(*PAPEIS_PERMITIDOS)
def api_desempenho_professores(usuario):
    if not _eh_coordenacao(usuario):
        return jsonify([])

    curso_id = _parametro_id("curso_id")

    conexao = criar_conexao()
    cursor = conexao.cursor(dictionary=True)

    if curso_id:
        cursor.execute("""
            SELECT DISTINCT u.id, u.nome
            FROM usuario u
            INNER JOIN papel p ON p.id = u.fk_papel_id
            INNER JOIN professor_turma_materia ptm ON ptm.fk_usuario_id = u.id
            INNER JOIN turma t ON t.id = ptm.fk_turma_id
            WHERE LOWER(p.descricao) = 'professor'
              AND u.ativo = 1
              AND t.ativo = 1
              AND t.fk_curso_id = %s
            ORDER BY u.nome
        """, (curso_id,))
    else:
        cursor.execute("""
            SELECT u.id, u.nome
            FROM usuario u
            INNER JOIN papel p ON p.id = u.fk_papel_id
            WHERE LOWER(p.descricao) = 'professor'
              AND u.ativo = 1
            ORDER BY u.nome
        """)

    professores = cursor.fetchall()
    cursor.close()
    conexao.close()
    return jsonify(professores)


@desempenho_bp.route("/api/desempenho/alunos")
@token_obrigatorio
@papel_obrigatorio(*PAPEIS_PERMITIDOS)
def api_desempenho_alunos(usuario):
    papel = _papel(usuario)
    usuario_id = usuario.get("id")
    curso_id = _parametro_id("curso_id")
    turma_id = _parametro_id("turma_id")
    professor_id = _parametro_id("professor_id")

    conexao = criar_conexao()
    cursor = conexao.cursor(dictionary=True)

    filtros = [
        "LOWER(p.descricao) = 'aluno'",
        "u.ativo = 1",
    ]
    params = []

    if papel == "professor":
        filtros.append("""
            EXISTS (
                SELECT 1
                FROM professor_turma_materia ptm
                WHERE ptm.fk_turma_id = ut.fk_turma_id
                  AND ptm.fk_usuario_id = %s
            )
        """)
        params.append(usuario_id)
    elif professor_id:
        filtros.append("""
            EXISTS (
                SELECT 1
                FROM professor_turma_materia ptm
                WHERE ptm.fk_turma_id = ut.fk_turma_id
                  AND ptm.fk_usuario_id = %s
            )
        """)
        params.append(professor_id)

    if curso_id:
        filtros.append("t.fk_curso_id = %s")
        params.append(curso_id)

    if turma_id:
        filtros.append("ut.fk_turma_id = %s")
        params.append(turma_id)

    cursor.execute(f"""
        SELECT DISTINCT u.id, u.nome
        FROM usuario u
        INNER JOIN papel p ON p.id = u.fk_papel_id
        LEFT JOIN usuario_turma ut ON ut.fk_usuario_id = u.id
        LEFT JOIN turma t ON t.id = ut.fk_turma_id
        WHERE {' AND '.join(filtros)}
        ORDER BY u.nome
    """, tuple(params))

    alunos = cursor.fetchall()
    cursor.close()
    conexao.close()
    return jsonify(alunos)


@desempenho_bp.route("/api/desempenho/materias")
@token_obrigatorio
@papel_obrigatorio(*PAPEIS_PERMITIDOS)
def api_desempenho_materias(usuario):
    turma_id = request.args.get("turma_id")
    if not turma_id:
        return jsonify([])

    papel = _papel(usuario)
    usuario_id = usuario.get("id")
    professor_id = _parametro_id("professor_id")

    conexao = criar_conexao()
    cursor = conexao.cursor(dictionary=True)

    if papel == "professor":
        cursor.execute("""
            SELECT DISTINCT m.id, m.nome
            FROM materia m
            INNER JOIN professor_turma_materia ptm ON ptm.fk_materia_id = m.id
            WHERE ptm.fk_turma_id = %s
              AND ptm.fk_usuario_id = %s
              AND m.ativo = 1
            ORDER BY m.nome
        """, (turma_id, usuario_id))
    elif professor_id:
        cursor.execute("""
            SELECT DISTINCT m.id, m.nome
            FROM materia m
            INNER JOIN professor_turma_materia ptm ON ptm.fk_materia_id = m.id
            WHERE ptm.fk_turma_id = %s
              AND ptm.fk_usuario_id = %s
              AND m.ativo = 1
            ORDER BY m.nome
        """, (turma_id, professor_id))
    else:
        cursor.execute("""
            SELECT DISTINCT m.id, m.nome
            FROM materia m
            INNER JOIN materias_turma mt ON mt.fk_materia_id = m.id
            WHERE mt.fk_turma_id = %s AND m.ativo = 1
            ORDER BY m.nome
        """, (turma_id,))

    materias = cursor.fetchall()
    cursor.close()
    conexao.close()
    return jsonify(materias)


@desempenho_bp.route("/api/desempenho/relatorio-turma")
@token_obrigatorio
@papel_obrigatorio(*PAPEIS_PERMITIDOS)
def api_relatorio_turma(usuario):
    turma_id  = request.args.get("turma_id")
    materia_id = request.args.get("materia_id")
    if not turma_id or not materia_id:
        return jsonify({"erro": "turma_id e materia_id são obrigatórios"}), 400

    conexao = criar_conexao()
    cursor = conexao.cursor(dictionary=True)

    if not _eh_coordenacao(usuario) and not _professor_tem_acesso(cursor, usuario.get("id"), turma_id, materia_id):
        cursor.close()
        conexao.close()
        return jsonify({"erro": "Você não tem acesso a esta turma e matéria."}), 403

    # Dados da turma e curso
    cursor.execute("""
        SELECT t.nome AS turma_nome, t.periodo, c.nome AS curso_nome
        FROM turma t
        INNER JOIN curso c ON c.id = t.fk_curso_id
        WHERE t.id = %s
    """, (turma_id,))
    turma = cursor.fetchone()

    # Nome da matéria
    cursor.execute("SELECT nome FROM materia WHERE id = %s", (materia_id,))
    materia = cursor.fetchone()

    # Professor responsável pela matéria nessa turma
    cursor.execute("""
        SELECT u.nome
        FROM professor_turma_materia ptm
        INNER JOIN usuario u ON u.id = ptm.fk_usuario_id
        WHERE ptm.fk_turma_id = %s AND ptm.fk_materia_id = %s
        LIMIT 1
    """, (turma_id, materia_id))
    prof_row = cursor.fetchone()
    professor = prof_row["nome"] if prof_row else "—"

    # Notas dos alunos da turma nessa matéria
    cursor.execute("""
        SELECT
            u.id,
            u.nome,
            MAX(CASE WHEN LOWER(n.observacao) LIKE '%1%' THEN n.valor END) AS nota1,
            MAX(CASE WHEN LOWER(n.observacao) LIKE '%2%' THEN n.valor END) AS nota2,
            AVG(n.valor) AS media
        FROM usuario u
        INNER JOIN usuario_turma ut ON ut.fk_usuario_id = u.id
        INNER JOIN papel p ON p.id = u.fk_papel_id
        LEFT JOIN nota n ON n.fk_usuario_id = u.id AND n.fk_materia_id = %s
        WHERE ut.fk_turma_id = %s
          AND u.ativo = 1
          AND LOWER(p.descricao) = 'aluno'
        GROUP BY u.id, u.nome
        ORDER BY u.nome
    """, (materia_id, turma_id))
    alunos_raw = cursor.fetchall()

    cursor.close()
    conexao.close()

    APROVACAO = 7.0
    alunos = []
    soma = 0
    aprovados = 0
    reprovados = 0
    dist = {"0_5": 0, "6_7": 0, "8_10": 0}

    for a in alunos_raw:
        n1    = float(a["nota1"]) if a["nota1"] is not None else None
        n2    = float(a["nota2"]) if a["nota2"] is not None else None
        media = float(a["media"]) if a["media"] is not None else None

        if media is not None:
            soma += media
            if media >= APROVACAO:
                aprovados += 1
            else:
                reprovados += 1
            if media < 6:
                dist["0_5"] += 1
            elif media < 8:
                dist["6_7"] += 1
            else:
                dist["8_10"] += 1

        alunos.append({
            "nome":  a["nome"],
            "nota1": round(n1, 1) if n1 is not None else None,
            "nota2": round(n2, 1) if n2 is not None else None,
            "media": round(media, 2) if media is not None else None,
            "aprovado": media is not None and media >= APROVACAO,
        })

    total_com_nota = aprovados + reprovados
    media_geral = round(soma / total_com_nota, 2) if total_com_nota else 0

    return jsonify({
        "turma_nome":  turma["turma_nome"] if turma else "—",
        "curso_nome":  turma["curso_nome"] if turma else "—",
        "periodo":     f"{turma['periodo']}º período" if turma else "—",
        "materia_nome": materia["nome"] if materia else "—",
        "professor":   professor,
        "media_geral": media_geral,
        "aprovados":   aprovados,
        "reprovados":  reprovados,
        "total":       len(alunos),
        "distribuicao": dist,
        "alunos":      alunos,
    })
