# OCR do próprio Windows (Windows.Media.Ocr, pt-BR) para as listas de vacância que vêm sem texto (ex.: DF).
# Uso: powershell -NoProfile -ExecutionPolicy Bypass -File ocr_windows.ps1 pagina1.png pagina2.png ...
# Escreve uma palavra por linha: página, x, y, largura, altura e texto (separados por tabulação).
# No Linux o rgv.py usa o tesseract, que dá o mesmo tipo de saída.
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
Add-Type -AssemblyName System.Runtime.WindowsRuntime
$asTask = ([System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object {
    $_.Name -eq 'AsTask' -and $_.GetParameters().Count -eq 1 -and $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1' })[0]
function Aguardar($operacao, $tipo) {
    $t = $asTask.MakeGenericMethod($tipo).Invoke($null, @($operacao))
    $t.Wait(-1) | Out-Null
    $t.Result
}
$null = [Windows.Storage.StorageFile, Windows.Storage, ContentType = WindowsRuntime]
$null = [Windows.Media.Ocr.OcrEngine, Windows.Foundation, ContentType = WindowsRuntime]
$null = [Windows.Graphics.Imaging.BitmapDecoder, Windows.Graphics, ContentType = WindowsRuntime]
$null = [Windows.Globalization.Language, Windows.Foundation, ContentType = WindowsRuntime]
$motor = [Windows.Media.Ocr.OcrEngine]::TryCreateFromLanguage([Windows.Globalization.Language]::new('pt-BR'))
$pagina = 0
foreach ($caminho in $args) {
    $pagina++
    $arquivo = Aguardar ([Windows.Storage.StorageFile]::GetFileFromPathAsync((Resolve-Path $caminho).Path)) ([Windows.Storage.StorageFile])
    $fluxo = Aguardar ($arquivo.OpenAsync([Windows.Storage.FileAccessMode]::Read)) ([Windows.Storage.Streams.IRandomAccessStream])
    $decodificador = Aguardar ([Windows.Graphics.Imaging.BitmapDecoder]::CreateAsync($fluxo)) ([Windows.Graphics.Imaging.BitmapDecoder])
    $imagem = Aguardar ($decodificador.GetSoftwareBitmapAsync()) ([Windows.Graphics.Imaging.SoftwareBitmap])
    $resultado = Aguardar ($motor.RecognizeAsync($imagem)) ([Windows.Media.Ocr.OcrResult])
    foreach ($linha in $resultado.Lines) {
        foreach ($p in $linha.Words) {
            $r = $p.BoundingRect
            "{0}`t{1:0}`t{2:0}`t{3:0}`t{4:0}`t{5}" -f $pagina, $r.X, $r.Y, $r.Width, $r.Height, $p.Text
        }
    }
    $fluxo.Dispose()
}
