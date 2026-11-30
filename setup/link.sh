#!/bin/bash

mkdir -p ~/.config

########################
#  bash
########################

ln -s -f ~/dotfiles/config/bash/.bashrc ~/.bashrc
ln -s -f ~/dotfiles/config/bash/.bashenv ~/.bashenv
ln -s -f ~/dotfiles/config/bash/.bash_profile ~/.bash_profile
ln -s -f ~/dotfiles/config/bash/.inputrc ~/.inputrc
ln -s -f ~/dotfiles/config/bash/.netrc ~/.netrc
# ln -s -f ~/dotfiles/.xinitrc ~/.xinitrc

########################
#  IME
########################

mkdir -p ~/.config/plasma-workspace/env
ln -s -f ~/dotfiles/config/plasma-workspace/env/fcitx5.sh ~/.config/plasma-workspace/env/fcitx5.sh 
sudo chmod +x ~/.config/plasma-workspace/env/fcitx5.sh  

########################
#   SSH
########################

ln -s -f ~/dotfiles/config/ssh/.hushlogin ~/.hushlogin

########################
#   VIM
########################

ln -s -f ~/dotfiles/config/vim/.vimrc ~/.vimrc

########################
#   VIM in IntelliJ IDEA
########################
ln -s -f ~/dotfiles/config/vim/.ideavimrc ~/.ideavimrc

########################
#   NVIM
########################
mkdir -p ~/.config/nvim
ln -s -f ~/dotfiles/config/nvim/init.lua ~/.config/nvim/init.lua

########################
#   Emacs
########################

mkdir -p ~/.emacs.d
ln -s -f ~/dotfiles/config/emacs/init.el ~/.emacs.d/init.el

########################
# Terminal multiplexer
########################

ln -s -f ~/dotfiles/config/screen/.screenrc ~/.screenrc
ln -s -f ~/dotfiles/config/tmux/.tmux.conf ~/.tmux.conf

mkdir -p ~/.config/zellij/layouts
ln -s -f ~/dotfiles/config/zellij/config.kdl ~/.config/zellij/config.kdl
ln -s -f ~/dotfiles/config/zellij/layouts/default.kdl ~/.config/zellij/layouts/default.kdl

########################
#  Konsole
########################

mkdir -p ~/.local/share/konsole
ln -s -f ~/dotfiles/config/konsole/* ~/.local/share/konsole/

########################
#  VCS
########################

ln -s -f ~/dotfiles/config/git/.gitconfig ~/.gitconfig

########################
#   AG
########################

ln -s -f ~/dotfiles/config/ag/.agignore ~/.agignore

########################
#   Python
########################

ln -s -f ~/dotfiles/config/python/pep8 ~/.config/pep8
mkdir -p ~/.config/pip
ln -s -f ~/dotfiles/config/python/pip/pip.conf ~/.config/pip/pip.conf
mkdir -p ~/.config/matplotlib/
ln -s -f ~/dotfiles/config/python/matplotlib/matplotlibrc ~/.config/matplotlib/matplotlibrc
mkdir -p ~/.config/pypoetry/
ln -s -f ~/dotfiles/config/python/pypoetry/config.toml ~/.config/pypoetry/config.toml

########################
#   Conda
########################

ln -s -f ~/dotfiles/config/python/conda/.condarc ~/.condarc

########################
#  JS
########################

ln -s -f ~/dotfiles/config/npm/.npmrc ~/.npmrc

########################
#  Ruby
########################

ln -s -f ~/dotfiles/config/gem/.gemrc ~/.gemrc

########################
#  Rstudio
########################

mkdir -p ~/.config/rstudio/
ln -s -f ~/dotfiles/config/rstudio/rstudio-prefs.json ~/.config/rstudio/rstudio-prefs.json

########################
#  GPG
########################

mkdir -p ~/.gnupg/
ln -s -f ~/dotfiles/config/gnupg/gpg-agent.conf ~/.gnupg/gpg-agent.conf

########################
# fish
########################

mkdir -p ~/.config/fish/
ln -s -f ~/dotfiles/config/fish/config.fish ~/.config/fish/config.fish
mkdir -p ~/.config/fish/conf.d/
ln -s -f ~/dotfiles/config/fish/conf.d/* ~/.config/fish/conf.d/
mkdir -p ~/.config/fish/functions/
ln -s -f ~/dotfiles/config/fish/functions/* ~/.config/fish/functions/
mkdir -p ~/.config/fish/settings/
ln -s -f ~/dotfiles/config/fish/settings/* ~/.config/fish/settings/

sudo chmod 777 ~/.config/fish/settings/alias.fish
sudo chmod 777 ~/.config/fish/settings/basic.fish
sudo chmod 777 ~/.config/fish/settings/env.fish

########################
#  WirePlumber (Bluetooth codec settings)
########################

mkdir -p ~/.config/wireplumber/bluetooth.lua.d
ln -s -f ~/dotfiles/config/wireplumber/bluetooth.lua.d/* ~/.config/wireplumber/bluetooth.lua.d/

########################
#  fusuma
########################

mkdir -p ~/.config/fusuma/
ln -s -f ~/dotfiles/config/fusuma/config.yml ~/.config/fusuma/config.yml
# systemd/user unit symlinks (services/user/) are done in service.sh, alongside enabling them

########################
#  Kate
########################
mkdir -p ~/.config/kate/lspclient
ln -s -f ~/dotfiles/config/kate/lspclient/settings.json ~/.config/kate/lspclient/settings.json

########################
#  Zed
########################
mkdir -p ~/.config/zed
ln -s -f ~/dotfiles/config/zed/* ~/.config/zed/
