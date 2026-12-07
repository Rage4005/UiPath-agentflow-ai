<#
.SYNOPSIS
Independent read-only PowerShell diagnostic for UiPath Automation Cloud OAuth 2.0
client_credentials authentication.

.DESCRIPTION
- Reads backend/.env directly without using the Python OAuth provider or HTTPX.
- Preserves special characters ($, %, ), *, etc.) literally.
- Sends a single POST request to https://cloud.uipath.com/armanlcvekqd/identity_/connect/token.
- Prints only HTTP status and sanitized OAuth status/error fields.
- Never prints credentials, access tokens, or authorization headers.
- Does not modify .env or execute any UiPath jobs.
#>

$ErrorActionPreference = 'Stop'

function Read-DotEnvValue {
    param(
        [string[]]$Lines,
        [string]$Key
    )

    foreach ($rawLine in $Lines) {
        $line = $rawLine.Trim()
        if ([string]::IsNullOrWhiteSpace($line) -or $line.StartsWith('#')) {
            continue
        }
        $eqIndex = $line.IndexOf('=')
        if ($eqIndex -lt 1) {
            continue
        }
        $name = $line.Substring(0, $eqIndex).Trim()
        if ($name -ne $Key) {
            continue
        }
        $val = $line.Substring($eqIndex + 1).Trim()
        if ($val.Length -ge 2) {
            $first = $val.Substring(0, 1)
            $last = $val.Substring($val.Length - 1, 1)
            if (($first -eq "'" -and $last -eq "'") -or ($first -eq '"' -and $last -eq '"')) {
                $val = $val.Substring(1, $val.Length - 2)
            }
        }
        return $val
    }
    return ''
}

$envPath = Join-Path (Split-Path $PSScriptRoot -Parent) '.env'
if (-not (Test-Path -LiteralPath $envPath)) {
    Write-Error "Environment file not found at: $envPath"
    exit 1
}

$envLines = [System.IO.File]::ReadAllLines($envPath, [System.Text.Encoding]::UTF8)

$clientId = Read-DotEnvValue -Lines $envLines -Key 'UIPATH_CLIENT_ID'
$clientSecret = Read-DotEnvValue -Lines $envLines -Key 'UIPATH_CLIENT_SECRET'
$scope = Read-DotEnvValue -Lines $envLines -Key 'UIPATH_SCOPE'

if ([string]::IsNullOrWhiteSpace($clientId) -or [string]::IsNullOrWhiteSpace($clientSecret)) {
    Write-Error 'Missing UIPATH_CLIENT_ID or UIPATH_CLIENT_SECRET in backend/.env.'
    exit 1
}

if ([string]::IsNullOrWhiteSpace($scope)) {
    $scope = 'OR.Execution OR.Jobs'
}

$tokenUrl = 'https://cloud.uipath.com/armanlcvekqd/identity_/connect/token'

$formPairs = @(
    "grant_type=$([System.Uri]::EscapeDataString('client_credentials'))",
    "client_id=$([System.Uri]::EscapeDataString($clientId))",
    "client_secret=$([System.Uri]::EscapeDataString($clientSecret))",
    "scope=$([System.Uri]::EscapeDataString($scope))"
)
$encodedBody = $formPairs -join '&'

try {
    [Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
} catch {
    # Ignore on platforms where SecurityProtocol is managed automatically
}

try {
    $response = Invoke-WebRequest `
        -Uri $tokenUrl `
        -Method Post `
        -ContentType 'application/x-www-form-urlencoded' `
        -Body $encodedBody `
        -TimeoutSec 15 `
        -UseBasicParsing

    Write-Output "HTTP Status: $([int]$response.StatusCode)"
    try {
        $json = $response.Content | ConvertFrom-Json
        $sanitized = [ordered]@{
            access_token_received = [bool]($null -ne $json.access_token -and $json.access_token.Length -gt 0)
            token_type            = $json.token_type
            expires_in            = $json.expires_in
            scope                 = $json.scope
        }
        Write-Output ("Sanitized OAuth Response: " + ($sanitized | ConvertTo-Json -Compress))
    } catch {
        Write-Output 'Sanitized OAuth Response: Token endpoint returned non-JSON success body.'
    }
} catch {
    $statusCode = $null
    $rawErrorBody = ''

    if ($_.Exception.Response) {
        $resp = $_.Exception.Response
        try {
            $statusCode = [int]$resp.StatusCode
        } catch {
            $statusCode = $resp.StatusCode
        }

        try {
            $stream = $resp.GetResponseStream()
            if ($stream) {
                $reader = New-Object System.IO.StreamReader($stream)
                $rawErrorBody = $reader.ReadToEnd()
                $reader.Dispose()
            }
        } catch {
            $rawErrorBody = ''
        }
    } elseif ($_.ErrorDetails -and $_.ErrorDetails.Message) {
        $rawErrorBody = $_.ErrorDetails.Message
    }

    if ($statusCode) {
        Write-Output "HTTP Status: $statusCode"
    } else {
        Write-Output "HTTP Status: Request failed ($($_.Exception.Message))"
    }

    if (-not [string]::IsNullOrWhiteSpace($rawErrorBody)) {
        try {
            $errJson = $rawErrorBody | ConvertFrom-Json
            $sanitizedErr = [ordered]@{}
            if ($errJson.error) { $sanitizedErr['error'] = $errJson.error }
            if ($errJson.error_description) { $sanitizedErr['error_description'] = $errJson.error_description }
            if ($sanitizedErr.Count -gt 0) {
                Write-Output ("Sanitized OAuth Error: " + ($sanitizedErr | ConvertTo-Json -Compress))
            } else {
                Write-Output 'Sanitized OAuth Error: Non-standard JSON error response received.'
            }
        } catch {
            Write-Output 'Sanitized OAuth Error: Non-JSON error response received.'
        }
    }
    exit 1
}
