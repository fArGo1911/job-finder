# Source: https://github.com/AlJohri/docx2pdf/blob/main/docx2pdf/__init__.py @ aef5cec1d93da629a3727df7d9955804213b7062 (read 18 Nov 2026)
# Licence: MIT
# Copyright: Copyright (c) 2020 Al Johri
# Changed: windows() translated from Python/pywin32 to PowerShell COM; opens read-only with no dialogs; records the id of a Word it started itself (never one the user already had open) in a file so a hung Word can be killed by that exact id; Quit runs only for a Word it started
"""The Word half of docx2pdf's windows() function, as a PowerShell script that jf/cv/pdf.py runs with a timeout.

docx2pdf's own pattern: Dispatch Word.Application, Documents.Open(file), SaveAs(pdf, FileFormat=17 = wdFormatPDF), Close(0), Quit.
It has no timeout and no way to stop a Word that hangs (docx2pdf issues #47 and #111); jf/cv/pdf.py supplies both.

MIT License

Copyright (c) 2020 Al Johri

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE."""

# A Word the user already had open is never quit or killed: only process ids that appeared after we started are written to the file.
# Arguments come in as parameters (never spliced into the text), so a file name cannot change the script.
POWERSHELL = r"""
param([string]$In, [string]$Out, [string]$PidFile)
$ErrorActionPreference = 'Stop'
$wdFormatPDF = 17
$word = $null
$doc = $null
$ours = $false
$before = @(Get-Process -Name WINWORD -ErrorAction SilentlyContinue | ForEach-Object { $_.Id })
try {
    $word = New-Object -ComObject Word.Application
    $started = @(Get-Process -Name WINWORD -ErrorAction SilentlyContinue | Where-Object { $before -notcontains $_.Id } | ForEach-Object { $_.Id })
    if ($started.Count -gt 0) {
        $ours = $true
        Set-Content -LiteralPath $PidFile -Value ($started -join ',') -Encoding ascii
    }
    if ($ours) {
        $word.Visible = $false
        $word.DisplayAlerts = 0
    }
    $doc = $word.Documents.Open($In, $false, $true, $false)
    $doc.SaveAs([ref]$Out, [ref]$wdFormatPDF)
    $pages = $doc.ComputeStatistics(2)
    Write-Output "PAGES $pages"
} finally {
    if ($doc -ne $null) { try { $doc.Close(0) } catch { } }
    if ($ours -and $word -ne $null) { try { $word.Quit() } catch { } }
}
"""
