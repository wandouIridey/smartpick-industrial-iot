param(
    [int]$Port = 8765,
    [ValidateSet(9600,19200)]
    [int]$Baud = 19200,
    [switch]$NoBrowser
)

$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $MyInvocation.MyCommand.Path
$app = Join-Path $root 'app'
$python = Get-Command python -ErrorAction Stop
Set-Location $app
$arguments = @('-B', '-X', 'utf8', 'server.py', '--port', $Port, '--baud', $Baud)
if (-not $NoBrowser) { $arguments += '--open' }
& $python.Source @arguments
