$root = $args[0]
$out = @()
Get-ChildItem -LiteralPath $root -Recurse -File | ForEach-Object {
    $rel = $_.FullName.Substring($root.Length).TrimStart('\')
    $lines = (Get-Content -LiteralPath $_.FullName | Measure-Object -Line).Lines
    $out += [PSCustomObject]@{ Lines = $lines; Path = $rel }
}
$out | Sort-Object Lines -Descending | ForEach-Object {
    "{0,6}  {1}" -f $_.Lines, $_.Path
} | Out-File -FilePath ($root + '\..\..\.tmp_count.txt') -Encoding utf8
