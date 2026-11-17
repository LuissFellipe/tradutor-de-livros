from app.core import config, historico


def test_adicionar_listar_remover(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "pasta_dados", lambda: tmp_path)
    assert historico.listar() == []
    historico.adicionar("/livros/A.pdf", "/s/A (PT).pdf", None, 100)
    historico.adicionar("/livros/B.pdf", "/s/B (PT).pdf", "/s/B (PT e original).pdf", 200, falhas=2)
    itens = historico.listar()
    assert [i["livro"] for i in itens] == ["B", "A"]  # mais recente primeiro
    assert itens[0]["falhas"] == 2
    historico.remover(0)
    assert [i["livro"] for i in historico.listar()] == ["A"]
