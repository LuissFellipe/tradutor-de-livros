import json

from app.core.trabalho import ler_trechos
from app.worker.correcoes import limpar_para_tela


def test_le_so_linhas_completas_e_continua_de_onde_parou(tmp_path):
    arq = tmp_path / ".trechos.jsonl"
    um = json.dumps({"en": "One two", "pt": "Um dois"}, ensure_ascii=False)
    arq.write_text(um + "\n" + '{"en": "Thr', encoding="utf-8")  # a segunda ainda sendo escrita
    trechos, pos = ler_trechos(arq, 0)
    assert trechos == [{"en": "One two", "pt": "Um dois"}]
    with open(arq, "a", encoding="utf-8") as f:
        f.write('ee", "pt": "Três"}\nlixo\n')
    trechos, pos2 = ler_trechos(arq, pos)
    assert trechos == [{"en": "Three", "pt": "Três"}]
    assert pos2 == arq.stat().st_size
    assert ler_trechos(arq, pos2) == ([], pos2)


def test_arquivo_que_nao_existe(tmp_path):
    assert ler_trechos(tmp_path / "nada.jsonl", 0) == ([], 0)


def test_limpa_marcadores_do_motor():
    texto = "Use the {v1} function <style id='2'>select</style> to   pick {v12} columns"
    assert limpar_para_tela(texto) == "Use the function select to pick columns"
