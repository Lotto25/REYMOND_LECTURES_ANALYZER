$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
[Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12

$projectPath = (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot '..')).Path
$runtimePath = Join-Path $projectPath '.runtime'
$readyPath = Join-Path $runtimePath 'gotowe.txt'

if (Test-Path -LiteralPath $readyPath) {
    exit 0
}
if (-not [Environment]::Is64BitOperatingSystem) {
    Write-Error 'Ta paczka wymaga systemu Windows x64.'
    exit 1
}
if (Test-Path -LiteralPath $runtimePath) {
    Write-Error 'Istnieje niekompletny folder .runtime. Zmien jego nazwe i uruchom instalator ponownie.'
    exit 1
}

$stagingName = '.runtime-setup-' + [Guid]::NewGuid().ToString('N')
$stagingPath = [IO.Path]::GetFullPath((Join-Path $projectPath $stagingName))
$stageRuntime = Join-Path $stagingPath 'runtime'

function Get-CheckedFile {
    param([string]$Address, [string]$Destination, [string]$Sha256)
    Invoke-WebRequest -UseBasicParsing -Uri $Address -OutFile $Destination
    $stream = [IO.File]::OpenRead($Destination)
    $hash = [Security.Cryptography.SHA256]::Create()
    try {
        $actual = [BitConverter]::ToString($hash.ComputeHash($stream)).Replace('-', '')
    } finally {
        $hash.Dispose()
        $stream.Dispose()
    }
    if ($actual -ne $Sha256) {
        throw "Pobrany plik nie przeszedl kontroli SHA-256: $([IO.Path]::GetFileName($Destination))."
    }
}

try {
    New-Item -ItemType Directory -Path $stageRuntime -Force | Out-Null
    $pythonZip = Join-Path $stagingPath 'python.zip'
    $pipWheel = Join-Path $stagingPath 'pip-25.3-py3-none-any.whl'
    $modelDir = Join-Path $stageRuntime 'tessdata'
    $model = Join-Path $modelDir 'pol.traineddata'
    $packages = Join-Path $stageRuntime 'Lib/site-packages'

    Write-Host '[1/4] Pobieranie prywatnego srodowiska Python 3.13 x64...'
    $pythonSource = 'https://www.python.org/ftp/python/3.13.17/python-3.13.17-embed-amd64.zip'
    Get-CheckedFile $pythonSource $pythonZip '9E35319BFFEDAB8B36AD44D8F377CB4F1733BCEC257A0B6D04D94F01486DDB38'
    Add-Type -AssemblyName System.IO.Compression.FileSystem
    [IO.Compression.ZipFile]::ExtractToDirectory($pythonZip, $stageRuntime)
    New-Item -ItemType Directory -Path $packages,$modelDir -Force | Out-Null
    Set-Content -LiteralPath (Join-Path $stageRuntime 'python313._pth') -Encoding Ascii -Value @(
        'python313.zip', '.', 'Lib/site-packages', '..'
    )

    Write-Host '[2/4] Instalacja bibliotek w katalogu aplikacji...'
    $pipSource = 'https://files.pythonhosted.org/packages/44/3c/d717024885424591d5376220b5e836c2d5293ce2011523c9de23ff7bf068/pip-25.3-py3-none-any.whl'
    Get-CheckedFile $pipSource $pipWheel '9655943313A94722B7774661C21049070F6BBB0A1516BF02F7C8D5D9201514CD'
    $stagePython = Join-Path $stageRuntime 'python.exe'
    $launchPip = "import runpy, sys; sys.path.insert(0, sys.argv.pop(1)); runpy.run_module('pip', run_name='__main__')"
    $pipArgs = @(
        '--isolated', '--disable-pip-version-check', 'install',
        '--no-compile', '--only-binary=:all:', '--target', $packages,
        '--requirement', (Join-Path $projectPath 'requirements.txt')
    )
    & $stagePython -B -c $launchPip $pipWheel @pipArgs
    if ($LASTEXITCODE -ne 0) { throw 'Nie udalo sie zainstalowac bibliotek Pythona.' }

    Write-Host '[3/4] Pobieranie polskiego modelu OCR...'
    $ocrSource = 'https://raw.githubusercontent.com/tesseract-ocr/tessdata_fast/87416418657359cb625c412a48b6e1d6d41c29bd/pol.traineddata'
    Get-CheckedFile $ocrSource $model 'C4476CDBC0E33D898D32345122B7BE1CBF85ACE15F920F06C7714756E1EF79B2'

    Write-Host '[4/4] Sprawdzanie bibliotek i modelu OCR...'
    $check = "import pymupdf, PIL.Image, sys, tesserocr; engine = tesserocr.PyTessBaseAPI(path=sys.argv[1], lang='pol'); engine.End()"
    & $stagePython -B -c $check $modelDir
    if ($LASTEXITCODE -ne 0) { throw 'Test lokalnego srodowiska OCR nie przeszedl.' }

    Set-Content -LiteralPath (Join-Path $stageRuntime 'gotowe.txt') -Value 'Python 3.13.17, Windows x64' -Encoding Ascii
    Move-Item -LiteralPath $stageRuntime -Destination $runtimePath
    Write-Host 'Instalacja zakonczona.'
} catch {
    [Console]::Error.WriteLine($_.Exception.Message)
    exit 1
} finally {
    $stagingParent = [IO.Path]::GetDirectoryName($stagingPath)
    if ($stagingParent -eq $projectPath -and [IO.Path]::GetFileName($stagingPath) -eq $stagingName -and
        (Test-Path -LiteralPath $stagingPath)) {
        try {
            [IO.Directory]::Delete($stagingPath, $true)
        } catch {
            Write-Warning "Pozostawiono katalog tymczasowy instalacji: $stagingPath"
        }
    }
}
