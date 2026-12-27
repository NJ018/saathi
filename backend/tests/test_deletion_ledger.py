"""The account-deletion ledger file, format v2 (app.services.deletion_ledger): the header and hash chain, private
durable appends that never create a ledger, what a crash can leave and how the watermark judges it, every way
verification fails, compaction that keeps continuity with the watermark (interrupted, or out of disk), many
writers at once, and adopting a v1 ledger. Synthetic IDs only."""
import json
import os
import threading
from datetime import datetime, timedelta, timezone
from uuid import uuid4

import pytest

from app.db.models import utcnow
from app.services import deletion_ledger
from app.services.deletion_ledger import (Ledger, LedgerCorrupt, LedgerUnavailable, Placement, decode, fold, genesis,
                                          line_text, parse, read_v1, verify)
from app.services.ledger_admin import _adopt_file


@pytest.fixture
def folder(tmp_path):
    path = tmp_path / "private"
    path.mkdir(mode=0o700)
    os.chmod(path, 0o700)
    return path


@pytest.fixture
def book(folder):
    ledger = Ledger(folder / "deletions.log")
    ledger.init_sync("test-deployment", require_mount=False)
    return ledger


def v1_line(event, deletion, account, at, status=None):
    record = {"v": 1, "event": event, "deletion": deletion, "account": account, "at": at.isoformat(timespec="seconds")}
    if status:
        record["status"] = status
    body = json.dumps(record, separators=(",", ":"), sort_keys=True)
    return f"{body}\t{deletion_ledger._checksum(body)}\n"


# --- Format --------------------------------------------------------------------------------------------------

def test_a_new_ledger_is_a_private_header_and_its_appends_chain_with_no_content(book):
    header = parse(book.path.read_bytes()).header
    assert header["type"] == "header" and header["deployment"] == "test-deployment"
    assert header["base"] == {"seq": 0, "hash": genesis(header["ledger"])}
    deletion = str(uuid4())
    first = book.append_sync("intent", deletion, "supabase:synthetic", utcnow(), "f" * 64)
    second = book.append_sync("accepted", deletion, "supabase:synthetic", utcnow(), "f" * 64)
    assert (first[0], second[0]) == (1, 2)
    lines = book.path.read_text().splitlines()
    records = [decode(line) for line in lines]
    assert records[1]["prev"] == genesis(header["ledger"]) and records[2]["prev"] == first[1]
    assert set(records[1]) == {"v", "type", "seq", "prev", "event", "deletion", "account", "at", "status"}
    assert "@" not in book.path.read_text(), "ids, times and the token's hash only"
    for path in (book.path, book.marker_path):
        assert oct(path.stat().st_mode & 0o777) == "0o600"
    with pytest.raises(ValueError):
        book.append_sync("anything", str(uuid4()), "supabase:a", utcnow())


def test_a_ledger_is_never_created_or_overwritten_except_by_init(folder):
    ledger = Ledger(folder / "deletions.log")
    with pytest.raises(LedgerUnavailable) as missing:
        ledger.append_sync("intent", str(uuid4()), "supabase:a", utcnow())
    assert missing.value.reason == "ledger_missing" and not ledger.path.exists()
    with pytest.raises(LedgerUnavailable):
        ledger.check()
    assert not ledger.path.exists(), "checking never creates it"
    ledger.init_sync("first", require_mount=False)
    before = ledger.path.read_bytes()
    with pytest.raises(FileExistsError):
        ledger.init_sync("second", require_mount=False)
    ledger.path.unlink()
    with pytest.raises(FileExistsError, match="marker"):
        ledger.init_sync("second", require_mount=False)        # a marker without its ledger: refused too
    assert not ledger.path.exists() and before


def test_init_needs_a_private_folder_and_a_mount_when_asked(folder, tmp_path, monkeypatch):
    open_folder = tmp_path / "open"
    open_folder.mkdir()
    os.chmod(open_folder, 0o777)
    with pytest.raises(LedgerCorrupt, match="ledger_permissions"):
        Ledger(open_folder / "deletions.log").init_sync("d", require_mount=False)
    with pytest.raises(LedgerCorrupt, match="volume_not_mounted"):
        Ledger(folder / "deletions.log").init_sync("d", require_mount=True)
    linked = tmp_path / "linked"
    linked.symlink_to(folder)
    with pytest.raises(LedgerCorrupt, match="ledger_path_unsafe"):
        Ledger(linked / "deletions.log").init_sync("d", require_mount=False)
    monkeypatch.setattr(deletion_ledger.os.path, "ismount", lambda path: str(path) == str(folder))
    Ledger(folder / "deletions.log").init_sync("d", require_mount=True)


def test_place_checks_catch_permissions_links_markers_and_missing_files(book, tmp_path):
    header = parse(book.path.read_bytes()).header
    placement = Placement(require_mount=False, ledger_id=header["ledger"])
    book.check_place(placement)
    book.path.chmod(0o640)
    with pytest.raises(LedgerCorrupt, match="ledger_permissions"):
        book.check_place(placement)
    book.path.chmod(0o600)
    with pytest.raises(LedgerCorrupt, match="marker_mismatch"):
        book.check_place(Placement(require_mount=False, ledger_id=str(uuid4())))
    with pytest.raises(LedgerCorrupt, match="volume_not_mounted"):
        book.check_place(Placement(require_mount=True, ledger_id=header["ledger"]))
    book.marker_path.chmod(0o644)
    with pytest.raises(LedgerCorrupt, match="marker_mismatch"):
        book.check_place(placement)
    book.marker_path.chmod(0o600)
    moved = tmp_path / "moved.log"
    book.path.rename(moved)
    book.path.symlink_to(moved)
    with pytest.raises(LedgerCorrupt, match="ledger_permissions"):
        book.check_place(placement)
    book.path.unlink()
    with pytest.raises(LedgerCorrupt, match="ledger_missing"):
        book.check_place(placement)


# --- Damage, crashes and the watermark -----------------------------------------------------------------------

def test_a_changed_or_reordered_line_is_refused(book):
    deletion = str(uuid4())
    book.append_sync("intent", deletion, "supabase:a", utcnow())
    book.append_sync("accepted", deletion, "supabase:a", utcnow())
    book.append_sync("completed", deletion, "supabase:a", utcnow())
    header, *events = book.path.read_text().splitlines(keepends=True)
    book.path.write_text(header + events[0].replace("supabase:a", "supabase:b") + "".join(events[1:]))
    with pytest.raises(LedgerCorrupt, match="ledger_corrupt"):
        book.entries_sync()
    book.path.write_text(header + events[1] + events[0] + events[2])
    with pytest.raises(LedgerCorrupt, match="ledger_corrupt"):
        book.entries_sync()
    book.path.write_text(header + events[0] + events[2])                  # a line taken out of the middle
    with pytest.raises(LedgerCorrupt, match="ledger_corrupt"):
        book.entries_sync()
    book.path.write_text("")
    with pytest.raises(LedgerCorrupt, match="ledger_header"):
        book.entries_sync()


def test_a_torn_tail_after_the_watermark_is_uncommitted_and_cut_off(book):
    first = str(uuid4())
    head = book.append_sync("intent", first, "supabase:a", utcnow())
    torn = line_text({**deletion_ledger.event_record("accepted", first, "supabase:a", utcnow()), "seq": 2,
                      "prev": head[1]})[:30]
    with open(book.path, "a") as handle:
        handle.write(torn)                                                   # a crash mid-write, never acknowledged
    parsed = book.parsed_sync()
    assert parsed.torn and verify(parsed, watermark=head) == head, "the watermark never covered it"
    assert book.entries_sync()[first].state == "intent"
    book.append_sync("intent", str(uuid4()), "supabase:b", utcnow(), committed_seq=head[0])
    parsed = book.parsed_sync()
    assert not parsed.torn and [line.seq for line in parsed.lines] == [1, 2]


def test_a_torn_tail_where_the_database_recorded_a_line_is_truncation(book):
    first = str(uuid4())
    book.append_sync("intent", first, "supabase:a", utcnow())
    second = book.append_sync("accepted", first, "supabase:a", utcnow())
    data = book.path.read_bytes()
    book.path.write_bytes(data[:-20])                                         # the recorded line, cut short
    parsed = book.parsed_sync()
    with pytest.raises(LedgerCorrupt, match="ledger_truncated"):
        verify(parsed, watermark=second)
    with pytest.raises(LedgerCorrupt, match="ledger_truncated"):
        book.append_sync("completed", first, "supabase:a", utcnow(), committed_seq=second[0])
    assert book.path.read_bytes() == data[:-20], "never written over"


def test_a_whole_line_missing_only_its_newline_is_kept(book):
    first = str(uuid4())
    book.append_sync("intent", first, "supabase:a", utcnow())
    second = book.append_sync("accepted", first, "supabase:a", utcnow())
    book.path.write_bytes(book.path.read_bytes()[:-1])
    parsed = book.parsed_sync()
    assert parsed.unterminated is not None and verify(parsed, watermark=second) == second
    third = book.append_sync("completed", first, "supabase:a", utcnow(), committed_seq=second[0])
    assert third[0] == 3 and book.entries_sync()[first].state == "completed"


def test_verification_refuses_the_wrong_ledger_an_older_copy_and_a_diverged_line(book, folder):
    header = parse(book.path.read_bytes()).header
    deletion = str(uuid4())
    book.append_sync("intent", deletion, "supabase:a", utcnow())
    older = book.path.read_bytes()
    recorded = book.append_sync("accepted", deletion, "supabase:a", utcnow())
    parsed = book.parsed_sync()
    assert verify(parsed, ledger_id=header["ledger"], deployment_id="test-deployment", watermark=recorded) == recorded
    with pytest.raises(LedgerCorrupt, match="ledger_wrong_deployment"):
        verify(parsed, ledger_id=str(uuid4()))
    with pytest.raises(LedgerCorrupt, match="ledger_wrong_deployment"):
        verify(parsed, deployment_id="another")
    with pytest.raises(LedgerCorrupt, match="ledger_truncated"):
        verify(parse(older), watermark=recorded)
    with pytest.raises(LedgerCorrupt, match="ledger_diverged"):
        verify(parsed, watermark=(recorded[0], "0" * 64))
    with pytest.raises(LedgerCorrupt, match="ledger_diverged"):
        verify(parsed, watermark=(0, "1" * 64)), "an unrelated hash at the anchor's sequence"


def test_a_deletions_state_is_its_strongest_event_carry_included():
    now = datetime.now(timezone.utc)

    def record(event, **extra):
        return deletion_ledger.event_record(event, "d1", "supabase:a", now, **extra)
    events = [record("intent"), record("aborted"), record("accepted")]
    assert fold(events)["d1"].state == "accepted", "evidence of acceptance beats an abort written in doubt"
    assert fold(events + [record("completed")])["d1"].state == "completed"
    assert fold(events[:2])["d1"].state == "aborted"
    carried = record("carry", state="completed", first=(now - timedelta(days=3)).isoformat(),
                     last=now.isoformat(), completed=now.isoformat())
    entry = fold([carried, record("intent")])["d1"]
    assert entry.state == "completed" and entry.first_at == now - timedelta(days=3) and entry.completed_at == now
    with pytest.raises(LedgerCorrupt):
        fold(events + [deletion_ledger.event_record("accepted", "d1", "supabase:other", now)])


# --- Compaction ----------------------------------------------------------------------------------------------

def append_aged(book, event, deletion, account, days):
    return book.append_sync(event, deletion, account, utcnow() - timedelta(days=days))


def test_compaction_keeps_lines_byte_for_byte_and_continuity_with_the_watermark(book):
    old, kept, recent = str(uuid4()), str(uuid4()), str(uuid4())
    for event in ("intent", "accepted", "completed"):
        append_aged(book, event, old, "supabase:old", 90)
    append_aged(book, "intent", kept, "supabase:kept", 80)                   # open: kept whatever its age
    watermark = append_aged(book, "intent", recent, "supabase:new", 1)
    before = book.parsed_sync()
    survivors = {line.seq: line.hash for line in before.lines if line.seq > 4}
    dropped = book.compact_sync(lambda entry: entry.deletion_id != old, watermark_seq=watermark[0],
                                older_than=utcnow() - timedelta(days=30))
    assert dropped == 4
    after = book.parsed_sync()
    assert after.base == (4, before.hash_at(4)), "the anchor is the last dropped line"
    assert {line.seq: line.hash for line in after.lines if line.seq in survivors} == survivors, "nothing renumbered"
    assert verify(after, watermark=watermark) == after.head
    entries = book.entries_sync()
    assert set(entries) == {kept, recent} and entries[kept].state == "intent"
    carry = [line.record for line in after.lines if line.record["event"] == "carry"]
    assert [record["deletion"] for record in carry] == [kept] and carry[0]["of"]["seq"] == 4
    assert oct(book.path.stat().st_mode & 0o777) == "0o600"
    assert not book.path.with_name(book.path.name + ".compact").exists()


def test_compaction_never_cuts_past_the_watermark_or_recent_lines(book):
    old = str(uuid4())
    first = append_aged(book, "intent", old, "supabase:old", 90)
    for event in ("accepted", "completed"):
        append_aged(book, event, old, "supabase:old", 90)
    assert book.compact_sync(lambda entry: False, watermark_seq=first[0], older_than=utcnow()) == 1
    parsed = book.parsed_sync()
    assert parsed.base == (1, first[1]) and verify(parsed, watermark=first) == parsed.head
    assert book.compact_sync(lambda entry: False, watermark_seq=3, older_than=utcnow() - timedelta(days=100)) == 0
    assert book.compact_sync(lambda entry: False, watermark_seq=3, older_than=utcnow(), min_lines=5) == 0
    with pytest.raises(LedgerCorrupt, match="database_older_than_ledger"):
        verify(book.parsed_sync(), watermark=(0, genesis(parsed.header["ledger"])))


def test_a_compaction_interrupted_after_carrying_leaves_a_valid_ledger(book, monkeypatch):
    old, kept = str(uuid4()), str(uuid4())
    append_aged(book, "intent", kept, "supabase:kept", 90)
    for event in ("intent", "accepted", "completed"):
        append_aged(book, event, old, "supabase:old", 90)
    watermark = book.parsed_sync().head
    monkeypatch.setattr(deletion_ledger.os, "replace", lambda *args: (_ for _ in ()).throw(OSError("power cut")))
    with pytest.raises(LedgerUnavailable):
        book.compact_sync(lambda entry: entry.deletion_id != old, watermark_seq=watermark[0], older_than=utcnow())
    monkeypatch.undo()
    parsed = book.parsed_sync()
    assert parsed.base[0] == 0 and verify(parsed, watermark=watermark), "the old ledger, with the carry appended"
    assert book.entries_sync()[kept].state == "intent"
    assert book.compact_sync(lambda entry: entry.deletion_id != old, watermark_seq=parsed.head[0],
                             older_than=utcnow()) >= 4, "and a later run finishes it"
    assert set(book.entries_sync()) == {kept}


def test_a_compaction_that_cant_write_everything_leaves_the_ledger_as_it_was(book, monkeypatch):
    old, kept = str(uuid4()), [str(uuid4()) for _ in range(3)]
    append_aged(book, "completed", old, "supabase:old", 90)
    for deletion in kept:
        book.append_sync("accepted", deletion, f"supabase:{deletion}", utcnow())
    watermark = book.parsed_sync().head
    before = book.path.read_bytes()
    real_write = os.write

    def disk_full(fd, data):
        return real_write(fd, data[:max(1, len(data) - 10)]) if len(data) > 10 else 0
    monkeypatch.setattr(deletion_ledger.os, "write", disk_full)
    with pytest.raises(LedgerUnavailable):
        book.compact_sync(lambda entry: entry.deletion_id != old, watermark_seq=watermark[0],
                          older_than=utcnow() - timedelta(days=30))
    monkeypatch.undo()
    assert book.path.read_bytes() == before, "the ledger is untouched"
    assert set(book.entries_sync()) == {old, *kept}


def test_appends_from_many_writers_at_once_all_arrive_whole_and_in_chain(book):
    deletions = [str(uuid4()) for _ in range(40)]
    threads = [threading.Thread(target=book.append_sync, args=("intent", deletion, f"supabase:{deletion}", utcnow()))
               for deletion in deletions]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    parsed = book.parsed_sync()
    assert [line.seq for line in parsed.lines] == list(range(1, 41)) and set(book.entries_sync()) == set(deletions)


# --- Adopting v1 ---------------------------------------------------------------------------------------------

def test_adopting_a_v1_ledger_keeps_every_event_and_open_intent_and_backs_it_up(folder):
    path = folder / "deletions.log"
    done, open_intent = str(uuid4()), str(uuid4())
    now = utcnow()
    original = (v1_line("intent", done, "supabase:a", now) + v1_line("accepted", done, "supabase:a", now, "a" * 64)
                + v1_line("completed", done, "supabase:a", now, "a" * 64) + v1_line("intent", open_intent, "supabase:b", now)
                + v1_line("accepted", open_intent, "supabase:b", now)[:20])          # and a torn last write
    path.write_text(original)
    path.chmod(0o600)
    before = fold(read_v1(original.encode()))
    header, backup = _adopt_file(Ledger(path), "adopted", False)
    assert backup.read_text() == original, "the original is kept as it was"
    parsed = Ledger(path).parsed_sync()
    assert parsed.header["ledger"] == header["ledger"] and header["adopted_from_v1"] == backup.name
    after = fold(parsed.events())
    assert after == before and after[open_intent].state == "intent" and after[done].state == "completed"
    assert Ledger(path).read_marker()["ledger"] == header["ledger"]


def test_a_failed_adoption_leaves_the_original_recoverable(folder, monkeypatch):
    path = folder / "deletions.log"
    original = v1_line("intent", str(uuid4()), "supabase:a", utcnow())
    path.write_text(original)
    path.chmod(0o600)
    monkeypatch.setattr(deletion_ledger.os, "replace", lambda *args: (_ for _ in ()).throw(OSError("power cut")))
    with pytest.raises(OSError):
        _adopt_file(Ledger(path), "adopted", False)
    monkeypatch.undo()
    assert path.read_text() == original
    assert any(name.startswith("deletions.log.v1-backup-") for name in os.listdir(folder))
    assert not Ledger(path).marker_path.exists(), "nothing of the failed attempt is left in the way"
    header, _ = _adopt_file(Ledger(path), "adopted", False)                  # and it can simply be tried again
    assert Ledger(path).parsed_sync().header["ledger"] == header["ledger"]
    damaged = folder / "damaged.log"
    damaged.write_text("not a ledger line\n" + original)
    damaged.chmod(0o600)
    with pytest.raises(LedgerCorrupt, match="ledger_corrupt"):
        read_v1(damaged.read_bytes())
    other = folder.parent / "other"
    other.mkdir(mode=0o700)
    os.chmod(other, 0o700)
    Ledger(other / "v2.log").init_sync("x", require_mount=False)
    with pytest.raises(LedgerCorrupt, match="ledger_header"):
        read_v1((other / "v2.log").read_bytes())
