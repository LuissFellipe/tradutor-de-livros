"""Ponto de entrada do executável (PyInstaller). Do código, use `python -m app`.

O mesmo programa vira dois executáveis na pasta do app (ver tradutor.spec):

- `TradutorDeLivros`: a janela;
- `motor`: o processo de tradução, chamado pela janela com `--motor`
  (ver app/motor.py).

E há um terceiro uso, que ninguém chama à mão: o motor cria um processo filho
com `multiprocessing`. No Windows esse filho é o próprio `motor.exe`, relançado
com `--multiprocessing-fork`, e o `freeze_support()` é quem o reconhece e roda
o filho em vez do programa. Antes disso o filho precisa dos remendos do vigia
(contar trechos que falharam, timeout no Bing): do código ele os recebe
reimportando o módulo do worker, mas empacotado o Windows não reimporta nada.
"""

import multiprocessing
import sys

if __name__ == "__main__":
    if "--multiprocessing-fork" in sys.argv:
        from app.worker import vigia

        vigia.instalar()
    multiprocessing.freeze_support()  # filho do motor: roda aqui e sai

    from app.motor import FLAG

    if len(sys.argv) > 1 and sys.argv[1] == FLAG:
        del sys.argv[1]
        from app.worker.__main__ import main
    else:
        from app.__main__ import main
    sys.exit(main())
