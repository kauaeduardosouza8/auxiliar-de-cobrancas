# Auxiliar de Cobranças

Aplicativo desktop para Windows em Python, PySide6, Qt Quick/QML e SQLite.
Organiza clientes e listagens de crediário, importa relatórios Excel e acompanha
cobranças, cartas, SPC, negociações, parcelas e pagamentos.

Este repositório contém o código da versão atualmente utilizada, a interface,
o ícone, os testes e as ferramentas de compilação. Dados operacionais e
distribuições executáveis são mantidos localmente.

## Requisitos

- Windows 10/11 de 64 bits.
- Python 3.11 ou superior; ambiente conferido com Python 3.12.14.
- PySide6 6.11.1 e openpyxl 3.1.5, fixados conforme o ambiente em uso.
- WhatsApp Web ou Desktop, caso utilize a preparação de cobranças.

SQLite e `unittest` fazem parte da biblioteca padrão do Python.

## Instalação e execução

No PowerShell, dentro da pasta clonada:

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

Não é necessário ativar o ambiente virtual. Para a **primeira utilização com
uma base vazia**, execute:

```powershell
.\.venv\Scripts\python.exe main.pyw --criar-banco
```

Nas próximas execuções, abra normalmente:

```powershell
.\.venv\Scripts\python.exe main.pyw
```

Sem `--criar-banco`, o sistema recusa um banco ausente ou vazio, para evitar que
o desaparecimento da base oficial seja tratado como uma instalação nova.

Para usar uma **base existente**, feche o aplicativo e restaure uma cópia
consistente em `Sistema Auxiliar de Cobrancas/dados/crediario.db` antes de iniciar.
Preserve os backups e a instalação original. O repositório não inclui cadastros,
históricos, preferências ou planilhas de clientes.

## Dados e backups

| Conteúdo local | Caminho padrão |
|---|---|
| Banco SQLite | `Sistema Auxiliar de Cobrancas/dados/crediario.db` |
| Planilhas de inadimplentes | `Sistema Auxiliar de Cobrancas/dados/Inadimplentes/` |
| Planilhas de pagamentos | `Sistema Auxiliar de Cobrancas/dados/Pagamentos/` |
| Backups automáticos | `Backups do sistema/banco_dados/automaticos/` |
| Versões anteriores do programa e fonte | `Backups do sistema/` |
| Programa compilado | `Sistema Auxiliar de Cobrancas/programa/` |

O código-fonte e o executável usam a mesma base quando executados nesta
estrutura. O banco fica fora da pasta substituída na compilação.
Para uma instalação separada ou testes, configure os caminhos antes de abrir:

```powershell
$env:AUXILIAR_COBRANCAS_DADOS = Join-Path $PWD '.test-tmp/dados'
$env:AUXILIAR_COBRANCAS_BACKUPS = Join-Path $PWD '.test-tmp/backups'
.\.venv\Scripts\python.exe main.pyw --criar-banco
```

As variáveis valem para a sessão atual do terminal. Opcionalmente, defina
`AUXILIAR_COBRANCAS_DDD_PADRAO` (ou configure o campo correspondente em
**Aparência**) para completar automaticamente telefones de 8 ou 9 dígitos sem
código de área. As preferências de interface são persistidas pelo Qt (`QSettings`).

## Estrutura

```text
main.pyw                            Entrada do aplicativo
app_paths.py                        Caminhos de dados e recursos
database.py                         Persistência e operações SQLite
backups_automaticos.py              Agendamento de backups
importers.py                        Leitura e importação de planilhas
regras_cobranca.py                  Regras de cobrança
qml_backend.py                     Integração entre Python e QML
qml/                               Janela, páginas e componentes
assets/app_icon.ico                Ícone do aplicativo
scripts/backup_sqlite.py            Backup consistente usado na compilação
tests/                             Regressões de dados, backend e interface
docs/uso.md                        Guia de operação
requirements.txt                   Dependências para executar
requirements-build.txt             Dependências para compilar
LICENSE                            Licença MIT do projeto
AuxiliarCobrancas.spec              Configuração do PyInstaller
compilar_executavel.ps1             Compilação e preservação da instalação
atualizar_executavel_automatico.ps1  Testes e atualização do executável
Atualizar executavel.cmd           Atalho para o atualizador
```

Os módulos permanecem na raiz para manter os contratos de importação, os
caminhos de dados e as ferramentas de atualização da versão em uso.

## Validação

Execute a suíte com dados e backups isolados:

```powershell
$env:AUXILIAR_COBRANCAS_DADOS = Join-Path $PWD '.test-tmp/dados'
$env:AUXILIAR_COBRANCAS_BACKUPS = Join-Path $PWD '.test-tmp/backups'
$env:QT_QPA_PLATFORM = 'offscreen'
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
.\.venv\Scripts\python.exe main.pyw --smoke-test
Remove-Item Env:QT_QPA_PLATFORM, Env:AUXILIAR_COBRANCAS_DADOS, Env:AUXILIAR_COBRANCAS_BACKUPS
```

O smoke test carrega a interface e encerra o processo. A suíte usa bancos e
preferências temporários. A validação visual interativa é feita no Windows.

## Compilação do executável

O PyInstaller é necessário somente para gerar a distribuição:

```powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\compilar_executavel.ps1 -ReinstalarDependencias
```

O script prepara `.venv-build`, cria backups, compila e valida a inicialização.
Feche o programa antes de compilar. Para atualizações posteriores, use
`Atualizar executavel.cmd`: ele verifica alterações e executa os testes antes
de substituir o programa. Para reinstalar dependências na atualização:

```powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\atualizar_executavel_automatico.ps1 -Forcar -ReinstalarDependencias
```

## Operação e versionamento

Veja o [guia de uso](docs/uso.md) para os fluxos e atalhos. O envio pelo WhatsApp
é manual: o operador envia a mensagem e confirma o registro no sistema.
Os pagamentos importados exigem revisão manual.

O `.gitignore` usa uma lista explícita dos arquivos publicáveis. Bancos,
planilhas, backups, executáveis, caches, ambientes virtuais, preferências,
credenciais e relatórios locais ficam fora do Git. Ao acrescentar um arquivo
necessário ao projeto, atualize a lista e confira `git status` antes do commit.

## Licença

Distribuído sob a licença [MIT](LICENSE).
