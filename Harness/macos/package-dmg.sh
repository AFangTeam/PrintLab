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
cp "$source_dir/"{desktop.py,codex_terminal.py} "$bundle/Harness/macos/"
cp "$root/Harness/"{pyproject.toml,serve.py,build_model.py,inspect-mcp.mjs,resolve_bambu_profiles.py} "$bundle/Harness/"
cp -R "$root/Harness/studio/dist" "$bundle/Harness/studio/"
cp "$root/scripts/"{init_workspace.py,install_inspector.py} "$bundle/scripts/"
# An upgrade must use the new lockfile even if the workspace has a previous copy.
mkdir -p "$bundle/scripts/inspector-dependencies"
cp "$root/scripts/inspector-dependencies/"{package.json,package-lock.json} "$bundle/scripts/inspector-dependencies/"
cp "$root/"{AGENTS.md,README.md,README.zh-CN.md,LICENSE.md,NOTICE.txt} "$seed/"
mkdir -p "$seed/.agents/skills/printlab"
cp "$root/.agents/skills/printlab/SKILL.md" "$seed/.agents/skills/printlab/"
cp -R "$root/"{Templates,docs,Skills} "$seed/"
# Never copy a working config directory into a distributable app.
mkdir -p "$seed/config"
cp "$root/config/"{agent-policy.json,profile.md,taste.md,team.md}.example "$seed/config/"
mkdir -p "$seed/Context"
for name in cad-master-design image-to-print lessons official-studio-dispatch workflow x2d-final-review; do
  cp "$root/Context/$name.md" "$seed/Context/"
done
for name in Materials Publishing References Shopping Taste; do
  mkdir -p "$seed/Library/$name"
  cp "$root/Library/$name/README.md" "$seed/Library/$name/"
done
cp "$source_dir/"{StudioBridge.swift,README.md} "$seed/Harness/macos/"
find "$seed" -name '.DS_Store' -delete
if [[ -n "$(find "$seed" -type l -print -quit)" ]]; then
  print -u2 "Workspace templates must not contain symbolic links."
  exit 1
fi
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

# Build from the official, pinned CLI distribution. Keep the vendor-signed
# CLI and command-line helpers intact. Voice resources are optional.
codex_version=0.177.0
case "$arch" in
  arm64)
    codex_target=aarch64-apple-darwin
    codex_sha=6b3b461bb5f22ed40491b25ff20c5b46c7b9d51d78e53f018efcf235cdc193a1
    ;;
  x86_64)
    codex_target=x86_64-apple-darwin
    codex_sha=9004701c169b1c0805dd1d2647c55010e837668ad0f83d9c0dfcf6f2288e793
    ;;
  *) print -u2 "Unsupported Codex build architecture: $arch"; exit 1 ;;
esac
codex_filename="codex-package-$codex_target.tar.gz"
codex_release="https://github.com/openai/codex/releases/download/rust-v$codex_version"
codex_archive="$root/Runtime/codex-runtime/$codex_filename"
if [[ ! -f "$codex_archive" ]]; then
  codex_archive="$stage/$codex_filename"
  curl -fsSL --retry 2 "$codex_release/$codex_filename" -o "$codex_archive"
fi
printf '%s  %s\n' "$codex_sha" "$codex_archive" | shasum -a 256 -c -
mkdir -p "$resources/Codex" "$notices/Codex"
tar -xzf "$codex_archive" -C "$resources/Codex" bin codex-path codex-package.json
curl -fsSL --retry 2 "https://raw.githubusercontent.com/openai/codex/rust-v$codex_version/LICENSE" -o "$notices/Codex/LICENSE"
for notice in COPYING LICENSE-MIT UNLICENSE; do
  curl -fsSL --retry 2 "https://raw.githubusercontent.com/BurntSushi/ripgrep/16.0.0/$notice" -o "$notices/Codex/ripgrep-$notice"
done
printf 'OpenAI Codex CLI %s\n%s/%s\nSHA-256 %s\n' "$codex_version" "$codex_release" "$codex_filename" "$codex_sha" > "$notices/Codex/SOURCE"
test "$("$resources/Codex/bin/codex" --version)" = "codex-cli $codex_version"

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
