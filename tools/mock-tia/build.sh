#!/usr/bin/env bash
# Builds TiaExport and SDBuild against the mock TIA, with the real .NET Framework 4.8 reference assemblies.
# Needs: a .NET SDK and mono (Ubuntu: apt install dotnet-sdk-8.0 mono-devel).   Usage: build.sh <output folder>
set -euo pipefail
here="$(cd "$(dirname "$0")" && pwd)"; out="${1:?output folder}"; mkdir -p "$out"
sdk="$(dotnet --list-sdks | tail -1 | sed -E 's/^([^ ]+) \[(.*)\]$/\2\/\1/')"
net=/usr/lib/mono/4.8-api
refs=(); for r in mscorlib System System.Core System.Drawing System.IO.Compression System.IO.Compression.FileSystem Facades/netstandard Facades/System.Runtime; do [ -f "$net/$r.dll" ] && refs+=("-r:$net/$r.dll"); done
csc() { dotnet "$sdk/Roslyn/bincore/csc.dll" -nologo -noconfig -nostdlib+ -langversion:latest -warn:4 -nowarn:1701,1702,1591,CS1701 "${refs[@]}" "$@"; }
csc -target:library -out:"$out/Siemens.Engineering.Base.dll" "$here/MockTia.cs"
csc -platform:x64 -r:"$out/Siemens.Engineering.Base.dll" -out:"$out/TiaExport.exe" "$here"/../TiaExport/*.cs
csc -platform:x64 -r:"$out/Siemens.Engineering.Base.dll" -out:"$out/SDBuild.exe" "$here"/../SDBuild/*.cs
echo "Built in $out"
