# Book Downloader

Aplicativo gráfico em Python para baixar sequencialmente até 10 livros, usando os links fornecidos e o botão de download da página.

## Requisitos

- Python 3.10 ou superior
- Tkinter (incluído nas instalações comuns do Python; em algumas distribuições Linux é necessário instalar o pacote `python3-tk`)
- Chromium do Playwright

## Instalação e execução

No Windows:

```powershell
py -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
python -m playwright install chromium
python main.py
```

No Linux:

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python -m playwright install chromium
python main.py
```

Cole até 10 URLs HTTP(S), uma por linha, e escolha uma pasta de destino. O navegador abre no primeiro link; faça login nele, se necessário, e confirme a janela para iniciar a fila. A sessão do navegador é mantida no perfil `~/.book_downloader/browser_profile` (no Windows, dentro da pasta do usuário). Os arquivos são salvos na pasta selecionada; um nome já existente recebe um sufixo numérico. Cada link é tentado até três vezes. Os links que continuarem falhando aparecem na lista da janela.

O aplicativo aguarda o início do download e salva o arquivo antes de passar ao próximo link. Use-o apenas em páginas e para conteúdo aos quais você tem autorização de acesso e download.
