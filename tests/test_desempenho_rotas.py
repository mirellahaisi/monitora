from backend.app import app
from backend import login
import backend.desempenho as desempenho


USUARIO_PROFESSOR = {
    "id": 22,
    "nome": "Professor Teste",
    "papel": "professor",
    "papel_id": 2,
}


class CursorFake:
    def __init__(self, fetchall_results=None, fetchone_results=None):
        self.fetchall_results = fetchall_results or []
        self.fetchone_results = fetchone_results or []
        self.executed = []

    def execute(self, sql, params=None):
        self.executed.append((sql, params))

    def fetchall(self):
        return self.fetchall_results.pop(0) if self.fetchall_results else []

    def fetchone(self):
        return self.fetchone_results.pop(0) if self.fetchone_results else None

    def close(self):
        pass


class ConexaoFake:
    def __init__(self, cursor):
        self._cursor = cursor

    def cursor(self, dictionary=True):
        return self._cursor

    def close(self):
        pass


def autenticar_professor(monkeypatch):
    monkeypatch.setattr(login, "validar_token", lambda token: USUARIO_PROFESSOR)


def test_desempenho_cursos_professor_filtra_vinculos(monkeypatch):
    autenticar_professor(monkeypatch)
    cursor = CursorFake([[{"id": 1, "nome": "ADS"}]])
    monkeypatch.setattr(desempenho, "criar_conexao", lambda: ConexaoFake(cursor))

    resposta = app.test_client().get(
        "/api/desempenho/cursos",
        headers={"Authorization": "Bearer token"},
    )

    sql, params = cursor.executed[0]
    assert resposta.status_code == 200
    assert "professor_turma_materia" in sql
    assert params == (USUARIO_PROFESSOR["id"],)


def test_desempenho_turmas_professor_filtra_vinculos(monkeypatch):
    autenticar_professor(monkeypatch)
    cursor = CursorFake([[{"id": 4, "nome": "Turma A", "periodo": 1}]])
    monkeypatch.setattr(desempenho, "criar_conexao", lambda: ConexaoFake(cursor))

    resposta = app.test_client().get(
        "/api/desempenho/turmas",
        headers={"Authorization": "Bearer token"},
    )

    sql, params = cursor.executed[0]
    assert resposta.status_code == 200
    assert "ptm.fk_usuario_id = %s" in sql
    assert params == (USUARIO_PROFESSOR["id"],)


def test_desempenho_alunos_professor_filtra_vinculos(monkeypatch):
    autenticar_professor(monkeypatch)
    cursor = CursorFake([[{"id": 8, "nome": "Aluno Teste"}]])
    monkeypatch.setattr(desempenho, "criar_conexao", lambda: ConexaoFake(cursor))

    resposta = app.test_client().get(
        "/api/desempenho/alunos",
        headers={"Authorization": "Bearer token"},
    )

    sql, params = cursor.executed[0]
    assert resposta.status_code == 200
    assert "ptm.fk_usuario_id = %s" in sql
    assert params == (USUARIO_PROFESSOR["id"],)


def test_desempenho_aluno_mostra_turma_nome_e_frequencia_real(monkeypatch):
    cursor = CursorFake(
        fetchall_results=[[{"materia": "Algoritmos", "media": 6.9}]],
        fetchone_results=[
            {"nome": "Aluno Teste", "turma_nome": "Turma A", "periodo": 1},
            {"total_aulas": 3, "presencas": 2, "faltas": 1},
            {"media_geral": 6.9},
        ],
    )
    monkeypatch.setattr(desempenho, "criar_conexao", lambda: ConexaoFake(cursor))

    resposta = app.test_client().get("/desempenho?aluno=8")
    html = resposta.get_data(as_text=True)

    assert resposta.status_code == 200
    assert "Matrícula" not in html
    assert "Turma: Turma A" in html
    assert "2 (66.7%)" in html
    assert "1 (33.3%)" in html
    assert "Faltas justificadas" not in html
