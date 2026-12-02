import pytest

from project_desk.als import (
    Clip,
    Device,
    DeviceKind,
    LiveSetSnapshot,
    Locator,
    MainTrack,
    Sample,
    TimeSignature,
    Track,
    TrackKind,
)
from project_desk.als.device_names import display_name
from project_desk.changes import ChangeKind, diff_snapshots, template_summary
from project_desk.changes.diff import Change, FactValue
from project_desk.changes.template import grouped_sentences, sentence


def sentences(changes: list[Change]) -> list[str]:
    """One sentence per change, to test the wording of each kind."""
    return [sentence(change) for change in changes]


def native(name: str, *, enabled: bool = True, children: tuple[Device, ...] = ()) -> Device:
    kind = DeviceKind.RACK if children else DeviceKind.NATIVE
    return Device(kind=kind, name=name, enabled=enabled, children=children)


def plugin(name: str) -> Device:
    return Device(kind=DeviceKind.PLUGIN, name=name, plugin_format="vst3", enabled=True)


def track(track_id: str, name: str, **fields: object) -> Track:
    return Track.model_validate({"id": track_id, "kind": TrackKind.MIDI, "name": name, **fields})


BASE = LiveSetSnapshot(
    tempo_bpm=120,
    time_signature=TimeSignature(numerator=4, denominator=4),
    scale_root=9,
    scale_name="Minor",
    tracks=(
        track("1", "Drums", kind=TrackKind.GROUP),
        track(
            "2",
            "Kick",
            group_id="1",
            volume_db=-6.0,
            devices=(native("Eq8"), native("Compressor2")),
            arrangement_clips=(Clip(name="k", start_beats=0, end_beats=16),),
        ),
        track("3", "Bass", devices=(plugin("Pigments"),), session_clip_count=2),
    ),
    main=MainTrack(volume_db=0.0, devices=(native("Limiter"),)),
    samples=(Sample(path="/s/kick.wav"),),
    locators=(Locator(name="Drop", time_beats=64),),
)


def kinds(old: LiveSetSnapshot, new: LiveSetSnapshot) -> list[ChangeKind]:
    return [change.kind for change in diff_snapshots(old, new)]


def test_identical_snapshots_have_no_changes() -> None:
    assert diff_snapshots(BASE, BASE) == []
    assert template_summary([]) == [
        "No structural changes (only things the parser does not read, e.g. automation)."
    ]


def test_set_level_changes() -> None:
    new = BASE.model_copy(
        update={
            "tempo_bpm": 124.5,
            "time_signature": TimeSignature(numerator=6, denominator=8),
            "scale_root": 2,
            "scale_name": None,
            "scale_index": 3,
        }
    )

    changes = diff_snapshots(BASE, new)

    assert [c.kind for c in changes] == [
        ChangeKind.TEMPO_CHANGED,
        ChangeKind.TIME_SIGNATURE_CHANGED,
        ChangeKind.SCALE_CHANGED,
    ]
    assert [c.id for c in changes] == ["c1", "c2", "c3"]
    assert sentences(changes) == [
        "Tempo changed from 120 to 124.5 BPM.",
        "Time signature changed from 4/4 to 6/8.",
        "Key changed from A Minor to D (scale 3).",
    ]


def test_tracks_added_removed_and_renamed() -> None:
    new = BASE.model_copy(
        update={
            "tracks": (
                BASE.tracks[0],
                BASE.tracks[1].model_copy(update={"name": "Kick 909"}),
                track("4", "Pad", kind=TrackKind.AUDIO, devices=(native("Reverb"),)),
            )
        }
    )

    changes = diff_snapshots(BASE, new)

    assert [(c.kind, c.track) for c in changes] == [
        (ChangeKind.TRACK_REMOVED, "Bass"),
        (ChangeKind.TRACK_RENAMED, "Kick 909"),
        (ChangeKind.TRACK_ADDED, "Pad"),
    ]
    assert changes[2].facts == {"track_kind": "audio", "devices": ["Reverb"]}
    assert sentences(changes) == [
        "Removed midi track 'Bass'.",
        "Renamed track 'Kick' to 'Kick 909'.",
        "Added audio track 'Pad'.",
    ]


def test_track_state_changes() -> None:
    kick = BASE.tracks[1]
    new = BASE.model_copy(
        update={
            "tracks": (
                BASE.tracks[0],
                kick.model_copy(update={"enabled": False, "frozen": True, "volume_db": -12.0}),
                BASE.tracks[2].model_copy(update={"group_id": "1"}),
            )
        }
    )

    assert sentences(diff_snapshots(BASE, new)) == [
        "Turned track 'Kick' off.",
        "Froze track 'Kick'.",
        "Fader on 'Kick' moved from -6.0 dB to -12.0 dB.",
        "Moved track 'Bass' from the top level to group 'Drums'.",
    ]
    back = new.model_copy(update={"tracks": BASE.tracks})
    assert kinds(new, back) == [
        ChangeKind.TRACK_ENABLED,
        ChangeKind.TRACK_UNFROZEN,
        ChangeKind.TRACK_VOLUME_CHANGED,
        ChangeKind.TRACK_REGROUPED,
    ]


def test_small_fader_moves_are_ignored_but_silence_is_not() -> None:
    kick = BASE.tracks[1]
    nudged = BASE.model_copy(
        update={
            "tracks": (BASE.tracks[0], kick.model_copy(update={"volume_db": -6.4}), BASE.tracks[2])
        }
    )
    silenced = BASE.model_copy(
        update={
            "tracks": (BASE.tracks[0], kick.model_copy(update={"volume_db": None}), BASE.tracks[2])
        }
    )

    assert diff_snapshots(BASE, nudged) == []
    assert sentences(diff_snapshots(BASE, silenced)) == [
        "Fader on 'Kick' moved from -6.0 dB to -inf dB."
    ]


def test_device_changes_use_display_names_and_ignore_reordering() -> None:
    kick = BASE.tracks[1]
    reordered = kick.model_copy(update={"devices": (native("Compressor2"), native("Eq8"))})
    changed = kick.model_copy(
        update={
            "devices": (
                native("Eq8", enabled=False),
                native("Eq8"),
                native("AudioEffectGroupDevice", children=(native("Saturator"),)),
            )
        }
    )

    assert (
        diff_snapshots(
            BASE, BASE.model_copy(update={"tracks": (BASE.tracks[0], reordered, BASE.tracks[2])})
        )
        == []
    )
    changes = diff_snapshots(
        BASE, BASE.model_copy(update={"tracks": (BASE.tracks[0], changed, BASE.tracks[2])})
    )
    assert sentences(changes) == [
        "Added Audio Effect Rack on 'Kick'.",
        "Added EQ Eight on 'Kick'.",
        "Added Saturator on 'Kick'.",
        "Removed Compressor from 'Kick'.",
    ]


def test_device_on_off_changes() -> None:
    bass = BASE.tracks[2]
    off = bass.model_copy(
        update={"devices": (plugin("Pigments").model_copy(update={"enabled": False}),)}
    )
    new = BASE.model_copy(update={"tracks": (*BASE.tracks[:2], off)})

    assert sentences(diff_snapshots(BASE, new)) == ["Turned Pigments on 'Bass' off."]
    assert sentences(diff_snapshots(new, BASE)) == ["Turned Pigments on 'Bass' on."]


def test_repeated_devices_are_counted() -> None:
    bass = BASE.tracks[2]
    more = bass.model_copy(update={"devices": (plugin("Pigments"), native("Echo"), native("Echo"))})
    new = BASE.model_copy(update={"tracks": (*BASE.tracks[:2], more)})

    assert sentences(diff_snapshots(BASE, new)) == ["Added Echo (2x) on 'Bass'."]
    assert sentences(diff_snapshots(new, BASE)) == ["Removed Echo (2x) from 'Bass'."]


def test_clip_changes_and_arrangement_length() -> None:
    kick = BASE.tracks[1]
    clips = (
        Clip(name="k", start_beats=0, end_beats=16),
        Clip(name="k", start_beats=16, end_beats=32),
        Clip(name="fill", start_beats=32, end_beats=36),
    )
    new = BASE.model_copy(
        update={
            "tracks": (
                BASE.tracks[0],
                kick.model_copy(update={"arrangement_clips": clips}),
                BASE.tracks[2].model_copy(update={"session_clip_count": 5}),
            )
        }
    )

    assert sentences(diff_snapshots(BASE, new)) == [
        "Arrangement length changed from 16 to 36 beats.",
        "Arrangement on 'Kick': 2 clips added.",
        "Session clips on 'Bass' went from 2 to 5.",
    ]
    assert sentences(diff_snapshots(new, BASE))[1] == "Arrangement on 'Kick': 2 clips removed."


def test_clip_moves_count_as_added_and_removed() -> None:
    kick = BASE.tracks[1]
    moved = kick.model_copy(
        update={"arrangement_clips": (Clip(name="k", start_beats=4, end_beats=20),)}
    )
    new = BASE.model_copy(update={"tracks": (BASE.tracks[0], moved, BASE.tracks[2])})

    assert sentences(diff_snapshots(BASE, new))[-1] == (
        "Arrangement on 'Kick': 1 clip added, 1 clip removed."
    )


def test_main_samples_and_locators() -> None:
    new = BASE.model_copy(
        update={
            "main": MainTrack(volume_db=-3.0, devices=(native("Limiter"), native("Eq8"))),
            "samples": (Sample(path="/s/snare.wav"), Sample(path="/s/hat.wav")),
            "locators": (Locator(name="Drop", time_beats=96), Locator(name="Intro", time_beats=0)),
        }
    )

    assert sentences(diff_snapshots(BASE, new)) == [
        "Main fader moved from 0 dB to -3.0 dB.",
        "Added EQ Eight on 'Main'.",
        "2 samples added.",
        "1 sample removed.",
        "Added locator 'Drop' at beat 96.",
        "Added locator 'Intro' at beat 0.",
        "Removed locator 'Drop' at beat 64.",
    ]
    added = diff_snapshots(BASE, new)[2]
    assert added.facts == {"count": 2, "names": ["hat.wav", "snare.wav"]}


def test_tempo_and_signature_appearing_or_disappearing() -> None:
    empty = LiveSetSnapshot()

    assert sentences(diff_snapshots(empty, empty.model_copy(update={"scale_root": 0}))) == [
        "Key changed from none to C."
    ]


def test_group_changes_between_groups() -> None:
    tracks = (
        track("1", "Drums", kind=TrackKind.GROUP),
        track("5", "Perc", kind=TrackKind.GROUP),
        track("2", "Kick", group_id="1"),
    )
    old = LiveSetSnapshot(tracks=tracks)
    new = LiveSetSnapshot(tracks=(*tracks[:2], tracks[2].model_copy(update={"group_id": "5"})))

    assert sentences(diff_snapshots(old, new)) == [
        "Moved track 'Kick' from group 'Drums' to group 'Perc'."
    ]
    ungrouped = LiveSetSnapshot(
        tracks=(*tracks[:2], tracks[2].model_copy(update={"group_id": None}))
    )
    assert sentences(diff_snapshots(old, ungrouped)) == [
        "Moved track 'Kick' from group 'Drums' to the top level."
    ]


def test_display_names_fall_back_to_the_internal_name() -> None:
    assert display_name("Eq8") == "EQ Eight"
    assert display_name("SomeFutureDevice") == "SomeFutureDevice"


def test_automatic_track_renumbering_is_not_a_rename() -> None:
    old = LiveSetSnapshot(
        tracks=(
            track("7", "22-Around The Corner Kit"),
            track("8", "3-Pigments"),
            track("9", "Bass"),
        )
    )
    new = LiveSetSnapshot(
        tracks=(track("7", "17-Around The Corner Kit"), track("8", "3-Lead"), track("9", "2-Bass"))
    )

    assert sentences(diff_snapshots(old, new)) == [
        "Renamed track '3-Pigments' to '3-Lead'.",
        "Renamed track 'Bass' to '2-Bass'.",
    ]


# Grouped sentences (one per kind of change)


def ch(cid: str, kind: ChangeKind, track: str | None = None, **facts: FactValue) -> Change:
    return Change(id=cid, kind=kind, track=track, facts=facts)


def test_real_diff_is_grouped_with_totals_from_code() -> None:
    # The diff from the "5 tracks added" summary in real use.
    changes = [
        ch("c1", ChangeKind.ARRANGEMENT_CLIPS_CHANGED, "resampling", added=0, removed=2),
        ch("c2", ChangeKind.ARRANGEMENT_CLIPS_CHANGED, "drone", added=0, removed=1),
        ch("c3", ChangeKind.TRACK_ADDED, "dronelayer", track_kind="midi", devices=["Pigments"]),
        ch("c4", ChangeKind.ARRANGEMENT_CLIPS_CHANGED, "lead", added=1, removed=1),
        ch("c5", ChangeKind.TRACK_ENABLED, "tom"),
        ch("c6", ChangeKind.TRACK_ADDED, "bell", track_kind="midi", devices=[]),
        ch("c7", ChangeKind.TRACK_ADDED, "Vox", track_kind="audio", devices=[]),
    ]

    assert grouped_sentences(changes) == [
        (
            "Arrangement clips on 3 tracks, 1 added and 4 removed: 'resampling' 2 removed, "
            "'drone' 1 removed, 'lead' 1 added and 1 removed.",
            ["c1", "c2", "c4"],
        ),
        ("Added 2 midi tracks: 'dronelayer' and 'bell'; 1 audio track: 'Vox'.", ["c3", "c6", "c7"]),
        ("Turned track 'tom' on.", ["c5"]),
    ]


@pytest.mark.parametrize(
    ("changes", "expected"),
    [
        (
            [ch("a", ChangeKind.TRACK_DISABLED, "A"), ch("b", ChangeKind.TRACK_DISABLED, "B")],
            "Turned 2 tracks off: 'A' and 'B'.",
        ),
        (
            [
                ch("a", ChangeKind.TRACK_REGROUPED, "A", from_group=None, to_group="LOWS"),
                ch("b", ChangeKind.TRACK_REGROUPED, "B", from_group=None, to_group="LOWS"),
                ch("c", ChangeKind.TRACK_REGROUPED, "C", from_group="LOWS", to_group="DRUMS"),
            ],
            "Moved 2 tracks from the top level to group 'LOWS': 'A' and 'B'; "
            "1 track from group 'LOWS' to group 'DRUMS': 'C'.",
        ),
        (
            [
                ch("a", ChangeKind.TRACK_ADDED, "Violin", track_kind="audio", devices=[]),
                ch("b", ChangeKind.TRACK_ADDED, "Violin", track_kind="audio", devices=[]),
                ch("c", ChangeKind.TRACK_ADDED, "Kick", track_kind="audio", devices=[]),
            ],
            "Added 3 audio tracks: 'Violin' (2 tracks) and 'Kick'.",
        ),
        (
            [
                ch("a", ChangeKind.ARRANGEMENT_CLIPS_CHANGED, "Violin", added=3, removed=0),
                ch("b", ChangeKind.ARRANGEMENT_CLIPS_CHANGED, "Violin", added=1, removed=4),
            ],
            "Arrangement clips on 2 tracks, 4 added and 4 removed: "
            "'Violin' (2 tracks) 4 added and 4 removed.",
        ),
        (
            [ch("a", ChangeKind.TRACK_ENABLED, "A"), ch("b", ChangeKind.TRACK_ENABLED, "B")],
            "Turned 2 tracks on: 'A' and 'B'.",
        ),
        (
            [ch("a", ChangeKind.TRACK_FROZEN, "A"), ch("b", ChangeKind.TRACK_FROZEN, "B")],
            "Froze 2 tracks: 'A' and 'B'.",
        ),
        (
            [ch("a", ChangeKind.TRACK_UNFROZEN, "A"), ch("b", ChangeKind.TRACK_UNFROZEN, "B")],
            "Unfroze 2 tracks: 'A' and 'B'.",
        ),
        (
            [
                ch("a", ChangeKind.TRACK_REMOVED, "A", track_kind="audio"),
                ch("b", ChangeKind.TRACK_REMOVED, "B", track_kind="audio"),
            ],
            "Removed 2 audio tracks: 'A' and 'B'.",
        ),
        (
            [
                ch("a", ChangeKind.TRACK_RENAMED, "B", **{"from": "A", "to": "B"}),
                ch("b", ChangeKind.TRACK_RENAMED, "D", **{"from": "C", "to": "D"}),
            ],
            "Renamed 2 tracks: 'A' to 'B' and 'C' to 'D'.",
        ),
        (
            [
                ch("a", ChangeKind.TRACK_VOLUME_CHANGED, "A", from_db=-6.0, to_db=-9.0),
                ch("b", ChangeKind.TRACK_VOLUME_CHANGED, "B", from_db=0.0, to_db=None),
            ],
            "Faders moved on 2 tracks: 'A' -6.0 dB to -9.0 dB, 'B' 0 dB to -inf dB.",
        ),
        (
            [
                ch("a", ChangeKind.DEVICE_ADDED, "Bass", device="EQ Eight", count=1),
                ch("b", ChangeKind.DEVICE_ADDED, "Bass", device="Echo", count=2),
                ch("c", ChangeKind.DEVICE_ADDED, "Lead", device="Roar", count=1),
            ],
            "Added 4 devices: on 'Bass' EQ Eight and Echo (2x); on 'Lead' Roar.",
        ),
        (
            [
                ch("a", ChangeKind.DEVICE_REMOVED, "Bass", device="EQ Eight", count=1),
                ch("b", ChangeKind.DEVICE_REMOVED, "Lead", device="Roar", count=1),
            ],
            "Removed 2 devices: from 'Bass' EQ Eight; from 'Lead' Roar.",
        ),
        (
            [
                ch("a", ChangeKind.DEVICE_ENABLED, "Bass", device="Echo"),
                ch("b", ChangeKind.DEVICE_ENABLED, "Lead", device="Roar"),
            ],
            "Turned 2 devices on: Echo on 'Bass' and Roar on 'Lead'.",
        ),
        (
            [
                ch("a", ChangeKind.DEVICE_DISABLED, "Bass", device="Echo"),
                ch("b", ChangeKind.DEVICE_DISABLED, "Lead", device="Roar"),
            ],
            "Turned 2 devices off: Echo on 'Bass' and Roar on 'Lead'.",
        ),
        (
            [
                ch("a", ChangeKind.SESSION_CLIPS_CHANGED, "A", **{"from": 1, "to": 3}),
                ch("b", ChangeKind.SESSION_CLIPS_CHANGED, "B", **{"from": 2, "to": 0}),
            ],
            "Session clips changed on 2 tracks: 'A' 1 to 3, 'B' 2 to 0.",
        ),
        (
            [
                ch("a", ChangeKind.LOCATOR_ADDED, name="Drop", time_beats=64.0),
                ch("b", ChangeKind.LOCATOR_ADDED, name="Intro", time_beats=0.0),
            ],
            "Added 2 locators: 'Drop' at beat 64 and 'Intro' at beat 0.",
        ),
        (
            [
                ch("a", ChangeKind.LOCATOR_REMOVED, name="Drop", time_beats=64.0),
                ch("b", ChangeKind.LOCATOR_REMOVED, name="Outro", time_beats=256.0),
            ],
            "Removed 2 locators: 'Drop' at beat 64 and 'Outro' at beat 256.",
        ),
        (
            [
                ch("a", ChangeKind.SAMPLES_ADDED, count=2, names=["a.wav", "b.wav"]),
                ch("b", ChangeKind.SAMPLES_ADDED, count=1, names=["c.wav"]),
            ],
            "2 samples added. 1 sample added.",
        ),
    ],
)
def test_each_kind_groups_into_one_sentence(changes: list[Change], expected: str) -> None:
    assert grouped_sentences(changes) == [(expected, [c.id for c in changes])]


def test_grouping_is_lossless_on_a_large_diff() -> None:
    changes = diff_snapshots(BASE, BASE.model_copy(update={"tracks": (), "locators": ()}))
    changes += [ch(f"x{i}", ChangeKind.TRACK_DISABLED, f"T{i}") for i in range(40)]

    grouped = grouped_sentences(changes)
    ids = [cid for _text, group in grouped for cid in group]

    assert sorted(ids) == sorted(change.id for change in changes)  # each change exactly once
    for change in changes:
        text = next(text for text, group in grouped if change.id in group)
        if change.track:
            assert change.track in text
    assert template_summary(changes) == [text for text, _ids in grouped]
