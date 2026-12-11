#!/bin/zsh
set -euo pipefail

source_dir=${0:A:h}
root=${source_dir:h:h}
output=${1:-"$root/Runtime/releases"}
mkdir -p "$output"
output=${output:A}
stage=$(mktemp -d "${TMPDIR:-/tmp}/printlab-dmg.XXXXXXXX")
trap 'rm -rf -- "$stage"' EXIT

version=$(sed -n 's/^version = "\(.*\)"/\1/p' "$root/Harness/pyproject.toml")
arch=$(/usr/bin/uname -m)
filename="PrintLab-${version}-macOS-${arch}.dmg"
python_version=3.12.15

(cd "$root/Harness/studio" && npm ci --ignore-scripts --no-audit --no-fund && npm run build)
PRINTLAB_MAC_BUILD_DIR="$stage/native" PRINTLAB_MAC_STANDALONE=1 zsh "$source_dir/build.sh"
mkdir "$stage/image"
mv "$stage/native/PrintLab.app" "$stage/image/"
app="$stage/image/PrintLab.app"
resources="$app/Contents/Resources"
bundle="$resources/Workbench"
seed="$bundle/WorkspaceTemplate"
notices="$resources/Notices"

mkdir -p "$bundle/Harness/"{macos,printlab,studio} "$bundle/scripts" \
  "$seed/Library" "$seed/Harness/macos" "$notices/web" "$resources/bin"
cp "$root/Harness/printlab/"*.py "$bundle/Harness/printlab/"
cp "$source_dir/desktop.py" "$bundle/Harness/macos/"
cp "$root/Harness/"{serve.py,build_model.py,inspect-mcp.mjs,resolve_bambu_profiles.py} "$bundle/Harness/"
cp -R "$root/Harness/studio/dist" "$bundle/Harness/studio/"
cp "$root/scripts/init_workspace.py" "$bundle/scripts/"
mkdir -p "$seed/scripts/inspector-dependencies"
cp "$root/scripts/install_inspector.py" "$seed/scripts/"
cp "$root/scripts/inspector-dependencies/"{package.json,package-lock.json} "$seed/scripts/inspector-dependencies/"
cp "$root/AGENTS.md" "$root/README.md" "$seed/"
cp -R "$root/"{Templates,config,docs,Skills} "$seed/"
mkdir -p "$seed/Context"
for name in cad-master-design image-to-print lessons official-studio-dispatch workflow x2d-final-review; do
  cp "$root/Context/$name.md" "$seed/Context/"
done
for name in Materials Publishing References Shopping Taste; do
  mkdir -p "$seed/Library/$name"
  cp "$root/Library/$name/README.md" "$seed/Library/$name/"
done
cp "$source_dir/StudioBridge.swift" "$seed/Harness/macos/"
cp "$root/Harness/"{build_model.py,image3d_render.py,image3d_worker.py} "$seed/Harness/"
install -m 755 "$source_dir/printlab" "$resources/bin/printlab"

uv python install --no-bin --install-dir "$stage/interpreters" "$python_version"
interpreters=("$stage/interpreters"/cpython-"$python_version"-*/bin/python3.12)
[[ ${#interpreters} == 1 ]]
ditto "${interpreters[1]:h:h}" "$resources/Python"
python="$resources/Python/bin/python3.12"
uv pip compile --python "$python" --constraint "$root/scripts/requirements.lock" --generate-hashes \
  --no-header --no-annotate --output-file "$stage/requirements.txt" "$root/Harness/pyproject.toml" >/dev/null
uv pip install --python "$python" --target "$resources/Python/lib/python3.12/site-packages" \
  --link-mode copy --require-hashes --only-binary :all: -r "$stage/requirements.txt"

cp "$root/"{LICENSE.md,NOTICE.txt} "$notices/"
cp "$stage/requirements.txt" "$notices/python-requirements.txt"
cp "$root/Harness/studio/package-lock.json" "$notices/web-package-lock.json"
node --input-type=module - "$root/Harness/studio" "$notices/web" <<'JS'
import {cpSync, existsSync, mkdirSync, readdirSync, readFileSync} from 'node:fs';
import {join} from 'node:path';

const [studio, notices] = process.argv.slice(2);
const lock = JSON.parse(readFileSync(join(studio, 'package-lock.json'), 'utf8'));
for (const [location, entry] of Object.entries(lock.packages)) {
  if (!location || entry.dev) continue;
  const installed = join(studio, location);
  if (!existsSync(installed)) continue;
  const files = readdirSync(installed).filter(name => /^(licen[cs]e|copying|notice)/i.test(name));
  if (!files.length) continue;
  const target = join(notices, location.replaceAll('node_modules/', ''), entry.version);
  mkdirSync(target, {recursive: true});
  for (const file of files) cpSync(join(installed, file), join(target, file), {recursive: true});
}
JS
printf 'CPython %s via python-build-standalone\nhttps://github.com/astral-sh/python-build-standalone\n' \
  "$python_version" > "$notices/python-runtime.txt"

/usr/libexec/PlistBuddy -c "Set :CFBundleShortVersionString $version" "$app/Contents/Info.plist"
/usr/libexec/PlistBuddy -c "Set :CFBundleVersion $version" "$app/Contents/Info.plist"
find "$resources/Python" -type f \( -name '*.so' -o -name '*.dylib' \) -print0 |
  while IFS= read -r -d '' library; do
    /usr/bin/codesign --force --sign - "$library"
  done
/usr/bin/codesign --force --sign - "$python"
/usr/bin/codesign --force --sign - "$app"
/usr/bin/codesign --verify --deep --strict "$app"

ln -s /Applications "$stage/image/Applications"
cp "$source_dir/DMG-README.txt" "$stage/image/Read Me.txt"
hdiutil create -quiet -volname 'PrintLab' -srcfolder "$stage/image" -format UDZO \
  -fs HFS+ "$stage/$filename"
hdiutil verify "$stage/$filename"
mv "$stage/$filename" "$output/"
print -r -- "$output/$filename"
