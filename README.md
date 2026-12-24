# Video to Mannequin

**Turn a video clip into a faceless mannequin reference video. The moves, timing and camera stay; the person goes.**

[![License: MIT](https://img.shields.io/badge/license-MIT-green.svg)](LICENSE)

An agent skill for Claude Code, Codex, Cursor and others, made by [TryH3](https://tryh3.com). **The code is free and open
source. Generating a mannequin video uses our paid API:** Seedance through TryH3, about 25 credits for a 5-second clip.

A mannequin reference (also called a white model or grey-body video) gives an AI video model the performance without the
performer. Use it to put a new character into a dance, plan a scene, or share a move without showing who did it.

- **Your agent does the watching.** It reads the clip frame by frame and writes a timed prompt for it.
- **Several people, no mix-ups.** Each person can get a color, so the next model knows who is who.
- **Same length, original sound.** The result is trimmed to match the source, with and without audio.
- **Side-by-side check.** Every take comes with a sheet of source and mannequin frames at the same moments.
- **No surprise charges.** You see the exact price first, and a take can never cost more than you approved. A dropped
  connection does not charge twice, and failed generations are refunded.

## Install

**Claude Code**

```
/plugin marketplace add tryh3-com/mannequin-reference-video
/plugin install mannequin-reference-video@mannequin-reference-video
```

**Codex, Cursor, Gemini CLI and other agents**

```
npx skills add tryh3-com/mannequin-reference-video
```

You need Python 3.9 or newer and [FFmpeg](https://ffmpeg.org/download.html). There are no Python packages to install.

**Connect TryH3**

1. Sign in at [tryh3.com](https://tryh3.com) and [buy credits](https://tryh3.com/pricing). The Seedance models are open to
   accounts that have made any purchase.
2. Create a key under [Settings, API Keys](https://tryh3.com/settings/apikeys).
3. Set it as `TRYH3_API_KEY`, or save it in `~/.config/tryh3/api_key`. Do not paste it into the chat.

Then ask your agent:

> Turn dance.mp4 into a mannequin video.

> Make a mannequin reference from seconds 3 to 8. There are two people, so color them.

## Without an agent

```
git clone https://github.com/tryh3-com/mannequin-reference-video
cd mannequin-reference-video/skills/mannequin-reference-video
python3 mannequin.py cut dance.mp4 -o my-job --start 3 --end 8
# write my-job/prompt.txt; SKILL.md has a template
python3 mannequin.py quote my-job
python3 mannequin.py make  my-job --credits 25
```

## Models and price

| Option | Model | Longest clip | 5 s at 480p |
| --- | --- | --- | --- |
| `--model mini` (default) | Seedance 2.0 Mini | 15 s | 25 credits |
| `--model fast` | Seedance 2.0 Fast | 15 s | 48 credits |
| `--model pro` | Seedance 2.0 | 15 s | 60 credits |
| `--model 2.5` | Seedance 2.5 | 30 s | 87 credits |

Prices as of December 2026. Longer clips and higher resolutions cost more; `quote` always shows the current price.

## How it works

```mermaid
flowchart LR
  A[Your clip] --> B[FFmpeg cuts it and makes a frame sheet]
  B --> C[Agent writes a timed prompt]
  C --> D[Seedance on TryH3 makes the mannequin]
  D --> E[FFmpeg matches length and sound]
  E --> F[Agent compares it with the source]
```

Only the part you choose is uploaded to TryH3, without its sound. Cutting and checking happen on your computer.

## FAQ

**Will the first take be right?** Not always. AI video can miss a hand or a turn. One person, one shot and
5 to 8 seconds is the easiest case. The agent shows you what is off and asks before paying for another take.

**Is this motion capture?** No. You get a video, not BVH or FBX data.

**Can I use any video?** Use clips you made or have permission to use. Removing the face does not remove someone's rights
in the footage or the choreography.

**Can I use another provider?** The prompt template and the local tools work with any video model that takes a reference
video. The `quote` and `make` commands call TryH3 only.

## Contributing

Better prompts, tests on more kinds of movement and fixes are welcome. Run `python3 -m unittest discover tests` first; the
tests use a local stand-in server and spend nothing.

## License

[MIT](LICENSE). Made by [TryH3](https://tryh3.com).

For another take on the same idea, see [gnipbao/video-to-mannequin](https://github.com/gnipbao/video-to-mannequin).
