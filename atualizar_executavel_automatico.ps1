param(
    [switch]$Forcar,
    [switch]$ReinstalarDependencias,
    [switch]$RegistrarEstadoAtual
)

$ErrorActionPreference = "Stop"
$raiz = [System.IO.Path]::GetFullPath($PSScriptRoot)
$python = Join-Path $raiz ".venv-build\Scripts\python.exe"
$compilador = Join-Path $raiz "compilar_executavel.ps1"
$distribuicao = Join-Path $raiz "Sistema Auxiliar de Cobrancas"
$programa = Join-Path $distribuicao "programa"
$estado = Join-Path $distribuicao "estado_compilacao.json"

function Obter-ArquivosFonte {
    $arquivosRaiz = @(
        "main.pyw", "app_paths.py", "database.py", "backups_automaticos.py", "importers.py",
        "regras_cobranca.py", "qml_backend.py", "whatsapp_chrome.py", "requirements.txt", "requirements-build.txt",
        "LICENSE", "AuxiliarCobrancas.spec", "compilar_executavel.ps1",
        "atualizar_executavel_automatico.ps1"
    )
    $resultado = foreach ($nome in $arquivosRaiz) {
        $caminho = Join-Path $raiz $nome
        if (Test-Path -LiteralPath $caminho) { Get-Item -LiteralPath $caminho }
    }
    foreach ($pasta in @("assets", "qml", "scripts", "tests", "extensao_whatsapp_chrome")) {
        $caminho = Join-Path $raiz $pasta
        if (Test-Path -LiteralPath $caminho) {
            $resultado += Get-ChildItem -LiteralPath $caminho -File -Recurse | Where-Object {
                $_.Extension -in @(".py", ".qml", ".ico", ".js", ".json", ".html") -and
                $_.FullName -notmatch '[\\/]__pycache__[\\/]'
            }
        }
    }
    return $resultado | Sort-Object FullName
}

function Obter-AssinaturaFonte {
    $linhas = foreach ($arquivo in Obter-ArquivosFonte) {
        $relativo = $arquivo.FullName.Substring($raiz.Length).TrimStart("\", "/").Replace("\", "/")
        $hash = (Get-FileHash -Algorithm SHA256 -LiteralPath $arquivo.FullName).Hash
        "$relativo|$hash"
    }
    $texto = [string]::Join("`n", $linhas)
    $bytes = [System.Text.Encoding]::UTF8.GetBytes($texto)
    $sha = [System.Security.Cryptography.SHA256]::Create()
    try {
        return ([BitConverter]::ToString($sha.ComputeHash($bytes))).Replace("-", "")
    } finally {
        $sha.Dispose()
    }
}

function Confirmar-ParidadeQml {
    $qmlFonte = Join-Path $raiz "qml"
    $qmlPublicado = Join-Path $programa "_internal\qml"
    if (-not (Test-Path -LiteralPath $qmlPublicado)) {
        throw "A pasta QML não foi encontrada no programa publicado."
    }
    foreach ($arquivo in Get-ChildItem -LiteralPath $qmlFonte -File -Recurse) {
        $relativo = $arquivo.FullName.Substring($qmlFonte.Length).TrimStart("\", "/")
        $publicado = Join-Path $qmlPublicado $relativo
        if (-not (Test-Path -LiteralPath $publicado)) {
            throw "Arquivo QML ausente no programa publicado: $relativo"
        }
        $hashFonte = (Get-FileHash -Algorithm SHA256 -LiteralPath $arquivo.FullName).Hash
        $hashPublicado = (Get-FileHash -Algorithm SHA256 -LiteralPath $publicado).Hash
        if ($hashFonte -ne $hashPublicado) {
            throw "Arquivo QML divergente no programa publicado: $relativo"
        }
    }
}

function Salvar-Estado([string]$Assinatura) {
    New-Item -ItemType Directory -Force -Path $distribuicao | Out-Null
    @{
        assinatura = $Assinatura
        compilado_em = (Get-Date).ToString("o")
    } | ConvertTo-Json | Set-Content -LiteralPath $estado -Encoding UTF8
}

$assinaturaAtual = Obter-AssinaturaFonte

if ($RegistrarEstadoAtual) {
    Confirmar-ParidadeQml
    Salvar-Estado $assinaturaAtual
    Write-Host "Estado da versão publicada registrado com sucesso." -ForegroundColor Green
    exit 0
}

$assinaturaAnterior = ""
if (Test-Path -LiteralPath $estado) {
    try {
        $assinaturaAnterior = (Get-Content -Raw -LiteralPath $estado | ConvertFrom-Json).assinatura
    } catch {
        Write-Warning "O registro da compilação anterior está inválido e será recriado."
    }
}

if (-not $Forcar -and $assinaturaAnterior -eq $assinaturaAtual) {
    Write-Host "O executável já corresponde ao código-fonte atual." -ForegroundColor Green
    exit 0
}

if (-not (Test-Path -LiteralPath $python)) {
    throw "O ambiente de compilação não foi encontrado. Execute a atualização forçada com preparação de dependências."
}

Write-Host "Alterações no código-fonte detectadas." -ForegroundColor Cyan
Write-Host "Executando testes antes de atualizar o programa..."
$plataformaAnterior = $env:QT_QPA_PLATFORM
$dadosAnteriores = $env:AUXILIAR_COBRANCAS_DADOS
$backupsAnteriores = $env:AUXILIAR_COBRANCAS_BACKUPS
$temporarioTestes = Join-Path $raiz ".test-tmp\atualizador-auto"
New-Item -ItemType Directory -Force -Path (Join-Path $temporarioTestes "dados"), (Join-Path $temporarioTestes "backups") | Out-Null
try {
    $env:QT_QPA_PLATFORM = "offscreen"
    $env:AUXILIAR_COBRANCAS_DADOS = Join-Path $temporarioTestes "dados"
    $env:AUXILIAR_COBRANCAS_BACKUPS = Join-Path $temporarioTestes "backups"
    & $python -m unittest discover -s (Join-Path $raiz "tests") -v
    if ($LASTEXITCODE -ne 0) {
        throw "Os testes falharam. O executável instalado não foi alterado."
    }
} finally {
    $env:QT_QPA_PLATFORM = $plataformaAnterior
    $env:AUXILIAR_COBRANCAS_DADOS = $dadosAnteriores
    $env:AUXILIAR_COBRANCAS_BACKUPS = $backupsAnteriores
    if (Test-Path -LiteralPath $temporarioTestes) {
        Remove-Item -LiteralPath $temporarioTestes -Recurse -Force -ErrorAction SilentlyContinue
    }
}

$argumentos = @("-NoProfile", "-ExecutionPolicy", "Bypass", "-File", $compilador)
if ($ReinstalarDependencias) { $argumentos += "-ReinstalarDependencias" }
& powershell.exe @argumentos
if ($LASTEXITCODE -ne 0) {
    throw "A compilação falhou. O executável anterior foi preservado."
}

Confirmar-ParidadeQml
Salvar-Estado (Obter-AssinaturaFonte)
Write-Host ""
Write-Host "Atualização automática concluída e validada." -ForegroundColor Green
