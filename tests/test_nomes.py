import pytest

from app.core.nomes import nome_curto


@pytest.mark.parametrize("arquivo, esperado", [
    ("Learning Spark -- Jules S. Damji -- 2, 2020 -- O'Reilly Media -- 9781492050049 -- Anna's Archive.pdf",
     "Learning Spark"),
    ("Python Crash Course (for Beginners) -- Eric Matthes.pdf", "Python Crash Course"),
    ("Data Engineering_ A Practical Guide.pdf", "Data Engineering - A Practical Guide"),
    ("Spark - O Guia Definitivo.pdf", "Spark - O Guia Definitivo"),
    ("Livro.PDF", "Livro"),
    ("Titulo   com  espacos.pdf", "Titulo com espacos"),
])
def test_nome_curto(arquivo, esperado):
    assert nome_curto(arquivo) == esperado


def test_corta_em_80_sem_deixar_traco_no_fim():
    nome = nome_curto("A" * 78 + " - Volume 2.pdf")
    assert len(nome) <= 80 and not nome.endswith((" ", "-"))


def test_nunca_vazio():
    assert nome_curto(" -- autor.pdf")
