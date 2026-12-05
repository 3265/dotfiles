#!/bin/bash
# Tailscale: private WireGuard mesh, so this machine's services (index/dashboard/
# explorer on 6001-6003, ttyd/zellij on 7000+) are reachable from my own devices
# outside the LAN without forwarding any port on the router.
# Install the Tailscale app on the phone/laptop and log in with the same account.

set -e

# Adds Tailscale's apt repository and installs tailscale + tailscaled
curl -fsSL https://tailscale.com/install.sh | sh
sudo systemctl enable --now tailscaled

# Prints a login URL - open it in a browser (enable 2FA on that account)
sudo tailscale up

tailscale status
echo "tailscale IP: $(tailscale ip -4)"
