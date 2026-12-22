# Book Downloader

Aplicativo gráfico em Python para baixar sequencialmente livros usando os links fornecidos e o botão de download da página.

## Requisitos

- Python 3.10 ou superior
- Tkinter (incluído nas instalações comuns do Python; em algumas distribuições Linux é necessário instalar o pacote `python3-tk`)
- Chromium do Playwright

## Instalação e execução

No Windows:

```powershell
py -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
$env:PLAYWRIGHT_BROWSERS_PATH = (Join-Path $PWD ".playwright-browsers")
.\.venv\Scripts\python.exe -m playwright install chromium
.\.venv\Scripts\python.exe main.py
```

No Linux:

```bash
python3 -m venv .venv
./.venv/bin/python -m pip install -r requirements.txt
export PLAYWRIGHT_BROWSERS_PATH="$(pwd)/.playwright-browsers"
./.venv/bin/python -m playwright install chromium
./.venv/bin/python main.py
```

Os comandos usam diretamente o Python do ambiente virtual, sem depender da ativação do `.venv`: assim, os pacotes ficam em `.venv` mesmo se a política do PowerShell impedir a ativação. O Chromium do Playwright e o perfil do navegador também ficam dentro do projeto em `.playwright-browsers` e `.book_downloader`. Essas pastas são locais e ignoradas pelo Git.

No VS Code, se o interpretador não for selecionado automaticamente, use **Python: Select Interpreter** na paleta de comandos (`Ctrl+Shift+P`) e escolha o Python dentro de `.venv`.

Cole quantas URLs HTTP(S) quiser, uma por linha, e escolha uma pasta de destino. O navegador abre no primeiro link; faça login nele, se necessário, e confirme a janela para iniciar a fila. Os arquivos são salvos na pasta selecionada; um nome já existente recebe um sufixo numérico. Cada link é tentado até três vezes. A fila mostra o estado de cada link e para automaticamente se detectar a seção `section.download-limits-error`.

Use **Salvar progresso** para guardar em um arquivo JSON a fila, o estado de cada link e a pasta de destino. **Continuar** solicita um arquivo salvo e retoma os links ainda não concluídos, sem repetir os que tiveram sucesso. Se o limite diário for atingido, salve o progresso e use **Continuar** depois que o limite for renovado. O aplicativo aguarda o início do download e salva o arquivo antes de passar ao próximo link. Use-o apenas em páginas e para conteúdo aos quais você tem autorização de acesso e download.
