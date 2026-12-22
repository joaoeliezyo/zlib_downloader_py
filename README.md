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

Cole quantas URLs HTTP(S) quiser, uma por linha, e escolha uma pasta de destino. O navegador abre no primeiro link; faça login nele, se necessário, e confirme a janela para iniciar a fila. A sessão do navegador é mantida no perfil `~/.book_downloader/browser_profile` (no Windows, dentro da pasta do usuário). Os arquivos são salvos na pasta selecionada; um nome já existente recebe um sufixo numérico. Cada link é tentado até três vezes. A fila mostra o estado de cada link e para automaticamente se detectar a seção `section.download-limits-error`.

Use **Salvar progresso** para guardar em um arquivo JSON a fila, o estado de cada link e a pasta de destino. **Continuar** solicita um arquivo salvo e retoma os links ainda não concluídos, sem repetir os que tiveram sucesso. Se o limite diário for atingido, salve o progresso e use **Continuar** depois que o limite for renovado. O aplicativo aguarda o início do download e salva o arquivo antes de passar ao próximo link. Use-o apenas em páginas e para conteúdo aos quais você tem autorização de acesso e download.
