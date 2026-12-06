# Claude Code Wrapped

Your year in Claude Code, as a Spotify-Wrapped-style carousel you can post.

One command reads your local Claude Code history and renders 17 slides at **1080×1350** (the 4:5 size that works on Instagram and LinkedIn), plus a **PDF** ready for a LinkedIn document post.

![Sample carousel](docs/preview.png)

*Sample data shown. Yours will be built from your own history.*

## Quick start

```bash
git clone https://github.com/rhowe21/claude-code-wrapped.git
cd claude-code-wrapped
python3 wrapped.py --handle @yourhandle
```

Your slides land in `out/`:

- `out/01.png` … `out/17.png`: post these as an Instagram carousel
- `out/claude-code-wrapped-2026.pdf`: upload this to LinkedIn as a document
- `out/stats.json`: the numbers behind every slide

**Requirements:** Python 3.8+ (standard library only) and Google Chrome or Chromium. Installing Pillow (`pip install pillow`) gives pixel-exact crops on Linux and Windows if your Chrome isn't the headless shell.

No Claude Code history yet? `python3 wrapped.py --sample` renders the demo.

## What's in it

| Slide | Stat |
|---|---|
| Day one | Your first command of the year |
| Sessions · Messages | Total sessions, messages and tool calls |
| Busiest month | Monthly bar chart |
| Peak hour · peak day | When you build the most |
| Top tools | Bash, Read, Edit… and your most-used connectors |
| Top projects | By tool calls, per working folder |
| Top genres | Every MCP connector you used |
| Top artist | Your most-used Claude model |
| Built | Lines of code, files written, edits |
| Tokens | Tokens processed, translated into novels |
| Milestones | First subagent, first connector, busiest day, longest streak… |
| Biggest week | Your busiest seven days |
| Personality | Terminal Wizard, Code Sculptor, Connector Collector, Deep Diver, Researcher, Agent Architect or Night Owl |
| Fun facts | Longest prompt, longest session, streak, favorite skill |

Slides with no data, like connectors if you've never used one, are skipped.

## Privacy

Everything runs on your machine. The script reads `~/.claude/` and writes PNGs. It makes no network requests, collects no telemetry, and uploads nothing.

**Review before you post.** Project names come from your folder names, and the "Day one" slide shows the first thing you typed. Use a config file to clean those up.

## Customize

```bash
cp examples/config.example.json my-config.json
python3 wrapped.py --config my-config.json
```

```json
{
  "handle": "@yourhandle",
  "rename": { "acme-internal-portal": "Major client web build" },
  "hide_projects": ["secret-thing"],
  "hide_first_command": false,
  "milestones": [{ "date": "2026-07-19", "label": "First agent runs on its own" }],
  "week_note": "Shipped the big migration, then took a week off.",
  "outro": "What did you build this year? Tell me below."
}
```

Other flags:

- `--year 2025`: pick a different year (default: the current one)
- `--out folder`: choose where the slides go
- `--json-only`: print the stats without rendering
- `--stats out/stats.json`: re-render from a saved, hand-edited stats file

Want a different look? All styling lives in `template.html`.

## How the numbers work

- **Transcripts:** `~/.claude/projects/**/*.jsonl` supply tools, projects, lines of code, models, prompts and hours.
- **Older history:** Claude Code deletes old transcripts after a while (`cleanupPeriodDays`, 30 days by default). `~/.claude/stats-cache.json` keeps daily totals for older days, so sessions, messages and the busiest month still cover the full year. Slides that need transcript detail say "since <date>".
- **Counts include automation:** sessions include headless runs (`claude -p`, scheduled agents), not only the times you typed.
- **Estimates:** "Novels" assumes 0.75 words per output token and 90,000 words per novel.

## Credits

Built by [Rob Howe](https://github.com/rhowe21) with Claude Code. Fonts: [Montserrat](https://github.com/JulietaUla/Montserrat) and [IBM Plex Mono](https://github.com/IBM/plex), both under the SIL Open Font License (see `fonts/`).

Not affiliated with Anthropic or Spotify.

If you post yours, star the repo or open an issue with a link. I'd love to see it.

MIT licensed.
