from app.core.trabalho import ESPERA_CURTA, ESPERA_LIMITE, MAX_TENTATIVAS, decidir


def concl(falhas, trechos=1000):
    return {"tipo": "concluido", "falhas": falhas, "trechos": trechos}


def erro(classe):
    return {"tipo": "erro", "classe": classe, "mensagem": "m"}


def test_sem_falhas_entrega():
    assert decidir(concl(0), [], 1, True).acao == "entregar"


def test_muitas_falhas_com_internet_espera_o_limite():
    d = decidir(concl(400), [], 1, True)
    assert (d.acao, d.segundos) == ("esperar", ESPERA_LIMITE)


def test_poucas_falhas_tenta_logo():
    d = decidir(concl(5), [], 1, True)  # 5 <= 2% de 1000
    assert (d.acao, d.segundos) == ("esperar", ESPERA_CURTA)


def test_falhas_sem_internet_espera_conexao():
    assert decidir(concl(400), [], 1, False).acao == "esperar_conexao"


def test_poucas_falhas_que_nao_caem_sao_entregues():
    # Mesmos 2 trechos falhando de novo: o serviço não traduz esses, não adianta insistir.
    assert decidir(concl(2), [2], 2, True).acao == "entregar"


def test_poucas_falhas_que_ainda_caem_tentam_de_novo():
    assert decidir(concl(2), [9], 2, True).acao == "esperar"


def test_muitas_falhas_que_nao_caem_continuam_esperando():
    # Bloqueio do Bing: a contagem fica parada, mas é grande demais para entregar.
    assert decidir(concl(300), [300], 2, True).acao == "esperar"


def test_no_limite_de_tentativas_entrega_o_que_tem():
    assert decidir(concl(300), [300] * 5, MAX_TENTATIVAS, True).acao == "entregar"


def test_erros_de_rede_e_limite():
    assert decidir(erro("rede"), [], 1, False).acao == "esperar_conexao"
    assert decidir(erro("rede"), [], 1, True).segundos == ESPERA_LIMITE
    assert decidir(erro("limite"), [], 1, True).segundos == ESPERA_LIMITE
    assert decidir(erro("limite"), [], MAX_TENTATIVAS, True).acao == "falhar"


def test_erros_definitivos_param():
    for classe in ("escaneado", "senha", "arquivo", "outro"):
        assert decidir(erro(classe), [], 1, True).acao == "falhar"
