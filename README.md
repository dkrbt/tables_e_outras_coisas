# CEDOM

Sistema interno da secretaria do Colégio Estadual Delfino Oclécio Machado.

- `CEDOM_API/`: API em Python (só biblioteca padrão) com SQLite, login por sessão e papéis (leitura, secretaria, direção).
- `CEDOM_Web/`: páginas do portal, servidas pelo Caddy atrás do login.

Dados de alunos e servidores não ficam neste repositório; existem só no servidor.

## Testes

    cd CEDOM_API && python3 -m unittest discover -p 'test_*.py'

## CI/CD

- **CI** (`.github/workflows/ci.yml`): roda os testes e barra CPFs e arquivos de dados em todo push e pull request.
- **CD** (`CEDOM_API/implantar.py`): o servidor consulta o GitHub a cada 5 minutos e implanta o último commit da `main` aprovado no CI. Só sobrescreve arquivos do repositório, reinicia a API se o código dela mudou e volta à versão anterior se ela não subir.
