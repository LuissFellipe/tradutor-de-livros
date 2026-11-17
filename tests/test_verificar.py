import pymupdf

from app.core.verificar import verificar_pdf


def _pdf(caminho, texto: str | None, paginas=5, senha=None):
    doc = pymupdf.open()
    for _ in range(paginas):
        pg = doc.new_page()
        if texto:
            pg.insert_text((72, 72), texto)
        else:
            pg.draw_rect(pymupdf.Rect(50, 50, 500, 700), fill=(0.5, 0.5, 0.5))
    kw = {}
    if senha:
        kw = dict(encryption=pymupdf.PDF_ENCRYPT_AES_256, user_pw=senha, owner_pw=senha)
    doc.save(caminho, **kw)


def test_pdf_com_texto_passa(tmp_path):
    p = tmp_path / "ok.pdf"
    _pdf(p, "This is a perfectly ordinary paragraph of English text for testing.")
    v = verificar_pdf(p)
    assert v.ok and v.paginas == 5


def test_pdf_so_imagem_e_escaneado(tmp_path):
    p = tmp_path / "foto.pdf"
    _pdf(p, None)
    v = verificar_pdf(p)
    assert not v.ok and "foto das páginas" in v.problema


def test_pdf_com_senha(tmp_path):
    p = tmp_path / "senha.pdf"
    _pdf(p, "texto qualquer com conteúdo suficiente para passar no limite", senha="x")
    assert "senha" in verificar_pdf(p).problema


def test_arquivo_que_nao_e_pdf(tmp_path):
    p = tmp_path / "quebrado.pdf"
    p.write_bytes(b"isto nao e um pdf")
    assert "danificado" in verificar_pdf(p).problema


def test_escaneado_com_ocr_passa_e_liga_o_modo_ocr(tmp_path):
    p = tmp_path / "ocr.pdf"
    doc = pymupdf.open()
    for _ in range(3):
        pg = doc.new_page()
        pg.draw_rect(pymupdf.Rect(50, 50, 500, 700), fill=(0.8, 0.8, 0.8))
        pg.insert_text((72, 72), "Invisible OCR layer text over a scanned page image.", render_mode=3)
    doc.save(p)
    v = verificar_pdf(p)
    assert v.ok and v.ocr


def test_pdf_de_texto_comum_nao_liga_ocr(tmp_path):
    p = tmp_path / "ok.pdf"
    _pdf(p, "This is a perfectly ordinary paragraph of English text for testing.")
    assert verificar_pdf(p).ocr is False


def test_pagina_vitrine_junta_linhas_em_paragrafos(tmp_path):
    from app.core.paginas import pagina_vitrine

    p = tmp_path / "linhas.pdf"
    doc = pymupdf.open()
    pg = doc.new_page()
    # cada linha como bloco separado, como em alguns PDFs reais
    for i in range(8):
        pg.insert_text((72, 100 + i * 16), "This is one line of a long paragraph of English text.")
    doc.save(p)
    v = pagina_vitrine(p)
    assert v is not None and len(v.blocos) == 1
