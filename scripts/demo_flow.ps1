# End-to-end demo of the DocTrace v1 -> v2 + staleness flow (Windows PowerShell).
#
# Prereq: server running on :8000 in another terminal:
#     python -m uvicorn app.main:app --reload --port 8000
# Then, from the repo root:
#     .\scripts\demo_flow.ps1

$ErrorActionPreference = "Stop"

if ($PSVersionTable.PSVersion.Major -lt 7) {
    Write-Host "This script needs PowerShell 7+ (for multipart -Form uploads)." -ForegroundColor Yellow
    Write-Host "Install it once with:  winget install Microsoft.PowerShell"
    Write-Host "Then run:              pwsh .\scripts\demo_flow.ps1"
    Write-Host "Alternative: use the clickable API at http://localhost:8000/docs"
    exit 1
}

$BASE = if ($env:BASE) { $env:BASE } else { "http://localhost:8000/api/v1" }

function Header($t) { Write-Host "`n== $t ==" -ForegroundColor Cyan }

Header "1. Create document"
$doc = Invoke-RestMethod -Method Post -Uri "$BASE/documents" `
    -ContentType "application/json" -Body '{"name":"CT-200 Manual"}'
Write-Host "document_id=$($doc.id)"

Header "2. Ingest v1"
$v1resp = Invoke-RestMethod -Method Post -Uri "$BASE/documents/$($doc.id)/versions" `
    -Form @{ file = Get-Item "data\ct200_manual.pdf"; label = "v1" }
$V1 = $v1resp.version.id
Write-Host "version1_id=$V1  title='$($v1resp.version.title.Substring(0,44))...'"

Header "3. Top-level sections (v1)"
(Invoke-RestMethod -Uri "$BASE/documents/$($doc.id)/sections") | ForEach-Object {
    "{0,5}  {1}" -f ($_.label ?? "-"), $_.text.Substring(0, [Math]::Min(48, $_.text.Length))
}

Header "4. Pick Section 4 nodes and create a version-pinned selection"
$nodes = (Invoke-RestMethod -Uri "$BASE/versions/$V1/nodes?size=100").items
$selIds = @($nodes | Where-Object {
        $_.meta.section_path -like "*4 Alarms*" -and $_.node_type -in @("paragraph", "table")
    } | Select-Object -ExpandProperty id)
Write-Host "selection nodes: $($selIds.Count)"
$selBody = @{ name = "safety-behaviour"; version_id = $V1; node_ids = $selIds } | ConvertTo-Json
$sel = Invoke-RestMethod -Method Post -Uri "$BASE/selections" `
    -ContentType "application/json" -Body $selBody
Write-Host "selection_id=$($sel.id)"

Header "5. Generate QA test cases (LLM)"
$gen = Invoke-RestMethod -Method Post -Uri "$BASE/selections/$($sel.id)/generations" `
    -ContentType "application/json" -Body '{}'
Write-Host "produced: $($gen.produced_cases)  reused: $($gen.reused)"
$gen.test_cases | ForEach-Object { "   $($_.external_key) [$($_.case_type)] $($_.title.Substring(0,[Math]::Min(52,$_.title.Length)))" }

Header "6. Duplicate submission (policy: reuse, no new tokens)"
$again = Invoke-RestMethod -Method Post -Uri "$BASE/selections/$($sel.id)/generations" `
    -ContentType "application/json" -Body '{}'
Write-Host "reused: $($again.reused)"

Header "7. Ingest v2 (re-versioning) -> diff + reconciliation"
$v2resp = Invoke-RestMethod -Method Post -Uri "$BASE/documents/$($doc.id)/versions" `
    -Form @{ file = Get-Item "data\ct200_manual_v2.pdf"; label = "v2" }
Write-Host "diff_summary:   $($v2resp.diff_summary | ConvertTo-Json -Compress)"
Write-Host "reconciliation: $($v2resp.reconciliation | ConvertTo-Json -Compress)"

Header "8. Retrieval: are the generated cases still valid?"
$cases = (Invoke-RestMethod -Uri "$BASE/test-cases?selection_id=$($sel.id)").items
$cases | ForEach-Object {
    $reason = if ($_.stale_reason) { $_.stale_reason.Substring(0, [Math]::Min(58, $_.stale_reason.Length)) } else { "-" }
    "   $($_.external_key) status=$($_.status) :: $reason"
}

Header "9. Authoritative staleness verdict (first case)"
$one = Invoke-RestMethod -Uri "$BASE/test-cases/$($cases[0].id)"
Write-Host "verdict: $($one.staleness.verdict) | checked vs v$($one.staleness.checked_against_version_number)"
$one.staleness.source_nodes | ForEach-Object {
    "    node $($_.node_id.Substring(0,8)) $($_.status) sim=$($_.min_similarity) ($($_.severity))"
}

Header "10. Selection still resolves to EXACT original v1 text"
$resolved = Invoke-RestMethod -Uri "$BASE/selections/$($sel.id)?resolve=true"
$tableText = ($resolved.items | Where-Object node_type -eq "table")[0].text
Write-Host "pinned table has E5: $($tableText.Contains('E5')) | has v2-only E6: $($tableText.Contains('E6'))"

Header "11. Node change history (the 4.2 error table)"
$tbl = ($nodes | Where-Object { $_.node_type -eq "table" -and $_.meta.section_path -like "*4.2*" })[0]
$nc = Invoke-RestMethod -Uri "$BASE/nodes/$($tbl.id)/changes"
Write-Host "status_vs_latest: $($nc.status_vs_latest)  changed: $($nc.changed)  sim: $($nc.min_similarity)"

Write-Host "`nDemo complete." -ForegroundColor Green
