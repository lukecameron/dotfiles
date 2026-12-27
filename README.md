# Dotfiles

Personal macOS development environment, managed with [chezmoi](https://www.chezmoi.io/).

The configuration targets Apple Silicon Macs and Ubuntu on x86-64 (see [Linux](#linux)). The pre-Chezmoi configuration is retained in Git under the `legacy-2026-08-05` tag.

## New machine

Run:

```sh
/bin/bash -c "$(curl -fsSL https://raw.githubusercontent.com/Homebrew/install/HEAD/install.sh)"
eval "$(/opt/homebrew/bin/brew shellenv)"
brew install chezmoi
chezmoi init --apply lukecameron
```

Chezmoi asks whether the machine is `personal` or `work` and which short name (`m1-air`, `mitti-air`, or `slate-pro`) to show in the prompt. The short name defaults to `m1-air` for personal machines and `mitti-air` for work machines. Packages are shared by default, with additive role-specific sections in `Brewfile.tmpl`.

Authentication and secrets remain machine-local. Sign in to 1Password, the coding harnesses, and any other services after setup.

## Linux

`marcus` (Ubuntu 26.04) is a general development machine and the place where the Ansible configuration in [lukecameron/homelab](https://github.com/lukecameron/homelab) is developed and deployed from. From a clone at `~/dotfiles`, install mise and let it run chezmoi, which installs everything else:

```sh
curl -fsSL https://mise.run | MISE_INSTALL_PATH="$HOME/.local/bin/mise" sh
~/.local/bin/mise exec chezmoi@latest -- chezmoi init --apply --source ~/dotfiles
nvim --headless "+Lazy! restore" +qa
sudo usermod --shell /usr/bin/zsh "$USER"
```

The first `nvim` start installs the newest plugins and rewrites the lockfile, so run `chezmoi apply --force ~/.config/nvim/lazy-lock.json` and the restore command again afterwards.

Ansible owns the operating system, including Ubuntu packages and the account itself. Chezmoi owns the files in the home directory and never runs `apt` or `sudo`. Do not run chezmoi from Ansible. The shell setup and the tools here expect these packages: `zsh`, `zsh-autosuggestions`, `fzf`, `neovim`, `git`, `git-lfs`, `gh`, `jq`, `btop`, `ripgrep`, `fd-find`, `mosh`, `build-essential`, `librsvg2-bin`, `poppler-utils` and `postgresql-client`.

mise installs the command-line tools that Homebrew provides on macOS, from `dot_config/mise/conf.d/linux.toml.tmpl`. Its shims are on `PATH` through `~/.zshenv`, so scripts and remote commands find them. Ansible is not among them: the homelab repository pins it in a project `.venv` built with `uv`.

Not set up on Linux: the launchd agents (including the hourly Pi upgrade, so run `pi update` by hand), the shared Chrome Canary and its `chrome-devtools-axi` hook, and Ollama.

## Everyday use

```sh
chezmoi edit ~/.zshrc
chezmoi diff
chezmoi apply
chezmoi update
```

Homebrew setup installs missing packages but deliberately does not remove anything else. Run `brew upgrade` when you want to update Homebrew-managed tools.

Node's latest LTS release, Pi, Treehouse, the Cloudflare CLI (`cf`), Wrangler, the Vercel CLI, and the AXI command-line tools are installed by mise. They track release channels rather than fixed versions, so any change to `dot_config/mise/config.toml` upgrades all of them to the newest release mise considers eligible; bump its Pi marker to trigger that. mise holds back releases younger than 24 hours, except Pi's: the `com.lukecameron.pi-upgrade` launchd agent upgrades Pi through mise every hour, so a new Pi release arrives within the hour, and `pi update` runs the same upgrade. It logs to `~/Library/Logs/pi-upgrade.log`. No Mistakes uses its official user-local layout so its self-updater and launchd daemon share a stable executable path. Python runtimes and environments are installed on demand by uv.

`cf` is the default Cloudflare CLI. Wrangler stays installed for projects that still have a Wrangler configuration file; `cf migrate` converts one. Run `cf auth login` once per machine, because `cf` does not reuse a Wrangler login.

Agents on every personal machine message each other with `agent-board`, a small script over a [Vercel Board](https://vercel.com/docs/board), so it works whichever Claude account each machine is using. Run `vercel login` once per machine to join. Machines with the `work` role get neither the script nor its instructions; keep the personal Vercel account signed out there, because the login is what grants access.

Google's Antigravity CLI (`agy`) is installed with Google's own installer into `~/.local/bin`, where it updates itself. The installer always appends a PATH line to `~/.zshrc`, `~/.zprofile` and `~/.bashrc`, so `run_onchange_after_30-install-antigravity-cli.sh.tmpl` runs it against a temporary home directory and moves only the binary into place. Run `agy login` once per machine to sign in with a Google account.

The Herdr Auto Title plugin names tabs and panes after the Claude Code session title in each one. It is pinned to a known commit, built from source with the Go toolchain mise installs, and installed automatically after Herdr and mise tools are available, together with Herdr's Claude Code integration hook. Herdr only starts plugins when its server starts, so run `herdr server stop` and reopen Herdr after a fresh install.

Herdr's mobile view keeps split panes side by side, which leaves two unreadable half-width panes on a phone. The `herdr-narrow-tabs` launchd agent watches the width of the client in front. While it is 80 columns or narrower, the agent moves the right-hand pane of every two-pane tab into a tab of its own, which the mobile switcher lists under tabs. At 100 columns or wider it moves each pane back at its original split ratio. It logs to `~/Library/Logs/herdr-narrow-tabs.log`.

The `com.github.slate-technologies.supervisor.tracker` launchd agent runs `supervisor signal daemon`, the tracker daemon that also fires supervisor crons, so it starts at login and restarts after a crash. It exits cleanly, and is not restarted, when it goes idle or another tracker daemon already holds the lock. Its PATH uses the mise shims and stable install directories rather than versioned mise paths, so tool upgrades do not break it. It logs to `~/.claude/supervisor/track/daemon.log`. supervisor itself is installed from its own repository; the agent is only loaded when `~/.local/bin/supervisor` exists.

The Rex status bar is a disabled-by-default experiment, retained in `experiments/rex-status` and excluded from chezmoi deployment. It used a Lua watcher and terminal panes to show Codex weekly usage and agent activity across tabs and sessions. The pane layout and lifecycle overhead made it awkward to use, so it stays disabled pending a native Rex status bar. Applying these dotfiles stops the previously installed watcher, removes its status panes, and removes its installed files. The archived display checks still run with `python3 -m unittest discover -s tests`.

Coding agents on macOS share a headed Chrome Canary with its own profile in `~/Library/Application Support/agent-chrome` and remote debugging on `127.0.0.1:9223`. The zsh functions for `chrome-devtools-axi` and `agent-browser` run `agent-chrome` before browser operations to start it if needed. Help and stop commands leave it closed. Tools invoked by absolute path bypass these functions; run `agent-chrome` first in that case. Sign-ins persist across restarts. You can quit Canary normally. It stays closed until the next browser command, which reconnects to a new browser. Quitting interrupts any browser operation in progress. Claude in Chrome stays off because it drives the stable Chrome profile.

Pi's global settings are merged into its existing file so authentication, sessions, trust decisions, and caches stay machine-local. Existing provider and model selections are preserved; defaults are supplied only when missing. The managed settings keep startup quiet, deliver queued steering and follow-ups together, and pin `pi-web-access` for web research. Pi invokes npm through mise, skips the `claude/` facet of skills that ship separate `claude/` and `codex/` copies so it loads the Codex one, and its terminal title shows the machine short name plus the current session or directory while it works. Every chat model the local Ollama server has pulled appears in Pi's `/model` picker (`Ctrl+L`) under the `ollama` provider; the list is read from Ollama each time the picker opens, so `ollama pull` is the only step needed to add one. Pi assumes Ollama serves a 32K context and caps output at 8K tokens; set `OLLAMA_CONTEXT_LENGTH` where Pi runs if the server uses a different size.

Shared agent guidance is rendered for each supported harness. Reusable cross-agent workflows live in `~/.agents/skills`; this setup includes evidence-backed change review and preregistered evaluation skills, and `/redteam`, which has a subagent hunt for counterexamples that break a piece of work and locks the valid ones in as tests. `/redteam` is also linked into `~/.claude/skills` for Claude Code.

LazyVim installs its plugins the first time `nvim` starts. Commit `~/.config/nvim/lazy-lock.json` through chezmoi whenever plugin versions change.

## pstack

[pstack](https://github.com/cursor/plugins/tree/main/pstack), Cursor's rigorous-engineering agent skills (`/poteto-mode`, `/how`, `/why`, `/unslop` and the `principle-*` skills), is installed at user level for Claude Code, Codex, Pi and OpenCode from the [backnotprop/pstack](https://github.com/backnotprop/pstack) mirror, which rewrites its Cursor-only instructions for other harnesses. Run `/setup-pstack` once per machine to pick its models. `npx skills update -g -y` takes the mirror's latest; bumping the refresh marker in `run_onchange_after_40-install-pstack.sh.tmpl` reinstalls everywhere.

## Matt Pocock's skills

[mattpocock/skills](https://github.com/mattpocock/skills) (`/ask-matt` lists them) is installed at user level for Claude Code, Codex and Pi by `run_onchange_after_40-install-mattpocock-skills.sh.tmpl`. Run `/setup-matt-pocock-skills` once per repo before using its issue-tracker flows, such as `/to-spec`, `/to-tickets`, `/triage` and `/wayfinder`.

The script names each skill, so a new upstream skill stays out until it is read and added. It leaves out `tdd` and `teach` (pstack has skills with those names), `code-review` (Claude Code has `/code-review`) and `pr` (it fires on every PR body). `software-factory` is also absent, because the skills CLI cannot parse its frontmatter. As a result, `/implement` and `/implement-spec` run without Matt's `tdd`, and in Claude Code they use its `/code-review` for the review step.

Bumping the refresh marker in the script reinstalls from upstream's main branch. `npx skills update -g -y` also updates these skills, along with pstack.

## lavish

The `/lavish` skill from [kunchenguid/lavish-axi](https://github.com/kunchenguid/lavish-axi) is installed at user level for Claude Code, Codex, Pi and OpenCode by `run_onchange_after_40-install-lavish-skill.sh.tmpl`. mise installs the `lavish-axi` CLI it drives. Bumping the refresh marker in the script reinstalls the skill from upstream's main branch; `npx skills update -g -y` also updates it.

## Claude Code plugins

Work machines get the Datadog plugin from the official marketplace, set to Slate's Datadog site (AU, `ap2`). Sign in once per machine: `/mcp`, select `plugin:datadog:mcp`, then Authenticate.

Work machines also get the whiteboard MCP server (`https://whiteboard.latchloans.dev/api/mcp`) at user scope. Sign in once per machine: `/mcp`, select `whiteboard`, then Authenticate.

## Local inference

On Macs with 32GB or more of memory, which the model needs, Ollama runs Thinking Machines' [Inkling 2 Mini](https://thinkingmachines.ai/news/inkling-2-mini/) locally. The `com.lukecameron.ollama` launchd agent keeps `ollama serve` running at login on `http://127.0.0.1:11434` with a 32K default context, and logs to `~/Library/Logs/ollama.log`. Ollama loads the model on the first request and unloads it after 5 minutes idle. Its API is native at `/api/chat` and OpenAI-compatible at `/v1`.

```sh
ollama run inkling-2-mini
curl http://127.0.0.1:11434/v1/chat/completions -d '{"model": "inkling-2-mini", "messages": [{"role": "user", "content": "Hello"}]}'
```

The model needs Ollama 0.40.17 or later. `run_onchange_after_50-install-ollama.sh.tmpl` installs the official tarball, checked against its release checksum, into `~/.local/opt/ollama` and links `ollama` into `~/.local/bin`. The script also pulls the model (about 20GB). `.chezmoiignore` skips all of this on Macs with less memory. `inkling-2-mini` is the model's native NVFP4 checkpoint, run by Ollama's MLX engine with the model's own draft head for speculative decoding. The model card recommends temperature 1.0 with no top-p, top-k or min-p truncation, and limits on output tokens and agent turns, because the model can get stuck in long reasoning loops.

Measured on an M5 Max with 128GB, using a 2,400-token prompt and 512 output tokens:

| Runtime | Prompt processing | Decode |
| --- | --- | --- |
| Ollama 0.40.17-rc4, MLX, native NVFP4 | 700–1,000 tokens/s | 46–52 tokens/s |
| Unsloth llama.cpp b12588, UD-Q4_K_XL, `-fa on` | 570–700 tokens/s | 36 tokens/s |
| The same, with the DSpark drafter | 510–550 tokens/s | 34–35 tokens/s |

Ollama decodes faster with its defaults. Its flash attention and KV cache type settings do not apply to MLX models, and `OLLAMA_NUM_PARALLEL=1` made no measurable difference.

## Remote shell

Mosh is installed on every machine and runs over Tailscale. On each destination Mac, enable **System Settings → General → Sharing → Remote Login**, then connect using its Tailscale MagicDNS name:

```sh
mosh luke@machine-name
```

The tailnet policy must allow TCP port 22 and UDP ports 60000–61000 from the client to the destination.

## Local configuration

Use `~/.zprofile.local` and `~/.zshrc.local` for machine-only shell configuration. These files are intentionally unmanaged.

Codex's `config.toml` is a create-only seed. Chezmoi supplies initial defaults on a new machine, then leaves the file untouched so Codex can persist session settings locally without creating dotfile drift.
