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
    assert template_summary(changes) == [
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
    assert template_summary(changes) == [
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

    assert template_summary(diff_snapshots(BASE, new)) == [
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
    assert template_summary(diff_snapshots(BASE, silenced)) == [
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
    assert template_summary(changes) == [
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

    assert template_summary(diff_snapshots(BASE, new)) == ["Turned Pigments on 'Bass' off."]
    assert template_summary(diff_snapshots(new, BASE)) == ["Turned Pigments on 'Bass' on."]


def test_repeated_devices_are_counted() -> None:
    bass = BASE.tracks[2]
    more = bass.model_copy(update={"devices": (plugin("Pigments"), native("Echo"), native("Echo"))})
    new = BASE.model_copy(update={"tracks": (*BASE.tracks[:2], more)})

    assert template_summary(diff_snapshots(BASE, new)) == ["Added Echo (2x) on 'Bass'."]
    assert template_summary(diff_snapshots(new, BASE)) == ["Removed Echo (2x) from 'Bass'."]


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

    assert template_summary(diff_snapshots(BASE, new)) == [
        "Arrangement length changed from 16 to 36 beats.",
        "Arrangement on 'Kick': 2 clips added.",
        "Session clips on 'Bass' went from 2 to 5.",
    ]
    assert (
        template_summary(diff_snapshots(new, BASE))[1] == "Arrangement on 'Kick': 2 clips removed."
    )


def test_clip_moves_count_as_added_and_removed() -> None:
    kick = BASE.tracks[1]
    moved = kick.model_copy(
        update={"arrangement_clips": (Clip(name="k", start_beats=4, end_beats=20),)}
    )
    new = BASE.model_copy(update={"tracks": (BASE.tracks[0], moved, BASE.tracks[2])})

    assert template_summary(diff_snapshots(BASE, new))[-1] == (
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

    assert template_summary(diff_snapshots(BASE, new)) == [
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

    assert template_summary(diff_snapshots(empty, empty.model_copy(update={"scale_root": 0}))) == [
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

    assert template_summary(diff_snapshots(old, new)) == [
        "Moved track 'Kick' from group 'Drums' to group 'Perc'."
    ]
    ungrouped = LiveSetSnapshot(
        tracks=(*tracks[:2], tracks[2].model_copy(update={"group_id": None}))
    )
    assert template_summary(diff_snapshots(old, ungrouped)) == [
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

    assert template_summary(diff_snapshots(old, new)) == [
        "Renamed track '3-Pigments' to '3-Lead'.",
        "Renamed track 'Bass' to '2-Bass'.",
    ]
