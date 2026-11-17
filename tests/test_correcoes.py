import pytest

from app.worker.correcoes import e_fragmento, termo_fixo, vocabulario


@pytest.mark.parametrize("texto, esperado", [
    ("Foreword", "Apresentação"),
    ("Foreword. . . . . . . . . . . . xiii", "Apresentação. . . . . . . . . . . . xiii"),
    ("Preface. . . . . . xv", "Prefácio. . . . . . xv"),
    ("Table of Contents", "Sumário"),
    ("  ACKNOWLEDGMENTS  ", "Agradecimentos"),
    ("About the Author 512", "Sobre o autor 512"),
    ("vi | Table of Contents", "vi | Sumário"),
    ("Table of Contents | xi", "Sumário | xi"),
    ("vi {v1}Table of Contents", "vi {v1}Sumário"),  # o motor troca a barra por marcador
    ("Table of Contents {v2} xi", "Sumário {v2} xi"),
])
def test_termo_fixo(texto, esperado):
    assert termo_fixo(texto) == esperado


@pytest.mark.parametrize("texto", [
    "The foreword was written by Matei",  # frase, não título
    "Preface to the second edition",
    "Index the table by date",
    "Spark",
])
def test_termo_fixo_nao_mexe_em_frase(texto):
    assert termo_fixo(texto) is None


LIVRO = vocabulario([
    "1. Introduction to Apache Spark: A Unified Analytics Engine",
    "Speed Modularity Spark Sparkling Certiﬁed",
])


def test_pedaco_de_palavra_e_reconhecido():
    assert e_fragmento("Introd", LIVRO)
    assert e_fragmento(" Analyt ", LIVRO)


@pytest.mark.parametrize("texto", [
    "Spark",  # palavra inteira do livro, mesmo sendo começo de "Sparkling"
    "Modularity",  # título de uma palavra
    "Certified",  # ligadura no PDF: o NFKC iguala
    "Introduction to",  # mais de uma palavra
    "Ab",  # menos de 3 letras
    "Xyzzy",  # não é começo de palavra do livro
    "1.",
])
def test_nao_apaga_texto_de_verdade(texto):
    assert not e_fragmento(texto, LIVRO)


def test_sem_vocabulario_nao_apaga():
    assert not e_fragmento("Introd", set())


from app.worker import correcoes as c  # noqa: E402


def test_nomes_mantidos_so_o_que_o_bing_manteve_quase_sempre():
    registro = ["Spark\t1"] * 9 + ["Spark\t0"] + ["Conclusion\t0"] * 8 + ["Python\t1"] * 3 + ["lixo"]
    assert c.nomes_mantidos(registro) == {"Spark"}  # Python: poucas ocorrências


def test_aspas_vao_e_voltam():
    assert c.entre_aspas("Spark Stages 28 (Sparkling)", {"Spark"}) == '"Spark" Stages 28 (Sparkling)'
    assert c.sem_aspas('Estágios de "Spark" 28', {"Spark"}) == "Estágios de Spark 28"
    assert c.sem_aspas("Estágios de “Spark” 28", {"Spark"}) == "Estágios de Spark 28"


def test_nomes_perdidos():
    assert c.nomes_perdidos("Spark Stages 28", "Estágios de Faísca 28", {"Spark"}) == {"Spark"}
    assert c.nomes_perdidos("Spark Tasks 28", "Tarefas do Spark 28", {"Spark"}) == set()
    assert c.nomes_perdidos("Conclusion 42", "Conclusão 42", {"Spark"}) == set()


class _Falso:
    """Imita o Bing: sem aspas, "Spark" vira "Faísca"."""

    def translate(self, text, ignore_cache=False, rate_limit_params=None):
        self.pedidos.append(text)
        if '"Spark"' in text:
            return text.replace('"Spark" Stages', 'Estágios de "Spark"')
        return text.replace("Spark Stages", "Estágios de Faísca")


def _embrulhar(monkeypatch, tmp_path, nomes):
    import types, sys
    base = types.ModuleType("pdf2zh_next.translator.base_translator")
    base.BaseTranslator = _Falso
    monkeypatch.setitem(sys.modules, "pdf2zh_next.translator.base_translator", base)
    monkeypatch.setattr(_Falso, "translate", _Falso.translate)
    arq = tmp_path / "nomes.txt"
    arq.write_text("\n".join(nomes))
    monkeypatch.setenv(c.VARIAVEL_NOMES, str(arq))
    monkeypatch.delenv(c.VARIAVEL_VOCABULARIO, raising=False)
    c.instalar()
    t = _Falso()
    t.pedidos = []
    return t


def test_embrulho_pede_de_novo_com_aspas(monkeypatch, tmp_path):
    t = _embrulhar(monkeypatch, tmp_path, ["Spark"])
    assert t.translate("Spark Stages 28") == "Estágios de Spark 28"
    assert t.pedidos == ["Spark Stages 28", '"Spark" Stages 28']
    assert t.translate("Foreword. . . xiii") == "Apresentação. . . xiii"
    assert t.translate("Hello", ignore_cache=True) == "Hello"  # teste do motor passa direto


def test_sem_nomes_nao_repete_pedido(monkeypatch, tmp_path):
    t = _embrulhar(monkeypatch, tmp_path, [])
    assert t.translate("Spark Stages 28") == "Estágios de Faísca 28"
    assert t.pedidos == ["Spark Stages 28"]
