Add-Type -AssemblyName System.Drawing
function New-BroVmsArtwork([int]$size){
    $bmp=[Drawing.Bitmap]::new($size,$size)
    $g=[Drawing.Graphics]::FromImage($bmp)
    $g.SmoothingMode='AntiAlias'
    $g.ScaleTransform($size/256.0,$size/256.0)
    $g.Clear([Drawing.Color]::Transparent)
    $dark=[Drawing.SolidBrush]::new([Drawing.Color]::FromArgb(11,24,41))
    $mint=[Drawing.SolidBrush]::new([Drawing.Color]::FromArgb(78,229,201))
    $g.FillEllipse($dark,3,3,250,250)
    $g.FillEllipse($mint,32,32,192,192)
    $g.FillEllipse($dark,49,49,158,158)
    $g.FillEllipse($mint,80,80,96,96)
    $g.FillEllipse($dark,99,99,58,58)
    $g.FillEllipse([Drawing.Brushes]::White,140,86,22,22)
    $g.Dispose();$dark.Dispose();$mint.Dispose()
    return $bmp
}
$dir=Join-Path $PSScriptRoot '..\build'
$sizes=16,24,32,48,64,128,256
$bytes=@()
foreach($n in $sizes){
    $bitmap=New-BroVmsArtwork $n
    $ms=[IO.MemoryStream]::new()
    $bitmap.Save($ms,[Drawing.Imaging.ImageFormat]::Png)
    $bytes+=,($ms.ToArray())
    $bitmap.Dispose();$ms.Dispose()
}
$writer=[IO.BinaryWriter]::new([IO.File]::Create((Join-Path $dir 'broVMS.ico')))
$writer.Write([int16]0);$writer.Write([int16]1);$writer.Write([int16]$sizes.Length)
$offset=6+16*$sizes.Length
for($i=0;$i -lt $sizes.Length;$i++){
    $writer.Write([byte]($sizes[$i]%256));$writer.Write([byte]($sizes[$i]%256))
    $writer.Write([int16]0);$writer.Write([int16]1);$writer.Write([int16]32)
    $writer.Write([int]$bytes[$i].Length);$writer.Write([int]$offset)
    $offset+=$bytes[$i].Length
}
foreach($arr in $bytes){$writer.Write([byte[]]$arr)}
$writer.Dispose()
foreach($width in 164,55){
    $height=if($width -eq 164){314}else{58}
    $bmp=[Drawing.Bitmap]::new($width*3,$height*3)
    $g=[Drawing.Graphics]::FromImage($bmp)
    $g.SmoothingMode='AntiAlias'
    $g.Clear([Drawing.Color]::FromArgb(11,24,41))
    $mark=New-BroVmsArtwork 256
    if($width -eq 164){
        $pen=[Drawing.Pen]::new([Drawing.Color]::FromArgb(29,62,77),3)
        foreach($r in 152,192,242,304,376){$g.DrawEllipse($pen,246-$r,335-$r,2*$r,2*$r)}
        $g.DrawImage($mark,118,207,256,256)
        $font=[Drawing.Font]::new('Segoe UI',54,[Drawing.FontStyle]::Bold)
        $text='broVMS'
        $g.DrawString($text,$font,[Drawing.Brushes]::White,(492-$g.MeasureString($text,$font).Width)/2,515)
        $font.Dispose();$pen.Dispose()
    }else{$g.DrawImage($mark,6,11,152,152)}
    $g.Dispose();$mark.Dispose()
    $bmp.Save((Join-Path $dir "wizard$width.bmp"),[Drawing.Imaging.ImageFormat]::Bmp)
    $bmp.Dispose()
}
