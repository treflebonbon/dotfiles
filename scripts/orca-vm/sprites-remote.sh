#!/usr/bin/env bash
set -euo pipefail
umask 077

fail() {
  printf '[sprites] %s\n' "$*" >&2
  exit 1
}

mode=$1
project="$HOME/dotfiles"
runtime="$HOME/.orca-sprites"
service="orca-sprites"
orca="$runtime/server/bin/orca-ide"
port=8080
address="wss://${SPRITES_URL#https://}"

if [[ $mode == create ]]; then
  git clone --quiet "$ORCA_BUNDLE" "$project"
  # clone leaves branches other than HEAD's as origin/* only; the desktop's local branches must exist here too.
  git -C "$project" fetch --quiet --update-head-ok "$ORCA_BUNDLE" '+refs/heads/*:refs/heads/*' '+refs/tags/*:refs/tags/*'
  # The upload lands in sticky /tmp under another owner, so the Sprite user may be unable to remove it.
  rm -f -- "$ORCA_BUNDLE" 2>/dev/null || true
  if [[ -n $ORCA_ORIGIN_URL ]]; then
    git -C "$project" remote set-url origin "$ORCA_ORIGIN_URL"
    if [[ $ORCA_ORIGIN_URL == https://github.com/* ]]; then
      # Limit interactive Git credentials to this repository and keep them in memory.
      key="credential.$ORCA_ORIGIN_URL"
      git -C "$project" config "$key.useHttpPath" true
      git -C "$project" config "$key.helper" ''
      git -C "$project" config --add "$key.helper" 'cache --timeout=3600'
    fi
  else
    git -C "$project" remote remove origin
  fi
  # Orca creates the remote workspace from the default base ref, not the desktop selection.
  # It refetches a remote-tracking base first, so point the default at a local ref instead.
  git -C "$project" cat-file -e "$ORCA_BASE_SHA^{commit}" || fail 'base SHA is not in the bundle'
  git -C "$project" update-ref refs/heads/orca-base "$ORCA_BASE_SHA"
  git -C "$project" symbolic-ref refs/remotes/origin/HEAD refs/heads/orca-base
  # Orca refuses a workspace on a branch that is checked out in the project root.
  git -C "$project" switch --quiet --detach "$ORCA_BASE_SHA"

  # Pin the package for the desktop Orca version.
  case "$(uname -m)" in
  x86_64)
    arch=x64
    sum=9dcd7e213b916d7352c65f80610540237cc1fd91f8ec381098db3a728c924975
    ;;
  aarch64)
    arch=arm64
    sum=d125b0007690c529ab9ff1d4209a4b20cf472338a6dc9a2fd50fb81be6702619
    ;;
  *) fail 'unsupported Sprite architecture' ;;
  esac
  mkdir -p "$runtime/server"
  archive="$runtime/orca-server.tar.gz"
  curl --fail --silent --show-error --location --max-time 180 \
    "https://github.com/stablyai/orca/releases/download/v1.4.286/orca-server-linux-$arch.tar.gz" -o "$archive"
  printf '%s  %s\n' "$sum" "$archive" | sha256sum --check --status
  tar -xzf "$archive" -C "$runtime/server" --strip-components=1
  rm -- "$archive"
  mkdir -p "$HOME/.local/bin"
  ln -s "$orca" "$HOME/.local/bin/orca"
  orca --version >/dev/null

  # Only the APM CLI and the repo's skills: the full devShell (install.sh) overflows the Sprite's storage.
  # ponytail: apm version is pinned here by hand; keep it equal to the nix-devshell APM (apm --version).
  python3 -m venv "$runtime/apm-venv"
  "$runtime/apm-venv/bin/pip" install --quiet apm-cli==1.0.1 >&2
  cp "$project/apm.yml" "$project/apm.lock.yaml" "$HOME/"
  (cd "$HOME" && PATH="$runtime/apm-venv/bin:$PATH" apm install --frozen --target claude,codex --https --trust-bin >&2)

  # Serve writes a pairing offer to its terminal. Keep it out of service logs.
  printf '#!/bin/bash\nexec %q serve --supervise --port %q --project-root %q --pairing-address %q >/dev/null 2>&1\n' \
    "$orca" "$port" "$project" "$address" >"$runtime/serve.sh"
  chmod 700 "$runtime/serve.sh"
  options=(--cmd "$runtime/serve.sh" --http-port "$port" --dir "$HOME")
  help=$(sprite-env services help 2>&1 || true)
  [[ $help != *--restart* ]] || options+=(--restart always)
  [[ $help != *--no-stream* ]] || options+=(--no-stream)
  sprite-env services create "$service" "${options[@]}" >/dev/null
elif [[ $mode == suspend ]]; then
  sprite-env services stop "$service" >/dev/null
  exit 0
elif [[ $mode == resume ]]; then
  sprite-env services start "$service" >/dev/null
else
  fail 'unknown remote operation'
fi

# The Orca CLI creates an offer through its local runtime once the service is ready.
for ((attempt = 0; attempt < 40; attempt++)); do
  if response=$("$orca" pair --address "$address" --json 2>/dev/null) &&
    result=$(jq -ec --arg root "$project" '
      .result | select(.available == true and (.pairingUrl | startswith("orca://")))
      | {schemaVersion: 1, pairingCode: .pairingUrl, projectRoot: $root}
    ' 2>/dev/null <<<"$response"); then
    printf '%s\n' "$result"
    exit 0
  fi
  sleep 1
done
fail 'Orca service did not produce a pairing offer'
