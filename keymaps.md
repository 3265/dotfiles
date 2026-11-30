# Keymaps

This is a quick reference extracted from the current dotfiles.

## Tmux

### Basic

- Prefix: `Ctrl-q`
- Reload config: `prefix` then `r`
- Rename window: `prefix` then `,`
- Rename Session: `prefix` then `$`
- New window: `prefix` then `c`
- Close pane: `prefix` then `x`
- Cycle layout: `prefix` then `Space`
- Pane move: `prefix` then `h/j/k/l`
- Pane move (Ctrl): `prefix` then `Ctrl-h/j/k/l`
- Window move (Ctrl): `prefix` then `Ctrl-h` (prev), `Ctrl-l` (next)
- Pane resize: `prefix` then `H/J/K/L`
- Split: `prefix` then `|` (vertic
- Window switch: `prefix` then `p` (prev), `n` (next)
- Window switch (screen-like): `prefix` then `Ctrl-n` (next), `Ctrl-p` (prev)
- Window switch (double prefix): `Ctrl-q` then `Ctrl-q` (prev)

### Copy mode

- Enter copy mode: `Ctrl-q` then `[`
- Select line (visual line): `Ctrl-q` then `Shift-v`
- Select word: `Ctrl-q` then `Space`
- Yank/copy selection: `Ctrl-q` then `y`

## GNU Screen

- Prefix: `Ctrl-z` then `z` (escape key is `^Z` with `z` as the escape char)
- Window next: `Ctrl-z` then `n`
- Window previous: `Ctrl-z` then `p`
- Window jump by number: `Ctrl-z` then `0`-`9` (windows are numbered from 1; `0` jumps to window 10)
- Window jump by number/name prompt: `Ctrl-z` then `'` (useful for window 11+)
- Window list (select from list): `Ctrl-z` then `"`
- Window title: `Ctrl-z` then `Shift-a`
- Window switch (double prefix): `Ctrl-z` then `Ctrl-z` (prev)

## Zellij

- Toggle Locked/Normal mode: `Ctrl-g`

## Vim

### Basic

- Clear search highlight: `Ctrl-n` (normal/visual/insert)
- Tab previous: `Ctrl-t` then `Ctrl-t` or `Ctrl-t` then `h` / `Ctrl-h`
- Tab next: `Ctrl-t` then `l` / `Ctrl-l`
- Resize window: `Ctrl-w` then `H/J/K/L`
- Resize window (no Ctrl-w): `H/J/K/L`
- Quick close: `Z` or `q`
- NERDTree toggle: `Ctrl-e`
- Marks list: `Ctrl-m`
- Leader: `Space`
- Leader example: `Leader` then `a`

### NerdTree

- Toggle tree: `Ctrl-e`
- Show hidden files: enabled (`NERDTreeShowHidden=1`)
- Open node: `Enter` or `o`
- Open in new tab: `t` (`T` keeps focus in NERDTree)
- File operations menu: `m` (create/rename/delete/copy/move, etc.)
- In the `m` menu: `a` = add child (file/dir), `d` = delete
- Show/hide NERDTree quick help: `?`

## Emacs

### Basic

- `Ctrl-s`: Save buffer
- `Ctrl-t h`: Previous tab
- `Ctrl-t l`: Next tab
- `Ctrl-t Ctrl-h`: Previous tab
- `Ctrl-t Ctrl-l`: Next tab
- `Ctrl-x Ctrl-s`: Save buffer
- `Ctrl-x Ctrl-f`: Find file
- `Ctrl-x Ctrl-c`: Quit Emacs
- `Ctrl-g`: Cancel/Quit
- `M-x` (`Alt-x`): Execute command
- `Ctrl-x Ctrl-+` (`Ctrl-x Ctrl-=`): Increase text scale
- `Ctrl-x Ctrl--`: Decrease text scale
- `Ctrl-x Ctrl-0`: Reset text scale
- `Ctrl-c r`: Reload current buffer config (`eval-buffer`)
- `Ctrl-u` (Evil normal): Scroll half-page up

### NeoTree

- Toggle tree: `Ctrl-e` (Evil normal) / `F8`
- Close tree: `q` or `Ctrl-e` (inside NeoTree)
- Open file/directory: `Enter` or `o`
- Open file in new Emacs tab: `t`
- Menu (NERDTree-like): `m` (add/delete/rename/copy)
- Create node (file/dir): `Ctrl-c Ctrl-n`
- Delete node: `Ctrl-c Ctrl-d`
- Rename node: `Ctrl-c Ctrl-r`
- Copy node: `Ctrl-c Ctrl-p`
- Show hidden files: enabled

### Org mode

- Cycle visibility: `Tab`
- Cycle global visibility: `Shift-Tab`
- Insert heading (split line): `Alt-Enter`
- Insert heading (after subtree): `Ctrl-Enter`
- Promote/Demote heading: `Alt-Left` / `Alt-Right`
- Move subtree up/down: `Alt-Up` / `Alt-Down`
- Cycle TODO state: `Ctrl-c Ctrl-t`
- Insert TODO heading: `Alt-Shift-Enter`
- Schedule item: `Ctrl-c Ctrl-s`
- Deadline item: `Ctrl-c Ctrl-d`
- Insert active timestamp: `Ctrl-c .` (not `Ctrl-.`)
- Insert inactive timestamp: `Ctrl-c !`
- Insert active timestamp with time: `Ctrl-u Ctrl-c .`
- Insert inactive timestamp with time: `Ctrl-u Ctrl-c !`
- Toggle checkbox: `Ctrl-c Ctrl-c`
- Insert/Edit link: `Ctrl-c Ctrl-l`
- Set tags: `Ctrl-c Ctrl-q`
- Refile subtree: `Ctrl-c Ctrl-w`
- Export dispatch: `Ctrl-c Ctrl-e`
- Sparse tree (search): `Ctrl-c /`
- Promote/Demote subtree: `Alt-Shift-Left` / `Alt-Shift-Right`

#### Table editing

- `Tab`: Next cell / Re-align table
- `Shift-Tab`: Previous cell
- `Alt-Up` / `Alt-Down`: Move row up/down
- `Alt-Left` / `Alt-Right`: Move column left/right
- `Alt-Shift-Up`: Delete row
- `Alt-Shift-Down`: Insert row below
- `Alt-Shift-Left` / `Alt-Shift-Right`: Delete/Insert column

## Fish bindings

### Basic

- `Ctrl-l`: clear screen
- `Ctrl-p`: previous command
- `Ctrl-n`: next command
- `Ctrl-v`: edit current command in Vim
- `Ctrl-x`: open Emacs in terminal (`emacs -nw`)
- `Ctrl-b`: `cd ../` (back to parent)
- `Esc` (`Ctrl-[`): previous directory (`prevd`)
- `Ctrl-t`: toggle terminal mode

### Emacs-style line editing

- `Ctrl-a`: move to line start
- `Ctrl-e`: move to line end
- ~~`Ctrl-b`: backward one character~~
- ~~`Ctrl-f`: forward one character~~
- `Ctrl-u`: kill from cursor to beginning of line
- `Ctrl-k`: kill from cursor to end of line

### FZF bindings

- `Ctrl-d`: find directory
- `Ctrl-f`: find file
- `Ctrl-r`: autojump
- `Ctrl-h`: search history

## IME

- `Left Alt`: English mode
- `Right Alt`: Japanese mode
- `Ctrl-;`: paste mode

## VS Code

### Terminal

- `Ctrl-a`: move to line start
- `Ctrl-e`: move cursor to line start (`cursorHome`)
- `Ctrl-u`: kill from cursor to beginning of line
- `Ctrl-k`: delete to end of line (`deleteAllRight`)

### Markdown preview

- `Ctrl-e` (editor): open Markdown preview
- `Ctrl-e` (preview): close active preview tab

## Zed

### Editor

- `Ctrl-f`: buffer search (`buffer_search::Deploy`)
- `Ctrl-s`: save (`workspace::Save`)
- `Ctrl-Shift-o`: jump to a symbol/heading in the current file (`outline::Toggle`, default)
- `Ctrl-c`: copy (`editor::Copy`)
- `Ctrl-;` / `Ctrl-:`: unbound (disabled)

### Markdown preview

- `Ctrl-e` (editor, `.md` files): open Markdown preview (`markdown::OpenPreview`)
- `Ctrl-e` (preview): close active preview tab (`pane::CloseActiveItem`)
