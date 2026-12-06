# mp4-layout-check

Find out why an MP4 or MOV file will not play or stream: missing or late `moov`, broken box sizes, and chunk offsets that point outside the media data.

[![Checks](https://github.com/bde-labs/mp4-layout-check/actions/workflows/checks.yml/badge.svg)](https://github.com/bde-labs/mp4-layout-check/actions/workflows/checks.yml) ![Python 3.9+](https://img.shields.io/badge/python-3.9%2B-blue) ![Zero Dependencies](https://img.shields.io/badge/dependencies-none-brightgreen) ![MIT License](https://img.shields.io/badge/license-MIT-green)

This engineering demo reads the box layout of MP4 and MOV files and checks track tables and chunk offsets. It checks structure only. It never decodes video, writes or repairs a file, or uses the network.

## Quickstart

Run directly with `uvx` or install with `pipx` (Python 3.9+, zero dependencies):

```sh
# Run without installing
uvx --from git+https://github.com/bde-labs/mp4-layout-check mp4-layout-check video.mp4

# Or install as a CLI command
pipx install git+https://github.com/bde-labs/mp4-layout-check
mp4-layout-check --json video.mp4

# Or clone the repository, generate the samples, and run the module on them
git clone https://github.com/bde-labs/mp4-layout-check.git && cd mp4-layout-check
python3 -B -m tests.samplegen samples   # writes the 8 made-up .mp4/.mov samples
python3 -B -m mp4_layout_check samples/fast.mp4
python3 -B -m mp4_layout_check samples/trunc-no-moov.mp4
bash check
```

Example output for `python3 -B -m mp4_layout_check samples/trunc-no-moov.mp4` (exit status 1; `samples/fast.mp4` reports `faststart info` and exits 0):

```text
samples/trunc-no-moov.mp4 no-moov error: no moov box: a player cannot find the track tables (FFmpeg reports "moov atom not found")
samples/trunc-no-moov.mp4 ftyp info: major brand isom, minor version 512, compatible brands isom iso2 avc1 mp41
samples/trunc-no-moov.mp4 box index=0 type=ftyp offset=0 size=32 header=8
samples/trunc-no-moov.mp4 box index=1 type=free offset=32 size=8 header=8
samples/trunc-no-moov.mp4 box index=2 type=mdat offset=40 size=2408 header=8
```

## Usage and exit codes

Run from the project directory with Python 3.9 or newer, after `python3 -B -m tests.samplegen samples`:

```sh
python3 -B -m mp4_layout_check samples/base.mp4
python3 -B -m mp4_layout_check --json samples/base.mp4 samples/fast.mp4
bash check
```

Text output lists findings, then top-level boxes, then tracks for each input file. Unknown track fields appear as `-`. JSON output is an object with a `files` array; each entry has `file`, `findings`, `boxes`, and `tracks`. Unknown fields are `null`. Files appear in argument order. All inputs are checked before any output is printed.

Exit code 0 means no error findings, 1 means at least one error finding, and 2 means an input or argument error.

## Findings

Findings use these codes and severities:

| Code | Severity | Meaning |
| --- | --- | --- |
| `box-size` | error | A box size is smaller than its header, or an extended header is incomplete. |
| `box-overflow` | warning | A box claims more bytes than remain in its parent. |
| `trailing-bytes` | warning | Remaining bytes do not form a box header. |
| `no-moov` | error | No top-level movie box was found. |
| `moov-last` | warning | The movie box follows the first media data box. |
| `faststart` | info | The movie box precedes media data and checked offsets are inside media payloads. |
| `fragmented` | info | A movie fragment is present; chunk-offset checks are skipped. |
| `ftyp-not-first` | warning | The first box is not a file type box. |
| `ftyp` | info | File type brands and minor version. |
| `bad-box` | warning | A field box is too short or has an unsupported version. |
| `stco-outside-mdat` | error | A chunk offset falls outside every media data payload. |
| `no-mvhd` | warning | A non-fragmented movie has no movie header. |
| `duration-zero` | warning | The movie duration is zero without fragments. |
| `no-trak` | error | A non-fragmented movie has no tracks. |

The samples are made-up box files built by `tests/samplegen.py` with filler bytes; they contain no real video. The repository stores only the expected outputs (`samples/*.expected`); run `python3 -B -m tests.samplegen samples` to write the binary samples, and `bash check` generates them in a temporary directory.

Reader behavior comes from FFmpeg only: `libavformat/mov.c` describes size 1, size 0, clamping, and the "moov atom not found" diagnostic. The [FFmpeg formats documentation](https://ffmpeg.org/ffmpeg-formats.html) describes `+faststart` and fragmented files. Measurements with FFmpeg 7.1.5 on generated test clips were re-run with FFmpeg 6.1.1: cut-off and size-0 layouts give "moov atom not found"; the hand-moved map gives "Invalid NAL unit size". FFmpeg accepts size 1, a `moov` 100 bytes too long, and 64 trailing zero bytes. ISO/IEC 14496-12 and Apple's QuickTime text were not read.

## Contributing

Bug reports and new generated box-layout samples are welcome. Open an issue at https://github.com/bde-labs/mp4-layout-check/issues or start a conversation at https://github.com/bde-labs/mp4-layout-check/discussions. Run `bash check` before you send a pull request.
