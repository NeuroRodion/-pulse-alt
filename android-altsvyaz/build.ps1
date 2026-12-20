# АльтСвязь — сборка двух подписанных APK (без Gradle, чистый Android SDK)
$ErrorActionPreference = "Stop"

$SDK   = "C:\Users\Admin\Documents\neurocode\android\sdk"
$BT    = Join-Path $SDK "build-tools\34.0.0"
$PLAT  = Join-Path $SDK "platforms\android-34"
$AAPT2 = Join-Path $BT "aapt2.exe"
$D8    = Join-Path $BT "d8.bat"
$APKS  = Join-Path $BT "apksigner.bat"
$ZIPA  = Join-Path $BT "zipalign.exe"
$SRC   = "C:\Users\Admin\Documents\altsvyaz\app"
$OUT   = "C:\Users\Admin\Documents\altsvyaz\dist"
$TEMP  = "C:\Users\Admin\AppData\Local\Temp\gigatool\altsvyaz_build"
$KS    = "C:\Users\Admin\Documents\altsvyaz\altsvyaz-keystore.jks"
$KSPASS= "AltSvyaz_2026_Key"
$KSALIAS = "altsvyaz"

if(Test-Path $TEMP){ Remove-Item $TEMP -Recurse -Force }
New-Item -ItemType Directory -Path $TEMP -Force | Out-Null

function Invoke-BuildApk {
    param([bool]$RUSTORE, [string]$Suffix)

    Write-Host "=== Build $Suffix (RUSTORE_BUILD=$RUSTORE) ==="
    $work = Join-Path $TEMP ("build_" + $Suffix.Replace(".apk", ""))
    New-Item -ItemType Directory -Path $work -Force | Out-Null
    New-Item -ItemType Directory -Path (Join-Path $work "res") -Force | Out-Null

    # 1. Config.java (через python-генератор, надёжно)
    $flag = "false"
    if($RUSTORE){ $flag = "true" }
    & python "C:\Users\Admin\Documents\altsvyaz\gen_config.py" $flag (Join-Path $work "Config.java")
    if($LASTEXITCODE -ne 0){ throw "gen_config failed" }

    # 2. Копируем ресурсы
    Copy-Item (Join-Path $SRC "res\mipmap-hdpi")  (Join-Path $work "res\mipmap-hdpi")   -Recurse -Force
    Copy-Item (Join-Path $SRC "res\mipmap-mdpi")   (Join-Path $work "res\mipmap-mdpi")    -Recurse -Force
    Copy-Item (Join-Path $SRC "res\mipmap-xhdpi") (Join-Path $work "res\mipmap-xhdpi")  -Recurse -Force
    Copy-Item (Join-Path $SRC "res\mipmap-xxhdpi")(Join-Path $work "res\mipmap-xxhdpi")  -Recurse -Force
    Copy-Item (Join-Path $SRC "res\mipmap-xxxhdpi")(Join-Path $work "res\mipmap-xxxhdpi") -Recurse -Force
    Copy-Item (Join-Path $SRC "res\values")       (Join-Path $work "res\values")          -Recurse -Force

    # 3. aapt2 compile
    $compiledDir = Join-Path $work "compiled"
    New-Item -ItemType Directory -Path $compiledDir -Force | Out-Null
    & $AAPT2 compile --dir (Join-Path $work "res") -o (Join-Path $compiledDir "res.zip")
    if($LASTEXITCODE -ne 0){ throw "aapt2 compile failed" }

    # 4. aapt2 link
    $baseApk = Join-Path $work "base.apk"
    & $AAPT2 link -o $baseApk -I (Join-Path $PLAT "android.jar") --manifest (Join-Path $SRC "AndroidManifest.xml") --auto-add-overlay -R (Join-Path $compiledDir "res.zip")
    if($LASTEXITCODE -ne 0){ throw "aapt2 link failed" }

    # 5. javac
    $srcRoot = (Join-Path $SRC "src")
    if($RUSTORE){ $srcRoot = "C:\Users\Admin\Documents\altsvyaz\app-src-rustore" }
    $classDir = Join-Path $work "classes"
    New-Item -ItemType Directory -Path $classDir -Force | Out-Null
    $javaFiles = @(Get-ChildItem -Path $srcRoot -Recurse -Filter *.java | ForEach-Object { $_.FullName })
    $javaFiles += (Join-Path $work "Config.java")
    & javac -encoding UTF-8 -classpath (Join-Path $PLAT "android.jar") -d $classDir $javaFiles
    if($LASTEXITCODE -ne 0){ throw "javac failed" }

    # 6. d8 -> classes.dex
    $classList = @(Get-ChildItem -Path $classDir -Recurse -Filter *.class | ForEach-Object { $_.FullName })
    Remove-Item (Join-Path $work "classes.dex") -ErrorAction SilentlyContinue
    & $D8 --release --lib (Join-Path $PLAT "android.jar") --output $work $classList
    if($LASTEXITCODE -ne 0){ throw "d8 failed" }

    # 7. добавить classes.dex в APK
    Add-Type -AssemblyName System.IO.Compression.FileSystem
    $tmpApk = Join-Path $work "unsigned.apk"
    Copy-Item $baseApk $tmpApk -Force
    $zip = [System.IO.Compression.ZipFile]::Open($tmpApk, 'Update')
    $entry = $zip.CreateEntry("classes.dex", [System.IO.Compression.CompressionLevel]::Optimal)
    $es = $entry.Open()
    $fs = [System.IO.File]::OpenRead((Join-Path $work "classes.dex"))
    $fs.CopyTo($es)
    $fs.Dispose(); $es.Dispose()
    $zip.Dispose()

    # 8. zipalign
    $aligned = Join-Path $work "aligned.apk"
    & $ZIPA -f 4 $tmpApk $aligned
    if($LASTEXITCODE -ne 0){ throw "zipalign failed" }

    # 9. apksigner
    New-Item -ItemType Directory -Path $OUT -Force | Out-Null
    $finalApk = Join-Path $OUT $Suffix
    & $APKS sign --ks $KS --ks-key-alias $KSALIAS --ks-pass pass:$KSPASS --out $finalApk $aligned
    if($LASTEXITCODE -ne 0){ throw "apksigner failed" }
    Write-Host "DONE: $finalApk"
}

# keystore
if(-not (Test-Path $KS)){
    Write-Host "Creating keystore..."
    & keytool -genkeypair -v -keystore $KS -alias $KSALIAS -keyalg RSA -keysize 2048 -validity 10000 -storepass $KSPASS -dname "CN=AltSvyaz, OU=Dev, O=NeuroRodion, L=Yekaterinburg, S=Sverdlovsk, C=RU"
    if($LASTEXITCODE -ne 0){ throw "keytool failed" }
}

Invoke-BuildApk -RUSTORE $false -Suffix "AltSvyaz.apk"
Invoke-BuildApk -RUSTORE $true  -Suffix "AltSvyaz_RuStore.apk"

Write-Host "=== BUILD COMPLETE ==="
Get-ChildItem $OUT | Select Name, Length