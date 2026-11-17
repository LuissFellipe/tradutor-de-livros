from app.core.trabalho import nome_livre


def test_nome_livre_nao_sobrescreve(tmp_path):
    assert nome_livre(tmp_path, "Livro (PT)").name == "Livro (PT).pdf"
    (tmp_path / "Livro (PT).pdf").touch()
    assert nome_livre(tmp_path, "Livro (PT)").name == "Livro (PT) 2.pdf"
    (tmp_path / "Livro (PT) 2.pdf").touch()
    assert nome_livre(tmp_path, "Livro (PT)").name == "Livro (PT) 3.pdf"
