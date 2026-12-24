# 每日查詢健保署「最新版藥品給付規定內容(分章節)」，下載 ODT 並推上 GitHub。
# 由 setup.bat 登錄的工作排程執行；也可以手動執行。
param([string]$Base = "https://www.nhi.gov.tw", [switch]$NoPush)
$ErrorActionPreference = "Stop"
$ProgressPreference = "SilentlyContinue"
[Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
$root = Split-Path -Parent $PSScriptRoot
$src = Join-Path $root "source"
$log = Join-Path $root "update.log"
$ua = "nhi-drug-rules-updater/1.0 (personal daily check; +https://github.com/cxrfile39-cell/-nhi-drug-rules)"
$utf8 = New-Object System.Text.UTF8Encoding($false)
function Log($m) { $l = "{0:yyyy-MM-dd HH:mm:ss} {1}" -f (Get-Date), $m; Write-Host $l; [IO.File]::AppendAllText($log, $l + "`r`n", $utf8) }
function RunGit { $ErrorActionPreference = "Continue"; $o = & git -C $root @args 2>&1 | Out-String; if ($LASTEXITCODE) { throw "git $($args[0]) 失敗：$o" }; $o }

try {
    if (-not $NoPush) { RunGit pull --rebase --autostash | Out-Null }
    $tmp = Join-Path ([IO.Path]::GetTempPath()) ("nhi-" + [guid]::NewGuid()); New-Item -ItemType Directory $tmp | Out-Null
    $page = Join-Path $tmp "page.html"
    Invoke-WebRequest "$Base/ch/cp-7593-ad2a9-3397-1.html" -OutFile $page -UserAgent $ua -UseBasicParsing -TimeoutSec 60
    $html = [IO.File]::ReadAllText($page, [Text.Encoding]::UTF8)
    if ($html -match "_cf_chl_opt") { throw "健保署網站要求人機驗證，本次停止（不繞過）。請改用 README 的手動上傳方式。" }

    # 依序找每個 odt 連結；它前面最後出現的「通則／第X節 …」就是章節名稱
    $num = @{}; $i = 0; foreach ($c in "一 二 三 四 五 六 七 八 九 十 十一 十二 十三 十四 十五".Split(" ")) { $i++; $num[$c] = $i }
    $files = @(); $seen = @{}; $pos = 0
    foreach ($m in [regex]::Matches($html, 'href="([^"]*?/dl-[^"]+?\.odt)"')) {
        $seg = $html.Substring($pos, $m.Index - $pos); $pos = $m.Index + $m.Length
        $t = [regex]::Matches($seg, '(?:藥品給付規定)?(通則|第([一二三四五六七八九十]+)節)[^<>"]*')
        if ($t.Count -eq 0) { continue }
        $x = $t[$t.Count - 1]
        $ch = if ($x.Groups[2].Success) { $num[$x.Groups[2].Value] } else { 0 }
        if ($null -eq $ch -or $seen[$ch]) { continue }
        $seen[$ch] = $true
        $title = ($x.Value -replace '\.(odt|docx?|pdf).*$', '').Trim()
        $upd = if ($title -match '(\d{3})\.(\d{1,2})\.(\d{1,2})') { "{0}/{1:00}/{2:00}" -f $Matches[1], [int]$Matches[2], [int]$Matches[3] } else { "" }
        $u = $m.Groups[1].Value; if ($u -notmatch '^https?:') { $u = $Base + $(if ($u.StartsWith("/")) { $u } else { "/ch/$u" }) }
        if (([Uri]$u).Host -ne ([Uri]$Base).Host) { continue }
        $files += [pscustomobject]@{ chapter = $ch; title = $title; updated = $upd; url = $u; file = ("{0:00}.odt" -f $ch) }
    }
    if ($files.Count -ne 16) { throw "只找到 $($files.Count) 個章節（應為 16），網頁結構可能改了，本次不更新。" }

    foreach ($f in $files) {
        $o = Join-Path $tmp $f.file
        Invoke-WebRequest $f.url -OutFile $o -UserAgent $ua -UseBasicParsing -TimeoutSec 120
        $b = [IO.File]::ReadAllBytes($o)
        if ($b.Length -lt 1000 -or $b[0] -ne 0x50 -or $b[1] -ne 0x4B) { throw "$($f.title) 下載內容不是 ODT，本次不更新。" }
        Start-Sleep -Milliseconds 800
    }
    New-Item -ItemType Directory $src -Force | Out-Null
    foreach ($f in $files) { Copy-Item (Join-Path $tmp $f.file) (Join-Path $src $f.file) -Force }
    $now = [DateTimeOffset]::UtcNow.ToOffset([TimeSpan]::FromHours(8)).ToString("yyyy-MM-ddTHH:mmzzz")
    [IO.File]::WriteAllText((Join-Path $src "index.json"), ([pscustomobject]@{ checkedAt = $now; files = $files } | ConvertTo-Json -Depth 4), $utf8)
    Remove-Item $tmp -Recurse -Force
    if (-not $NoPush) {
        RunGit add source | Out-Null
        RunGit "-c" "user.name=nhi-updater" "-c" "user.email=nhi-updater@users.noreply.github.com" "-c" commit.gpgsign=false commit "-m" "每日查詢 $($now.Substring(0,10))" | Out-Null
        RunGit push | Out-Null
    }
    Log "完成：16 章已查核"
} catch { Log "失敗：$($_.Exception.Message)"; exit 1 }
