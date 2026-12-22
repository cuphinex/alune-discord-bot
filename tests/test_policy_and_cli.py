import py_compile
from pathlib import Path

import pytest

from alune import discord_admin
from alune.common import DISCORD_EPOCH_MS
from alune.listener import is_allowed
from alune.notion_upload import parse_upload_result
from alune.poll_mentions import select_unanswered
from alune.lms_notion_sync import split_text, to_blocks
from alune.lms_discord_post import plan

ACCESS = {"allowFrom": ["111"], "groups": {"500": {"requireMention": True}, "600": {"requireMention": False, "allowFrom": ["222"]}}}


def test_all_modules_compile():
    for f in (Path(__file__).parents[1] / "alune").glob("*.py"):
        py_compile.compile(str(f), doraise=True)


@pytest.mark.parametrize("kw,expected", [
    (dict(is_dm=True, author_id="111", channel_id="9"), True),
    (dict(is_dm=True, author_id="999", channel_id="9"), False),
    (dict(is_dm=False, author_id="1", channel_id="500"), False),
    (dict(is_dm=False, author_id="1", channel_id="500", mentioned=True), True),
    (dict(is_dm=False, author_id="1", channel_id="7", parent_id="500", reply_to_bot=True), True),
    (dict(is_dm=False, author_id="222", channel_id="600"), True),
    (dict(is_dm=False, author_id="333", channel_id="600"), False),
    (dict(is_dm=False, author_id="1", channel_id="404", mentioned=True), False),
])
def test_access_policy(kw, expected):
    assert is_allowed(ACCESS, **kw) is expected


def sf(seconds_since_epoch):
    return str(int(seconds_since_epoch * 1000 - DISCORD_EPOCH_MS) << 22)


def test_select_unanswered():
    now = 1_800_000_000
    me = "42"
    old_q = {"id": sf(now - 600), "author": {"id": "1"}, "mentions": [{"id": me}]}
    answered = {"id": sf(now - 500), "author": {"id": "2"}, "mentions": [{"id": me}]}
    reply = {"id": sf(now - 400), "author": {"id": me}}
    fresh = {"id": sf(now - 10), "author": {"id": "3"}, "mentions": [{"id": me}]}
    pending, cursor = select_unanswered([fresh, reply, answered, old_q], me, [], now)
    assert pending == []  # both old mentions precede the bot reply; fresh is left to the listener
    assert cursor == reply["id"]
    pending, _ = select_unanswered([old_q], me, [], now)
    assert [p["message_id"] for p in pending] == [old_q["id"]]


def test_cli_parsing_and_guard():
    a = discord_admin.build_parser().parse_args(["--dry-run", "send", "general", "hi"])
    assert a.cmd == "send" and a.dry_run and a.fn is discord_admin.cmd_send
    a = discord_admin.build_parser().parse_args(["purge", "general"])
    with pytest.raises(SystemExit):
        discord_admin.guard(a, "delete")


def test_pick_ambiguous_and_by_name():
    items = [{"id": "1", "name": "general"}, {"id": "2", "name": "dup"}, {"id": "3", "name": "dup"}]
    assert discord_admin.pick(items, "#General")["id"] == "1"
    with pytest.raises(SystemExit):
        discord_admin.pick(items, "dup")


def test_dry_run_send_makes_no_network_calls(capsys):
    discord_admin.main(["--dry-run", "send", "000000000000000000", "x" * 4100])
    assert capsys.readouterr().out.count("[dry-run] POST") == 3


def test_notion_blocks():
    assert len(split_text("a" * 4001)) == 3
    blocks = to_blocks(Path("n.md"), "# Title\n\n- one\n- two\n\nbody")
    assert [b["type"] for b in blocks] == ["heading_2", "bulleted_list_item", "bulleted_list_item", "paragraph"]
    assert to_blocks(Path("x.py"), "print(1)")[0]["code"]["language"] == "python"


def test_lms_plan_is_idempotent(tmp_path):
    (tmp_path / "course-a" / "Week 1").mkdir(parents=True)
    (tmp_path / "course-a" / "Week 1" / "slides.pdf").write_bytes(b"pdf")
    courses = {"course-a": {"thread_id": "000000000000000000"}}
    todo = plan(tmp_path, courses, {})
    assert [t["key"] for t in todo] == ["course-a/Week 1/slides.pdf"] and todo[0]["section"] == "Week 1"
    state = {t["key"]: t["sha"] for t in todo}
    assert plan(tmp_path, courses, state) == []
    (tmp_path / "course-a" / "Week 1" / "slides.pdf").write_bytes(b"pdf v2")
    assert len(plan(tmp_path, courses, state)) == 1


def test_parse_upload_result():
    d = parse_upload_result('tool output: {"text": "{\\"upload_url\\": \\"https://example.com/u\\"}"}')
    assert d["upload_url"] == "https://example.com/u"
    with pytest.raises(ValueError):
        parse_upload_result("nothing")
