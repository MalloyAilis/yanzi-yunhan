# -*- coding: utf-8 -*-
from core import session


def test_save_and_load_token(tmp_path, monkeypatch):
    monkeypatch.setattr(session.config, "TOKEN_FILE", tmp_path / "token.txt")
    token = "eyJhbGciOiJIUzI1NiJ9.abc.xyz"
    session.save_manual_token(token)
    assert session.load_manual_token() == token


def test_load_token_no_file(tmp_path, monkeypatch):
    monkeypatch.setattr(session.config, "TOKEN_FILE", tmp_path / "missing.txt")
    assert session.load_manual_token() is None


def test_has_session(tmp_path, monkeypatch):
    f = tmp_path / "session.json"
    monkeypatch.setattr(session.config, "SESSION_FILE", f)
    assert session.has_session() is False
    f.write_text("{}", encoding="utf-8")
    assert session.has_session() is True