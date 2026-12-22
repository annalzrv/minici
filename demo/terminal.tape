Output demo/terminal.mp4

Set Shell zsh
Set FontSize 22
Set Width 1600
Set Height 900
Set Padding 36
Set TypingSpeed 35ms
Set Theme "GitHub Dark"

Hide
Type "setopt interactivecomments; export PS1='%F{8}$%f '; export MINICI_DB=data/presentation/ci.sqlite3; rm -rf data/presentation; alias minici='uv run -q minici'; uv sync -q; clear"
Enter
Sleep 3s
Show

Type "# 1. Demo data: a calculator repo with a broken commit and its fix"
Enter
Sleep 500ms
Type "minici demo"
Enter
Sleep 3s

Type "# 2. Check the broken commit"
Enter
Type "minici check run demo --commit 7d8c3c44d2837ed1f8a37510de5108409c21076e"
Enter
Sleep 3s
Type "minici run logs 1 --step test | tail -6"
Enter
Sleep 4s
Type "clear"
Enter

Type "# 3. Check the branch head, where divide is fixed"
Enter
Type "minici check run demo"
Enter
Sleep 3s
Type "minici run list demo"
Enter
Sleep 4s
Type "clear"
Enter

Type "# 4. Errors are explained, with a non-zero exit code"
Enter
Type "minici check run demo --step deploy; echo exit code $?"
Enter
Sleep 3s
Type "minici project add evil /etc/secrets"
Enter
Sleep 3s
Type "minici check run demo --commit abc"
Enter
Sleep 3s
Type "clear"
Enter

Type "# 5. Every command is a new process: the history is in SQLite"
Enter
Type "minici run show 1"
Enter
Sleep 4s

Type "# 6. Scheduled checks skip commits that were already checked"
Enter
Type "minici schedule set demo --every 30 && minici scheduler --once"
Enter
Sleep 4s
Type "clear"
Enter

Type "# 7. The checks"
Enter
Type "uv run ruff check . && uv run mypy && uv run pytest"
Enter
Sleep 12s
