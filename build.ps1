# Build script for Waze C++ Backend
# Run this script from the waze directory

param(
    [switch]$Clean,
    [switch]$Release,
    [switch]$Test
)

$ErrorActionPreference = "Stop"
$projectRoot = Split-Path -Parent $MyInvocation.MyCommand.Path
$cppDir = Join-Path $projectRoot "cpp"
$buildDir = Join-Path $cppDir "build"

Write-Host "========================================" -ForegroundColor Cyan
Write-Host "  Waze C++ Backend Build Script" -ForegroundColor Cyan
Write-Host "========================================" -ForegroundColor Cyan

# Check for required tools
Write-Host "`nChecking prerequisites..." -ForegroundColor Yellow

# Check CMake
$cmake = Get-Command cmake -ErrorAction SilentlyContinue
if (-not $cmake) {
    Write-Host "ERROR: CMake not found. Please install CMake." -ForegroundColor Red
    Write-Host "  Download from: https://cmake.org/download/" -ForegroundColor Gray
    exit 1
}
Write-Host "  [OK] CMake: $($cmake.Version)" -ForegroundColor Green

# Check for C++ compiler
$hasCompiler = $false
$compiler = ""

# Try MSVC
$vsWhere = "${env:ProgramFiles(x86)}\Microsoft Visual Studio\Installer\vswhere.exe"
if (Test-Path $vsWhere) {
    $vsPath = & $vsWhere -latest -products * -requires Microsoft.VisualStudio.Component.VC.Tools.x86.x64 -property installationPath
    if ($vsPath) {
        $hasCompiler = $true
        $compiler = "Visual Studio"
        Write-Host "  [OK] Compiler: Visual Studio" -ForegroundColor Green
    }
}

# Try g++ if MSVC not found
if (-not $hasCompiler) {
    $gpp = Get-Command g++ -ErrorAction SilentlyContinue
    if ($gpp) {
        $hasCompiler = $true
        $compiler = "GCC"
        Write-Host "  [OK] Compiler: GCC (g++)" -ForegroundColor Green
    }
}

# Try clang++ if neither found
if (-not $hasCompiler) {
    $clang = Get-Command clang++ -ErrorAction SilentlyContinue
    if ($clang) {
        $hasCompiler = $true
        $compiler = "Clang"
        Write-Host "  [OK] Compiler: Clang (clang++)" -ForegroundColor Green
    }
}

if (-not $hasCompiler) {
    Write-Host "ERROR: No C++ compiler found. Please install one of:" -ForegroundColor Red
    Write-Host "  - Visual Studio with C++ tools" -ForegroundColor Gray
    Write-Host "  - MinGW-w64 (g++)" -ForegroundColor Gray
    Write-Host "  - LLVM (clang++)" -ForegroundColor Gray
    exit 1
}

# Check for virtual environment and activate if present
$venvPath = Join-Path $projectRoot ".venv\Scripts\Activate.ps1"
if (Test-Path $venvPath) {
    Write-Host "`nActivating virtual environment..." -ForegroundColor Yellow
    & $venvPath
    Write-Host "  [OK] Virtual environment activated" -ForegroundColor Green
}

# Check Python
$python = Get-Command python -ErrorAction SilentlyContinue
if (-not $python) {
    Write-Host "ERROR: Python not found." -ForegroundColor Red
    exit 1
}
$pythonVersion = & python --version 2>&1
Write-Host "  [OK] Python: $pythonVersion" -ForegroundColor Green

# Check pybind11
Write-Host "`nChecking pybind11..." -ForegroundColor Yellow
try {
    $pybind11Dir = & python -c "import pybind11; print(pybind11.get_cmake_dir())" 2>&1
    if ($LASTEXITCODE -eq 0) {
        Write-Host "  [OK] pybind11 found at: $pybind11Dir" -ForegroundColor Green
    } else {
        throw "pybind11 not found"
    }
} catch {
    Write-Host "  pybind11 not found, installing..." -ForegroundColor Yellow
    & pip install pybind11
    if ($LASTEXITCODE -ne 0) {
        Write-Host "ERROR: Failed to install pybind11" -ForegroundColor Red
        exit 1
    }
    Write-Host "  [OK] pybind11 installed" -ForegroundColor Green
}

# Download nlohmann/json if not present
$jsonHeader = Join-Path $cppDir "third_party\json\include\nlohmann\json.hpp"
if (-not (Test-Path $jsonHeader)) {
    Write-Host "`nDownloading nlohmann/json header..." -ForegroundColor Yellow
    $jsonDir = Split-Path $jsonHeader -Parent
    New-Item -ItemType Directory -Force -Path $jsonDir | Out-Null
    
    $jsonUrl = "https://github.com/nlohmann/json/releases/download/v3.11.3/json.hpp"
    try {
        Invoke-WebRequest -Uri $jsonUrl -OutFile $jsonHeader
        Write-Host "  [OK] Downloaded json.hpp" -ForegroundColor Green
    } catch {
        Write-Host "WARNING: Failed to download json.hpp. Please download manually:" -ForegroundColor Yellow
        Write-Host "  URL: $jsonUrl" -ForegroundColor Gray
        Write-Host "  Save to: $jsonHeader" -ForegroundColor Gray
    }
}

# Clean build directory if requested
if ($Clean -and (Test-Path $buildDir)) {
    Write-Host "`nCleaning build directory..." -ForegroundColor Yellow
    Remove-Item -Recurse -Force $buildDir
}

# Create build directory
if (-not (Test-Path $buildDir)) {
    New-Item -ItemType Directory -Force -Path $buildDir | Out-Null
}

# Get pybind11 CMake directory
$pybind11CmakeDir = & python -c "import pybind11; print(pybind11.get_cmake_dir())" 2>$null

# Configure with CMake
Write-Host "`nConfiguring with CMake..." -ForegroundColor Yellow
Push-Location $buildDir

$buildType = if ($Release) { "Release" } else { "Debug" }
Write-Host "  Build type: $buildType" -ForegroundColor Gray

$cmakeArgs = @(
    "..",
    "-DCMAKE_BUILD_TYPE=$buildType",
    "-Dpybind11_DIR=$pybind11CmakeDir"
)

# Add generator for Visual Studio
if ($compiler -eq "Visual Studio") {
    $cmakeArgs += "-G", "Visual Studio 17 2022"
} elseif ($compiler -eq "GCC" -or $compiler -eq "Clang") {
    $cmakeArgs += "-G", "MinGW Makefiles"
}

Write-Host "  pybind11 dir: $pybind11CmakeDir" -ForegroundColor Gray

& cmake @cmakeArgs
if ($LASTEXITCODE -ne 0) {
    Pop-Location
    Write-Host "`nERROR: CMake configuration failed" -ForegroundColor Red
    Write-Host "Common issues:" -ForegroundColor Yellow
    Write-Host "  1. pybind11 not found - install with: pip install pybind11" -ForegroundColor Gray
    exit 1
}

# Build
Write-Host "`nBuilding..." -ForegroundColor Yellow
& cmake --build . --config $buildType
if ($LASTEXITCODE -ne 0) {
    Pop-Location
    Write-Host "`nERROR: Build failed" -ForegroundColor Red
    exit 1
}

Pop-Location

Write-Host "`n========================================" -ForegroundColor Green
Write-Host "  Build Successful!" -ForegroundColor Green
Write-Host "========================================" -ForegroundColor Green

# Run tests if requested
if ($Test) {
    Write-Host "`nRunning tests..." -ForegroundColor Yellow
    $testExe = Join-Path $buildDir "bin\waze_test.exe"
    if (Test-Path $testExe) {
        & $testExe
    } else {
        Write-Host "Test executable not found at: $testExe" -ForegroundColor Yellow
    }
}

# Show next steps
Write-Host "`nNext steps:" -ForegroundColor Cyan
Write-Host "  1. The waze_cpp module has been copied to the server/ directory" -ForegroundColor Gray
Write-Host "  2. Run the server with: python server/app_cpp.py" -ForegroundColor Gray
Write-Host "  3. Or test C++ directly: cpp/build/bin/waze_test.exe" -ForegroundColor Gray
