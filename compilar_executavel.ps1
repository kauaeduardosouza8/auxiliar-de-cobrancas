param(
    [switch]$ReinstalarDependencias
)

$ErrorActionPreference = "Stop"
$raiz = [System.IO.Path]::GetFullPath($PSScriptRoot)
$ambiente = Join-Path $raiz ".venv-build"
$pythonAmbiente = Join-Path $ambiente "Scripts\python.exe"
$distribuicao = Join-Path $raiz "Sistema Auxiliar de Cobrancas"
$programa = Join-Path $distribuicao "programa"
$dados = Join-Path $distribuicao "dados"
$pastaBackups = Join-Path $raiz "Backups do sistema"
$versoes = Join-Path $pastaBackups "programas_anteriores"
$versoesFonte = Join-Path $pastaBackups "codigo_fonte"
$backupsBanco = Join-Path $pastaBackups "banco_dados\automaticos"
$temporario = Join-Path $raiz ".build-executavel"
$saidaPyInstaller = Join-Path $temporario "dist"
$trabalhoPyInstaller = Join-Path $temporario "work"
$programaGerado = Join-Path $saidaPyInstaller "Auxiliar de Cobrancas"

function Confirmar-DentroDoProjeto([string]$Caminho) {
    $resolvido = [System.IO.Path]::GetFullPath($Caminho)
    if (-not $resolvido.StartsWith($raiz, [System.StringComparison]::OrdinalIgnoreCase)) {
        throw "Operação recusada fora da pasta do projeto: $resolvido"
    }
    return $resolvido
}

function Criar-BackupBancoConsistente([string]$Origem, [string]$Destino) {
    $utilitarioBackup = Join-Path $raiz "scripts\backup_sqlite.py"
    & $pythonAmbiente $utilitarioBackup $Origem $Destino
    if ($LASTEXITCODE -ne 0 -or -not (Test-Path -LiteralPath $Destino)) {
        throw "Não foi possível criar um backup SQLite consistente antes da compilação."
    }
}

if (-not (Test-Path -LiteralPath $pythonAmbiente)) {
    $pythonBase = $null
    foreach ($comando in @("py", "python")) {
        $encontrado = Get-Command $comando -ErrorAction SilentlyContinue
        if ($encontrado) { $pythonBase = $encontrado.Source; break }
    }
    if (-not $pythonBase) { throw "Instale Python 3.11 ou superior e disponibilize py ou python no PATH." }
    & $pythonBase -m venv $ambiente
    if ($LASTEXITCODE -ne 0) { throw "Não foi possível criar o ambiente de compilação." }
    $ReinstalarDependencias = $true
}

if ($ReinstalarDependencias) {
    & $pythonAmbiente -m pip install --upgrade pip
    if ($LASTEXITCODE -ne 0) { throw "Falha ao atualizar o pip." }
    & $pythonAmbiente -m pip install -r (Join-Path $raiz "requirements-build.txt")
    if ($LASTEXITCODE -ne 0) { throw "Falha ao instalar as dependências." }
}

$carimboFonte = Get-Date -Format "yyyyMMdd_HHmmss"
$backupFonte = Confirmar-DentroDoProjeto (Join-Path $versoesFonte "antes_compilacao_$carimboFonte")
New-Item -ItemType Directory -Force -Path $backupFonte | Out-Null
foreach ($arquivo in @(
    "main.pyw", "app_paths.py", "database.py", "backups_automaticos.py", "importers.py", "regras_cobranca.py",
    "qml_backend.py", "whatsapp_chrome.py", "requirements.txt", "requirements-build.txt", "README.md",
    "LICENSE", ".gitignore", ".gitattributes",
    "AuxiliarCobrancas.spec", "compilar_executavel.ps1",
    "atualizar_executavel_automatico.ps1", "Atualizar executavel.cmd"
)) {
    $origem = Join-Path $raiz $arquivo
    if (Test-Path -LiteralPath $origem) { Copy-Item -LiteralPath $origem -Destination $backupFonte }
}
foreach ($pastaFonte in @("assets", "qml", "scripts", "tests", "docs", "extensao_whatsapp_chrome")) {
    $origem = Join-Path $raiz $pastaFonte
    if (Test-Path -LiteralPath $origem) { Copy-Item -LiteralPath $origem -Destination $backupFonte -Recurse }
}
$bancoDistribuicao = Join-Path $dados "crediario.db"
$bancoAtual = if (Test-Path -LiteralPath $bancoDistribuicao) { $bancoDistribuicao } else { Join-Path $raiz "crediario.db" }
if (Test-Path -LiteralPath $bancoAtual) {
    Criar-BackupBancoConsistente $bancoAtual (Join-Path $backupFonte "crediario.db")
}

New-Item -ItemType Directory -Force -Path $distribuicao, $dados, $versoes, $versoesFonte, $backupsBanco | Out-Null
foreach ($pasta in @("Inadimplentes", "Pagamentos")) {
    New-Item -ItemType Directory -Force -Path (Join-Path $dados $pasta) | Out-Null
}

$bancoOrigem = Join-Path $raiz "crediario.db"
$bancoDestino = Join-Path $dados "crediario.db"
if (-not (Test-Path -LiteralPath $bancoDestino) -and (Test-Path -LiteralPath $bancoOrigem)) {
    Copy-Item -LiteralPath $bancoOrigem -Destination $bancoDestino
}

$temporarioSeguro = Confirmar-DentroDoProjeto $temporario
if (Test-Path -LiteralPath $temporarioSeguro) {
    Remove-Item -LiteralPath $temporarioSeguro -Recurse -Force
}
New-Item -ItemType Directory -Force -Path $temporarioSeguro | Out-Null

& $pythonAmbiente -m PyInstaller --noconfirm --clean `
    --distpath $saidaPyInstaller --workpath $trabalhoPyInstaller `
    (Join-Path $raiz "AuxiliarCobrancas.spec")
if ($LASTEXITCODE -ne 0 -or -not (Test-Path -LiteralPath $programaGerado)) {
    throw "A compilação do executável falhou."
}

# O runtime Python distribuído no ambiente pode fazer o PyInstaller coletar
# bibliotecas ICU genéricas na raiz do pacote. Elas têm precedência sobre as
# dependências do Qt e impedem a importação de QtCore. A versão funcional
# anterior não utiliza esses arquivos; eles ficam preservados apenas na pasta
# temporária da compilação para facilitar diagnóstico e reversão.
$bibliotecasExcluidas = Confirmar-DentroDoProjeto (Join-Path $temporarioSeguro "bibliotecas-excluidas")
New-Item -ItemType Directory -Force -Path $bibliotecasExcluidas | Out-Null
foreach ($nomeBiblioteca in @("icudt78.dll", "icuuc.dll")) {
    $bibliotecaConflitante = Join-Path $programaGerado "_internal\$nomeBiblioteca"
    if (Test-Path -LiteralPath $bibliotecaConflitante) {
        Move-Item -LiteralPath $bibliotecaConflitante -Destination (Join-Path $bibliotecasExcluidas $nomeBiblioteca) -Force
    }
}

$executavelGerado = Join-Path $programaGerado "Auxiliar de Cobrancas.exe"
$dadosSmoke = Confirmar-DentroDoProjeto (Join-Path $temporarioSeguro "smoke-data")
$backupsSmoke = Confirmar-DentroDoProjeto (Join-Path $temporarioSeguro "smoke-backups")
New-Item -ItemType Directory -Force -Path $dadosSmoke, $backupsSmoke | Out-Null
$dadosAnteriores = $env:AUXILIAR_COBRANCAS_DADOS
$backupsAnteriores = $env:AUXILIAR_COBRANCAS_BACKUPS
$plataformaAnterior = $env:QT_QPA_PLATFORM
try {
    $env:AUXILIAR_COBRANCAS_DADOS = $dadosSmoke
    $env:AUXILIAR_COBRANCAS_BACKUPS = $backupsSmoke
    $env:QT_QPA_PLATFORM = "offscreen"
    $teste = Start-Process -FilePath $executavelGerado -ArgumentList "--smoke-test" -PassThru -WindowStyle Hidden
    if (-not $teste.WaitForExit(30000)) {
        Stop-Process -Id $teste.Id -Force
        throw "O executável compilado excedeu 30 segundos no teste de inicialização."
    }
    if ($teste.ExitCode -ne 0) {
        throw "O executável compilado não passou no teste de inicialização. Código: $($teste.ExitCode)"
    }
} finally {
    $env:AUXILIAR_COBRANCAS_DADOS = $dadosAnteriores
    $env:AUXILIAR_COBRANCAS_BACKUPS = $backupsAnteriores
    $env:QT_QPA_PLATFORM = $plataformaAnterior
}

if (Test-Path -LiteralPath $programa) {
    $carimbo = Get-Date -Format "yyyyMMdd_HHmmss"
    $backupPrograma = Confirmar-DentroDoProjeto (Join-Path $versoes "programa_$carimbo")
    Move-Item -LiteralPath $programa -Destination $backupPrograma
}
Move-Item -LiteralPath $programaGerado -Destination $programa

$atalhoLocal = Join-Path $distribuicao "Auxiliar de Cobrancas.lnk"
$atalhoProjeto = Join-Path $raiz "Abrir Auxiliar de Cobrancas.lnk"
$iconePublicado = Join-Path $programa "_internal\assets\app_icon.ico"
$shell = New-Object -ComObject WScript.Shell
foreach ($caminhoAtalho in @($atalhoLocal, $atalhoProjeto)) {
    $atalho = $shell.CreateShortcut($caminhoAtalho)
    $atalho.TargetPath = Join-Path $programa "Auxiliar de Cobrancas.exe"
    $atalho.WorkingDirectory = $programa
    $atalho.IconLocation = $iconePublicado
    $atalho.Description = "Auxiliar de Cobranças"
    $atalho.Save()
}

try {
    if (Test-Path -LiteralPath $temporarioSeguro) {
        Remove-Item -LiteralPath $temporarioSeguro -Recurse -Force
    }
} catch {
    Write-Warning "Não foi possível remover a pasta temporária de compilação: $temporarioSeguro"
}

Write-Host ""
Write-Host "Executável atualizado com sucesso:" -ForegroundColor Green
Write-Host (Join-Path $programa "Auxiliar de Cobrancas.exe")
Write-Host "Dados preservados em:"
Write-Host $dados
Write-Host "Atalho criado em:"
Write-Host $atalhoLocal
Write-Host $atalhoProjeto
Write-Host "Versão do código preservada em:"
Write-Host $backupFonte
