# Device screenshot + Windows OCR. Outputs text lines with word coordinates.
# Usage: .\tools\ocr_screen.ps1 -Serial 127.0.0.1:16416 [-Match 'text'] [-ShowAll]
param(
    [string]$Serial = '127.0.0.1:16416',
    [string]$Match = '',
    [switch]$ShowAll,
    [string]$OutPng = 'D:\systemCache\ocr_shot.png'
)

$ErrorActionPreference = 'Continue'

adb -s $Serial shell screencap -p /sdcard/_ocr.png 2>&1 | Out-Null
adb -s $Serial pull /sdcard/_ocr.png $OutPng 2>&1 | Out-Null
if (-not (Test-Path $OutPng)) { Write-Output 'screenshot failed'; exit 1 }

Add-Type -AssemblyName System.Runtime.WindowsRuntime
$asTaskGeneric = ([System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object {
    $_.Name -eq 'AsTask' -and $_.GetParameters().Count -eq 1 -and
    $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1'
})[0]

function Await($op, $type) {
    $t = $asTaskGeneric.MakeGenericMethod($type).Invoke($null, @($op))
    $t.Wait(-1) | Out-Null
    $t.Result
}

[Windows.Storage.StorageFile, Windows.Storage, ContentType = WindowsRuntime] | Out-Null
[Windows.Graphics.Imaging.BitmapDecoder, Windows.Graphics, ContentType = WindowsRuntime] | Out-Null
[Windows.Media.Ocr.OcrEngine, Windows.Foundation, ContentType = WindowsRuntime] | Out-Null

$file = Await ([Windows.Storage.StorageFile]::GetFileFromPathAsync($OutPng)) ([Windows.Storage.StorageFile])
$stream = Await ($file.OpenAsync([Windows.Storage.FileAccessMode]::Read)) ([Windows.Storage.Streams.IRandomAccessStream])
$decoder = Await ([Windows.Graphics.Imaging.BitmapDecoder]::CreateAsync($stream)) ([Windows.Graphics.Imaging.BitmapDecoder])
$bitmap = Await ($decoder.GetSoftwareBitmapAsync()) ([Windows.Graphics.Imaging.SoftwareBitmap])

Write-Output ("SIZE={0}x{1}" -f $bitmap.PixelWidth, $bitmap.PixelHeight)

$engine = [Windows.Media.Ocr.OcrEngine]::TryCreateFromUserProfileLanguages()
$result = Await ($engine.RecognizeAsync($bitmap)) ([Windows.Media.Ocr.OcrResult])

Write-Output ("LINES={0}" -f $result.Lines.Count)
Write-Output '---'

foreach ($line in $result.Lines) {
    $text = $line.Text
    if (-not $ShowAll -and $Match -and $text -notmatch $Match) { continue }
    Write-Output ('[' + $text + ']')
    $parts = foreach ($w in $line.Words) {
        '{0}@{1},{2}' -f $w.Text, [int]$w.BoundingRect.X, [int]$w.BoundingRect.Y
    }
    Write-Output ('  ' + ($parts -join ' '))
}
