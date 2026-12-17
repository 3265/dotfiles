#!/bin/bash
set -e

########################
#  system services
########################

sudo cp ~/dotfiles/services/system/nvidia-power-limit.service /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now nvidia-power-limit.service

########################
#  user services
########################

mkdir -p ~/.config/systemd/user/
ln -s -f ~/dotfiles/services/user/fusuma.service ~/.config/systemd/user/fusuma.service
ln -s -f ~/dotfiles/services/user/index.service ~/.config/systemd/user/index.service
ln -s -f ~/dotfiles/services/user/dashboard.service ~/.config/systemd/user/dashboard.service
ln -s -f ~/dotfiles/services/user/explorer.service ~/.config/systemd/user/explorer.service
ln -s -f ~/dotfiles/services/user/share.service ~/.config/systemd/user/share.service
ln -s -f ~/dotfiles/services/user/openrgb.service ~/.config/systemd/user/openrgb.service

systemctl --user daemon-reload
systemctl --user enable --now fusuma.service
systemctl --user enable --now index.service
systemctl --user enable --now dashboard.service
systemctl --user enable --now explorer.service
systemctl --user enable --now share.service
systemctl --user enable openrgb.service  # one-shot at login; needs a profile saved as "main" in OpenRGB

# index, dashboard, explorer, and share serve on these ports
sudo ufw allow 6001
sudo ufw allow 6002
sudo ufw allow 6003
sudo ufw allow 6004
