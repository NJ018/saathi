"""The account-deletion ledger file (app.services.deletion_ledger): durable private appends, what a crash can
leave and how it is read, event precedence, compaction, and concurrent writers. Synthetic IDs only."""
import os
import threading
from datetime import timedelta
from uuid import uuid4

import pytest

from app.db.models import utcnow
from app.services.deletion_ledger import Ledger, LedgerCorrupt, LedgerUnavailable, decode, encode, fold


@pytest.fixture
def book(tmp_path):
    folder = tmp_path / "private"
    folder.mkdir(mode=0o700)
    os.chmod(folder, 0o700)
    return Ledger(folder / "deletions.log")


def test_appends_are_private_checked_and_hold_no_content(book):
    deletion = str(uuid4())
    book.append_sync("intent", deletion, "supabase:synthetic", utcnow(), "f" * 64)
    assert oct(book.path.stat().st_mode & 0o777) == "0o600"
    line = book.path.read_text()
    assert line.endswith("\n") and "\t" in line
    record = decode(line)
    assert set(record) == {"v", "event", "deletion", "account", "at", "status"}
    with pytest.raises(ValueError):
        encode("anything", deletion, "supabase:synthetic", utcnow())


def test_a_line_that_was_changed_is_refused(book):
    deletion = str(uuid4())
    book.append_sync("intent", deletion, "supabase:a", utcnow())
    book.append_sync("accepted", deletion, "supabase:a", utcnow())
    lines = book.path.read_text().splitlines(keepends=True)
    book.path.write_text(lines[0].replace("supabase:a", "supabase:b") + lines[1])
    with pytest.raises(LedgerCorrupt):
        book.entries_sync()


def test_a_torn_last_line_is_ignored_and_cut_off_before_the_next_append(book):
    first, second = str(uuid4()), str(uuid4())
    book.append_sync("intent", first, "supabase:a", utcnow())
    with open(book.path, "ab") as handle:
        handle.write(encode("accepted", first, "supabase:a", utcnow())[:25])       # a crash mid-write
    assert book.entries_sync()[first].state == "intent", "the unfinished acceptance was never acknowledged"
    book.append_sync("intent", second, "supabase:b", utcnow())
    entries = book.entries_sync()
    assert entries[first].state == "intent" and entries[second].state == "intent"
    assert all(decode(line) for line in book.path.read_text().splitlines())


def test_a_deletions_state_is_its_strongest_event():
    now = utcnow()
    records = [decode(encode(event, "d1", "supabase:a", now + timedelta(seconds=index)).decode())
               for index, event in enumerate(["intent", "aborted", "accepted"])]
    assert fold(records)["d1"].state == "accepted", "evidence of acceptance beats an abort written in doubt"
    assert fold(records + [decode(encode("completed", "d1", "supabase:a", now).decode())])["d1"].state == "completed"
    assert fold(records[:2])["d1"].state == "aborted"
    with pytest.raises(LedgerCorrupt):
        fold(records + [decode(encode("accepted", "d1", "supabase:other", now).decode())])


def test_the_check_refuses_unsafe_places(book, tmp_path):
    book.check()
    with pytest.raises(LedgerUnavailable):
        Ledger("relative/deletions.log").check()
    open_folder = tmp_path / "open"
    open_folder.mkdir()
    os.chmod(open_folder, 0o777)
    with pytest.raises(LedgerUnavailable):
        Ledger(open_folder / "deletions.log").check()
    book.path.chmod(0o640)
    with pytest.raises(LedgerUnavailable):
        book.check()
    with pytest.raises(LedgerUnavailable):
        book.append_sync("intent", str(uuid4()), "supabase:a", utcnow())


def test_compaction_drops_only_what_it_is_told_and_is_atomic(book):
    old, recent = str(uuid4()), str(uuid4())
    for event in ("intent", "accepted", "completed"):
        book.append_sync(event, old, "supabase:old", utcnow() - timedelta(days=90))
    book.append_sync("intent", recent, "supabase:new", utcnow())
    assert book.compact_sync(lambda entry: entry.deletion_id != old) == 1
    assert set(book.entries_sync()) == {recent}
    assert oct(book.path.stat().st_mode & 0o777) == "0o600"
    assert not book.path.with_name(book.path.name + ".compact").exists()
    assert book.compact_sync(lambda entry: True) == 0


def test_a_compaction_that_cant_write_everything_leaves_the_ledger_as_it_was(book, monkeypatch):
    from app.services import deletion_ledger
    old, kept = str(uuid4()), [str(uuid4()) for _ in range(3)]
    book.append_sync("completed", old, "supabase:old", utcnow() - timedelta(days=90))
    for deletion in kept:
        book.append_sync("accepted", deletion, f"supabase:{deletion}", utcnow())
    before = book.path.read_bytes()
    real_write = os.write

    def disk_full(fd, data):
        # Writes a little, then the disk is full: the copy would end part-way through the last event.
        return real_write(fd, data[:max(1, len(data) - 10)]) if len(data) > 10 else 0
    monkeypatch.setattr(deletion_ledger.os, "write", disk_full)
    with pytest.raises(LedgerUnavailable):
        book.compact_sync(lambda entry: entry.deletion_id != old)
    monkeypatch.setattr(deletion_ledger.os, "write", real_write)
    assert book.path.read_bytes() == before, "the ledger is untouched"
    assert set(book.entries_sync()) == {old, *kept}


def test_appends_from_many_writers_at_once_all_arrive_whole(book):
    ids = [str(uuid4()) for _ in range(40)]

    def write(deletion):
        for event in ("intent", "accepted"):
            book.append_sync(event, deletion, f"supabase:{deletion}", utcnow())
    threads = [threading.Thread(target=write, args=(deletion,)) for deletion in ids]
    compactor = threading.Thread(target=lambda: [book.compact_sync(lambda entry: True) for _ in range(20)])
    for thread in threads + [compactor]:
        thread.start()
    for thread in threads + [compactor]:
        thread.join()
    entries = book.entries_sync()
    assert set(entries) == set(ids) and all(entry.state == "accepted" for entry in entries.values())
