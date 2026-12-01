# 0005. Projects are Live Sets; parsing and version storage

- **Status:** accepted
- **Date:** 2026-12-01

## Context

Findings from my real library (December 2026):

- 77 Live Sets, all saved with Live 12.1–12.4.
- One Ableton project folder ("1 Project") holds **73 different sets**. Ableton's project folder is a container for samples and many sets, not one song.
- Ableton keeps older versions as `Backup/<set name> [YYYY-MM-DD HHMMSS].als` (about 430 files).
- An `.als` file is gzip-compressed XML. A typical set is about 0.5 MB compressed and **about 12 MB uncompressed (~25×)**, with ~200,000 lines.
- The values the platform needs are stored in a stable way:
  - Tempo: `LiveSet/MainTrack/DeviceChain/Mixer/Tempo/Manual`
  - Time signature: `…/Mixer/TimeSignature/Manual`, encoded as `(numerator − 1) + 99 × log2(denominator)` (201 = 4/4)
  - Tracks: `LiveSet/Tracks/{MidiTrack, AudioTrack, GroupTrack, ReturnTrack}`, names in `Name/EffectiveName` and `Name/UserName`, on/off in `Mixer/Speaker`, volume as linear gain in `Mixer/Volume/Manual`
  - Devices: `DeviceChain/DeviceChain/Devices/*`. Plugins carry `PluginDesc/{Vst3PluginInfo, VstPluginInfo, AuPluginInfo}` with a name. Max for Live devices reference an `.amxd` file.
  - Clips: arrangement clips in `MainSequencer/…/ArrangerAutomation/Events`, session clips in `ClipSlotList`
  - Samples: `SampleRef/FileRef` with absolute path, relative path and original file size
  - Live 12 calls the master track `MainTrack`; older versions use `MasterTrack`.

## Decision

1. **A project in the platform is one Live Set (`.als` file).** The Ableton project folder is stored as an attribute so sets can be grouped by folder.
2. **Parsing:** `.als` files are untrusted input.
   - Compressed size limit 64 MB, decompressed size limit 256 MB (about 20× my largest real set), enforced while decompressing, so a zip bomb never fills memory.
   - XML is parsed with `defusedxml` (no DTDs, no entity expansion, no external references).
   - Free text (track, clip, device, locator names) is cut to 256 characters and control characters are removed at parse time.
   - Unknown or missing structure produces **parse warnings**, not a failure. One broken track must not hide the whole set.
   - Supports `MainTrack` and `MasterTrack`.
3. **Snapshots:** each parsed version is stored as a normalized, versioned JSON snapshot (Pydantic model), not as a copy of the `.als` file. Snapshots contain what later phases need: tracks, devices, clips (name, position, length), samples, locators, tempo, time signature, scale.
4. **Versions:**
   - Identified by the SHA-256 of the file content, so the same content is never stored twice (a backup and a later save can be identical).
   - Source is `save` (seen by the watcher) or `backup` (imported from `Backup/`). The time of a backup comes from its file name, the time of a save from the file's modification time.
   - On first registration, all existing backups of a set are imported, so history starts with the past, not with today.
5. **Watching:** configured root folders are scanned on start, then watched for changes. Events are debounced (2 s of quiet) because Ableton writes files in several steps. Symlinks and paths that resolve outside the roots are ignored. Files in `Backup/` folders are imported as backups of their set, never registered as projects of their own.

## Alternatives considered

| Option | Why not |
|---|---|
| Project = Ableton project folder | Wrong for my library: one folder holds 73 unrelated sets |
| Store copies of every `.als` | Duplicates Ableton's backups, costs space, and the platform only needs parsed data |
| Parse with `lxml` | Faster, but a compiled dependency; the standard library parser plus `defusedxml` handles 12 MB in well under a second |
| A separate parsing process with a timeout | The size limits already bound the parsing time; can be added later if a real case needs it |
| Fail on any unexpected structure | Ableton adds elements between versions; partial data with warnings is more useful |

## Consequences

- Test fixtures cannot be my real sets (private, and `.als` files are git-ignored). Tests build small synthetic sets in code with the same structure. A separate test checks the parser against the real library and runs only locally when it is pointed to a folder.
- If Ableton changes the format, warnings show up instead of crashes, and the snapshot schema version allows migrating stored data.
