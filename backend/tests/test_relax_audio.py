"""The committed ambient loops match their manifest and the generator's limits. This reads container headers
and recorded check results only; it decodes nothing and says nothing about how the sounds feel to hear."""
import ast
import hashlib
import importlib.util
import json
import sys
from pathlib import Path

from app.relax.activities import SOUNDS

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "backend" / "scripts" / "relax_audio.py"
spec = importlib.util.spec_from_file_location("relax_audio", SCRIPT)
relax_audio = importlib.util.module_from_spec(spec)
spec.loader.exec_module(relax_audio)
MANIFEST = json.loads(relax_audio.MANIFEST.read_text(encoding="utf-8"))


def test_the_manifest_lists_every_sound_the_app_offers_and_nothing_else():
    assert [entry["id"] for entry in MANIFEST["sounds"]] == list(SOUNDS) == list(relax_audio.SOUNDS)
    assert sorted(path.name for path in relax_audio.OUT.glob("*.m4a")) == sorted(f"{name}.m4a" for name in SOUNDS)


def test_every_file_is_the_one_the_manifest_describes():
    for entry in MANIFEST["sounds"]:
        path = relax_audio.OUT / entry["file"]
        assert hashlib.sha256(path.read_bytes()).hexdigest() == entry["sha256"], entry["id"]
        info = relax_audio.container(path)
        assert info["brand"] == "M4A " and info["codec"] == "mp4a" and info["audio_object_type"] == 2, entry["id"]
        assert info["channels"] == 1 and info["sample_rate"] == 44_100
        assert info["frames"] == entry["frames"] == entry["seconds"] * 44_100
        assert info["priming"] == entry["priming"] and info["bytes"] == entry["bytes"]
        assert info["bytes"] <= relax_audio.LIMITS["max_bytes"]


def test_every_file_passed_the_generators_checks_after_decoding():
    assert MANIFEST["limits"] == json.loads(json.dumps(relax_audio.LIMITS))
    for entry in MANIFEST["sounds"]:
        decoded = entry["checks"]["decoded"]
        assert entry["checks"]["passed"] is True, entry["id"]
        assert decoded["decoded_samples"] == entry["frames"]
        info = relax_audio.container(relax_audio.OUT / entry["file"])
        assert relax_audio.problems(entry["id"], decoded, info) == [], entry["id"]


def test_every_sound_is_labelled_original_and_synthesized_and_not_yet_listened_to_by_default():
    for entry in MANIFEST["sounds"]:
        assert entry["origin"] == "synthesized" and "no recordings or samples" in entry["method"]
        assert "LICENSE" in entry["licence"] and entry["attribution_required"] is False
        assert entry["loops"] is True and entry["human_listening_review"]


def test_the_generator_needs_nothing_beyond_the_standard_library():
    tree = ast.parse(SCRIPT.read_text(encoding="utf-8"))
    imported = {alias.name.split(".")[0] for node in ast.walk(tree) if isinstance(node, ast.Import) for alias in node.names}
    imported |= {node.module.split(".")[0] for node in ast.walk(tree) if isinstance(node, ast.ImportFrom)}
    assert imported <= set(sys.stdlib_module_names), imported - set(sys.stdlib_module_names)


def test_the_container_reader_refuses_a_file_that_is_not_mpeg4_audio(tmp_path):
    fake = tmp_path / "rain.m4a"
    fake.write_bytes(b"\x00\x00\x00\x10ftypM4A \x00\x00\x00\x00")
    try:
        relax_audio.container(fake)
    except ValueError as error:
        assert "not an MPEG-4 audio file" in str(error)
    else:
        raise AssertionError("accepted a file with no audio track")
