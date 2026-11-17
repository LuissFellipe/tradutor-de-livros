from app.core import config, estado


def test_todos_pendentes_nao_apaga_nada(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "pasta_dados", lambda: tmp_path)
    assert estado.todos_pendentes() == []
    a = estado.Estado(entrada="/a.pdf", pasta_saida="/s", iniciado_em="2026-11-01T10:00:00")
    b = estado.Estado(entrada="/b.pdf", pasta_saida="/s", situacao="pausado")
    c = estado.Estado(entrada="/c.pdf", pasta_saida="/s", situacao="concluido")
    for e in (a, b, c):
        e.salvar()
    assert {e.entrada for e in estado.todos_pendentes()} == {"/a.pdf", "/b.pdf"}
    # com a fila, dois livros podem ter Estado ao mesmo tempo: nenhum some
    assert {e.entrada for e in estado.todos_pendentes()} == {"/a.pdf", "/b.pdf"}
