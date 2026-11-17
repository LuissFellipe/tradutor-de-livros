from pathlib import Path

from app.worker import eventos


def test_progresso_traduz_etapa_e_numeros():
    ev = {
        "type": "progress_update",
        "stage": "Translate Paragraphs",
        "stage_current": 12,
        "stage_total": 80,
        "overall_progress": 47.5,
    }
    assert eventos.de_progresso(ev) == {
        "tipo": "progresso",
        "porcento": 47.5,
        "etapa": "Traduzindo o texto",
        "atual": 12,
        "total": 80,
        "fase": 2,
    }


def test_etapa_desconhecida_passa_como_veio():
    assert eventos.nome_etapa("Etapa Nova") == "Etapa Nova"


def test_mensagens_de_erro_em_portugues():
    assert "foto das páginas" in eventos.mensagem_de_erro("ScannedPDFError: Scanned PDF detected")
    assert "senha" in eventos.mensagem_de_erro("document is encrypted")
    assert "internet" in eventos.mensagem_de_erro("httpx.ConnectError: connection refused")
    assert "limitou" in eventos.mensagem_de_erro("HTTP 429 Too Many Requests")
    assert "registro" in eventos.mensagem_de_erro("KeyError: 'x'")


def test_classes_que_o_orquestrador_usa():
    # Texto real do teste com a internet bloqueada (2026-11-16)
    real = ("Translation subprocess initialization error: RetryError[<Future at 0x7f "
            "state=finished raised ProxyError>]")
    assert eventos.classificar(real) == "rede"
    assert eventos.classificar("ReadTimeout: HTTPSConnectionPool(host='www.bing.com')") == "rede"
    assert eventos.classificar("Babeldoc translation error: Scanned PDF detected.") == "escaneado"
    assert eventos.classificar("ValueError: File does not exist: /x.pdf") == "arquivo"
    assert eventos.de_erro("429 Client Error")["classe"] == "limite"
