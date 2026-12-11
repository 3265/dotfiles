#!/bin/bash

dpkg-query -W -f='${Status}' claude-desktop 2>/dev/null | grep -q "install ok installed" && { echo "claude-desktop: already installed, skipping"; exit 0; }

# Claude Desktop (Linux beta) - Anthropic official apt repo
# https://code.claude.com/docs/en/desktop-linux
set -euo pipefail
KEY=/usr/share/keyrings/claude-desktop-archive-keyring.asc
FPR=31DDDE24DDFAB679F42D7BD2BAA929FF1A7ECACE

sudo curl -fsSLo "$KEY" https://downloads.claude.ai/claude-desktop/key.asc

# Refuse to continue unless the key is exactly Anthropic's
got=$(gpg --show-keys --with-colons "$KEY" | awk -F: '$1=="fpr"{print $10}')
if [ "$got" != "$FPR" ]; then
    echo "claude-desktop: unexpected signing key fingerprint: ${got:-<none>}" >&2
    sudo rm -f "$KEY"
    exit 1
fi

echo "deb [arch=amd64,arm64 signed-by=$KEY] https://downloads.claude.ai/claude-desktop/apt/stable stable main" \
  | sudo tee /etc/apt/sources.list.d/claude-desktop.list

sudo apt update
sudo apt install -y claude-desktop

# Cowork runs tasks in a QEMU/KVM VM and needs /dev/kvm + /dev/vhost-vsock,
# which only the kvm group can open (takes effect after re-login).
sudo usermod -aG kvm "$USER"
