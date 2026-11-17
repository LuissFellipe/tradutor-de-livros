import pymupdf

from app.core import sumario


def _pdf(caminho, paginas: list[list[str]]):
    """PDF com uma página por lista de linhas."""
    doc = pymupdf.open()
    for linhas in paginas:
        pg = doc.new_page()
        for k, linha in enumerate(linhas):
            pg.insert_text((50, 60 + 16 * k), linha, fontsize=10)
    doc.save(caminho)
    return caminho


SUMARIO = [
    "Contents",
    "1. Introduction . . . . . . . . . . . . . 1",
    "2. Spark Basics ........................ 15",
    "3. The API . . . . . . . . . . . . . . . 42",
    "Preface . . . . . . . . . . . . . . . . . xi",
]
TEXTO = ["Chapter 1", "Spark is a unified engine. It runs everywhere.", "See page 3."]


def test_acha_so_a_pagina_com_pontilhado(tmp_path):
    p = _pdf(tmp_path / "a.pdf", [TEXTO, SUMARIO, TEXTO])
    assert sumario.paginas_de_sumario(p) == [2]


def test_duas_linhas_nao_bastam(tmp_path):
    p = _pdf(tmp_path / "a.pdf", [SUMARIO[:3]])
    assert sumario.paginas_de_sumario(p) == []


def test_respeita_o_intervalo_traduzido(tmp_path):
    p = _pdf(tmp_path / "a.pdf", [SUMARIO, TEXTO, SUMARIO])
    assert sumario.paginas_de_sumario(p, "2-3") == [3]
    assert sumario.paginas_de_sumario(p, "1,3") == [1, 3]


def test_so_procura_no_comeco(tmp_path):
    p = _pdf(tmp_path / "a.pdf", [TEXTO] * sumario.LIMITE_PAGINAS + [SUMARIO])
    assert sumario.paginas_de_sumario(p) == []


def test_troca_paginas_e_mantem_as_outras(tmp_path):
    alvo = _pdf(tmp_path / "livro.pdf", [["um"], ["dois"], ["tres"], ["quatro"]])
    s2 = _pdf(tmp_path / "s2.pdf", [["DOIS NOVO"]])
    s4 = _pdf(tmp_path / "s4.pdf", [["QUATRO NOVO"]])
    assert sumario.trocar_paginas(alvo, {4: s4, 2: s2, 9: s2}) == 2
    with pymupdf.open(alvo) as d:
        textos = [d[i].get_text().strip() for i in range(d.page_count)]
    assert textos == ["um", "DOIS NOVO", "tres", "QUATRO NOVO"]
    assert not list(tmp_path.glob(".*sumario"))  # o temporário não sobra


def test_sem_troca_nao_regrava(tmp_path):
    alvo = _pdf(tmp_path / "livro.pdf", [["um"]])
    antes = alvo.stat().st_mtime_ns
    assert sumario.trocar_paginas(alvo, {5: alvo}) == 0
    assert alvo.stat().st_mtime_ns == antes


CONTINUACAO = [  # página de continuação: pontilhado só na linha do capítulo
    "Spark Jobs 27", "Spark Stages 28", "Spark Tasks 28",
    "Transformations, Actions, and Lazy Evaluation 28",
    "Narrow and Wide Transformations 30", "The Spark UI 31",
    "Your First Standalone Application 34", "Counting M&Ms for the Cookie Monster 35",
    "Building Standalone Applications in Scala 40", "Summary 42",
    "3. Apache Spark's Structured APIs. . . . . . . . . . . . 43",
]


def test_sumario_sem_pontilhado(tmp_path):
    p = _pdf(tmp_path / "a.pdf", [TEXTO, CONTINUACAO])
    assert sumario.paginas_de_sumario(p) == [2]


def test_numeros_fora_de_ordem_nao_sao_sumario():
    linhas = [f"Row {k} total {n}" for k, n in enumerate([90, 12, 55, 3, 70, 8, 41, 2, 66, 9])]
    assert not sumario.e_sumario("\n".join(linhas))


def test_romanos_antes_dos_arabicos():
    linhas = ["Foreword xiii", "Preface xv", "Who Should Read xvi", "Conventions xviii"] + [
        f"Chapter {k} {k * 10}" for k in range(1, 7)
    ]
    assert sumario.e_sumario("\n".join(linhas))
