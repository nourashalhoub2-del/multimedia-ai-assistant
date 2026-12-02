param([Parameter(Mandatory=$true)][string]$OutputDirectory)
# Windows GDI+ shapes Arabic without requiring new Python dependencies.
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.Drawing
[IO.Directory]::CreateDirectory($OutputDirectory) | Out-Null
$cases = @(
    @{id='english'; rows=@(@{text='DOOR CLOSED'; rtl=$false; x=45; y=65})},
    @{id='arabic'; rows=@(@{text='الباب مغلق'; rtl=$true; x=45; y=65})},
    @{id='mixed_lines'; rows=@(@{text='DOOR CLOSED'; rtl=$false; x=45; y=40}, @{text='الباب مغلق'; rtl=$true; x=45; y=190})},
    @{id='mixed_row'; rows=@(@{text='EXIT'; rtl=$false; x=45; y=65}, @{text='خروج'; rtl=$true; x=650; y=65})},
    @{id='mixed_inline'; rows=@(@{text='الباب CLOSED'; rtl=$true; x=45; y=65})},
    @{id='arabic_order'; rows=@(@{text='الدخول'; rtl=$true; x=680; y=40}, @{text='الخروج'; rtl=$true; x=45; y=40}, @{text='الاستقبال'; rtl=$true; x=380; y=190})},
    @{id='blank'; rows=@()}
)
$font = [Drawing.Font]::new('Arial', 62, [Drawing.FontStyle]::Regular, [Drawing.GraphicsUnit]::Pixel)
try {
    foreach ($case in $cases) {
        $bitmap = [Drawing.Bitmap]::new(1100, 360)
        $graphics = [Drawing.Graphics]::FromImage($bitmap)
        try {
            $graphics.Clear([Drawing.Color]::White)
            $graphics.TextRenderingHint = [Drawing.Text.TextRenderingHint]::AntiAliasGridFit
            foreach ($row in $case.rows) {
                $format = [Drawing.StringFormat]::new()
                try {
                    $format.FormatFlags = [Drawing.StringFormatFlags]::NoWrap
                    if ($row.rtl) { $format.FormatFlags = $format.FormatFlags -bor [Drawing.StringFormatFlags]::DirectionRightToLeft }
                    $rect = [Drawing.RectangleF]::new($row.x, $row.y, 380, 100)
                    if ($case.id -in @('english','arabic','mixed_lines','mixed_inline')) { $rect.Width = 1000 }
                    $graphics.DrawString($row.text, $font, [Drawing.Brushes]::Black, $rect, $format)
                } finally { $format.Dispose() }
            }
            $bitmap.Save((Join-Path $OutputDirectory ($case.id + '.png')), [Drawing.Imaging.ImageFormat]::Png)
        } finally { $graphics.Dispose(); $bitmap.Dispose() }
    }
} finally { $font.Dispose() }
