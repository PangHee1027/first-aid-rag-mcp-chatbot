<#
.SYNOPSIS
Windows 한글 경로(응급처치_챗봇)에서 Flutter Android AOT(gen_snapshot.exe) 경로 오류를 우회해
APK 빌드 또는 무선 디버깅 실기기 실행을 한 번에 수행하는 도우미 스크립트.

.EXAMPLE
# 1) Release APK 빌드 (기본 PC Wi-Fi IP 자동 감지)
.\scripts\run_android_wireless.ps1 -Mode apk

# 2) 무선 디버깅 연결된 핸드폰에 바로 설치·실행
adb connect <폰IP>:<포트>
.\scripts\run_android_wireless.ps1 -Mode run
#>
param(
    [ValidateSet("apk", "run")]
    [string]$Mode = "apk",
    [string]$AppDir = "mobile",
    [string]$ApiBaseUrl = "",
    [string]$DeviceId = "",
    [string]$DriveLetter = "X:"
)

$ErrorActionPreference = "Stop"
$ProjectRoot = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path

if (-not $ApiBaseUrl) {
    $wifiIp = (Get-NetIPAddress -AddressFamily IPv4 |
        Where-Object { $_.InterfaceAlias -notmatch "Loopback|vEthernet|WSL" -and $_.IPAddress -notlike "169.254.*" } |
        Select-Object -First 1 -ExpandProperty IPAddress)
    if ($wifiIp) {
        $ApiBaseUrl = "http://${wifiIp}:8000"
    } else {
        $ApiBaseUrl = "http://10.0.2.2:8000"
    }
}

Write-Host ">>> ASCII 가상 드라이브($DriveLetter) 매핑: $ProjectRoot" -ForegroundColor Cyan
Write-Host ">>> FastAPI API_BASE_URL = $ApiBaseUrl" -ForegroundColor Cyan

subst $DriveLetter $ProjectRoot
try {
    Push-Location "$DriveLetter\$AppDir"
    if ($Mode -eq "apk") {
        flutter build apk --release --dart-define="API_BASE_URL=$ApiBaseUrl"
    } else {
        if ($DeviceId) {
            flutter run -d $DeviceId --dart-define="API_BASE_URL=$ApiBaseUrl"
        } else {
            flutter run --dart-define="API_BASE_URL=$ApiBaseUrl"
        }
    }
    $exitCode = $LASTEXITCODE
    Pop-Location
} finally {
    subst $DriveLetter /D | Out-Null
}

exit $exitCode
