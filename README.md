# i.prep 2 skill for Claude

A [Claude skill](https://www.anthropic.com/news/skills) for the Veon Scientific i.prep® 2
liquid-handling instrument. With it installed, Claude can:

- write protocol scripts for the instrument, and check them against what its script sandbox accepts
- dry-run a script on an instrument on your network, and read the result
- explain an error code or a failed run, and say what to do about it
- use the instrument's REST and WebSocket APIs

## Versions

Each release of this skill is built from one release of the instrument software and carries
the same version number. The current skill is built for:

<!-- versions -->
| Instrument software | REST API | Scripting API | Events |
| --- | --- | --- | --- |
| 1.0.0-rc13 | 0.41.0 | 0.23.0 | 4.0.0 |
<!-- /versions -->

`GET /api/v1/system/info` reports what an instrument runs. If the scripting API version differs
from the one above, install the release of this skill that matches your instrument.

## Install

### Claude Code

Add this repository as a plugin marketplace, then install the skill from it:

```
/plugin marketplace add veonscientific/iprep2-skill
/plugin install iprep2@veon-scientific
```

### Claude desktop app and claude.ai

1. Download `iprep2-skill-<version>.zip` from the
   [Releases](https://github.com/veonscientific/iprep2-skill/releases) page.
2. In Claude, open **Settings**, go to the skills section, and upload the zip.

## What is in it

| Path | Contents |
| --- | --- |
| `iprep2/SKILL.md` | What Claude reads first: how to write, run and diagnose a protocol script |
| `iprep2/references/` | The scripting API, the script sandbox, error codes, and the REST and WebSocket contracts |
| `iprep2/scripts/iprep.py` | A command-line client that runs a script on an instrument. It needs only Python 3.9 or later |

## Safety

The i.prep 2 is a physical machine. The skill tells Claude to ask before every real run and
before anything else that moves the instrument, and `iprep.py real-run` refuses to start
without `--confirm`. A dry run moves nothing. Read what a run will do before you agree to it,
and keep the instrument's API on your lab network.

## Documentation and support

- Documentation: https://docs.veonscientific.com
- Labware library: https://labware.veonscientific.com
- Support: contact Veon Scientific through https://veonscientific.com

## Licence

[MIT](LICENSE).

## Changes

The files here are generated from the instrument software. Changes made in this repository
are overwritten by the next release, so send corrections to Veon Scientific instead.
