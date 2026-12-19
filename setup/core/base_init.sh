#!/bin/bash

set -e

sudo apt update
sudo apt upgrade -y

sudo apt install -y build-essential
sudo apt install -y make cmake gcc-13 g++-13
sudo apt install -y zram-config

sudo locale-gen en_US.UTF-8 # これをしないとtmux on screenで文字化け
sudo timedatectl set-timezone Asia/Tokyo
sudo update-alternatives --set editor /usr/bin/vim.basic

# my working directories: workspace = code repos, projects = non-code work (docs, research, Claude Desktop/Cowork tasks), playground = throwaway
mkdir -p ~/{workspace,projects,playground}

sudo apt install -y snapd # not recommended since IME problem, use deb pkg instead
sudo apt install -y flatpak
flatpak update # for GPU / compositor problem
