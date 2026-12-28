# AGENTS.md

## Rules
- Never claim more than is true.
- Public repo: no secrets, tokens, hostnames, internal URLs or personal paths in code, fixtures, docs or commit messages. Machine-specific settings, such as `PHOTOCURATOR_DATA`, go in `.env.local`, which git ignores. The app doesn't read that file: load it in your shell.
- No personal information: names, email addresses, phone numbers or addresses. That includes photos and their metadata, such as GPS locations: tests generate their own photos. Allowed are copyright and author credits, and the commit author's name with a GitHub `noreply` address.
