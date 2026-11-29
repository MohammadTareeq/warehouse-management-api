#!/usr/bin/env bash
set -euo pipefail

cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.."
repo_root="$(pwd -P)"
ui_commit=9f8f709068986bc0c6443740999af8905727b7eb
ui_repository=https://github.com/MohammadTareeq/warehouse-management-ui.git
expected_node="v$(cat .node-version)"
if [[ "$(node --version)" != "$expected_node" ]]; then
    printf 'Use Node.js %s for the Render build.\n' "$expected_node" >&2
    exit 1
fi

python -m pip install -r requirements-production.txt

build_dir="$(mktemp -d "$repo_root/.render-ui-build.XXXXXXXX")"
cleanup() {
    case "$(cd -- "$build_dir" && pwd -P)" in
        "$repo_root"/.render-ui-build.*) rm -rf -- "$build_dir" ;;
    esac
}
trap cleanup EXIT

mkdir "$build_dir/source" "$build_dir/npm-home"
git -C "$build_dir/source" init --quiet
git -C "$build_dir/source" fetch --quiet --no-tags --depth=1 "$ui_repository" "$ui_commit"
git -C "$build_dir/source" checkout --quiet --detach FETCH_HEAD
test "$(git -C "$build_dir/source" rev-parse HEAD)" = "$ui_commit"

printf 'Building UI commit %s with Node.js %s and npm %s\n' "$ui_commit" "$(node --version)" "$(npm --version)"
(
    cd -- "$build_dir/source"
    # Production secrets and app-specific variables are excluded from npm and Vite.
    npm_environment=(env -i PATH="$PATH" HOME="$build_dir/npm-home")
    # Git Bash on Windows needs these system variables to start npm's script shell.
    if [[ "$OSTYPE" == msys* ]]; then
        npm_environment+=(SYSTEMROOT="$SYSTEMROOT" COMSPEC="$COMSPEC" PATHEXT="$PATHEXT" TEMP="$TEMP" TMP="$TMP")
    fi
    "${npm_environment[@]}" npm ci --include=dev --no-audit --no-fund
    "${npm_environment[@]}" npm run build -- --outDir "$repo_root/dist" --emptyOutDir
)
test -s dist/index.html
test -s dist/images/warehouse-aisle.png
printf '%s\n' "$ui_commit" > dist/ui-commit.txt
printf 'React build complete for UI commit %s\n' "$ui_commit"
