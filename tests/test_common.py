import json
import time

import pytest

from alune.common import (SeenStore, auth_headers, chunk_text, save_json, load_json, sign_body,
                          snowflake_time, verify_signature)


def test_chunk_respects_limit_and_preserves_words():
    text = ("word " * 900).strip()
    parts = chunk_text(text, 2000)
    assert all(len(p) <= 2000 for p in parts)
    assert " ".join(parts).split() == text.split()


def test_chunk_prefers_paragraph_breaks():
    text = "a" * 1500 + "\n\n" + "b" * 1500
    assert chunk_text(text) == ["a" * 1500, "b" * 1500]


def test_chunk_hard_splits_unbroken_text():
    assert [len(p) for p in chunk_text("x" * 4500)] == [2000, 2000, 500]


def test_snowflake_time_epoch():
    assert snowflake_time(0) == 1420070400.0
    assert snowflake_time(1 << 22) == 1420070400.001


def test_seen_store_dedup_and_persistence(tmp_path):
    p = tmp_path / "seen.json"
    s = SeenStore(p, cap=3)
    assert s.add(1) and not s.add("1")
    for i in range(2, 6):
        s.add(i)
    reloaded = SeenStore(p, cap=3)
    assert len(reloaded) == 3 and "1" not in reloaded and "5" in reloaded


def test_atomic_save_roundtrip(tmp_path):
    save_json(tmp_path / "a" / "s.json", {"k": "v"})
    assert load_json(tmp_path / "a" / "s.json") == {"k": "v"}
    assert load_json(tmp_path / "missing.json", {}) == {}


def test_auth_headers():
    assert auth_headers("bearer", "k") == {"Authorization": "Bearer k"}
    assert auth_headers("xkey", "k") == {"X-Webhook-Key": "k"}
    with pytest.raises(ValueError):
        auth_headers("nope", "k")


def test_hmac_sign_verify():
    body = json.dumps({"a": 1}).encode()
    h = sign_body("key", body, timestamp=1000)
    assert verify_signature("key", body, h, now=1000)
    assert not verify_signature("other", body, h, now=1000)
    assert not verify_signature("key", body + b"x", h, now=1000)
    assert not verify_signature("key", body, h, now=1000 + 301)  # replay window
    assert not verify_signature("key", body, {}, now=time.time())
