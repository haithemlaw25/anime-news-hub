"""Structural regression checks for the Firestore bookmark security rules."""
from pathlib import Path


RULES = (Path(__file__).resolve().parents[1] / "firestore.rules").read_text(encoding="utf-8")


def test_bookmark_read_delete_are_separate_from_create_update():
    assert "allow read, delete:" in RULES
    assert "allow create, update:" in RULES
    create_update = RULES.split("allow create, update:", 1)[1].split(";", 1)[0]
    assert "request.resource.data" in create_update
    read_delete = RULES.split("allow read, delete:", 1)[1].split(";", 1)[0]
    assert "request.resource" not in read_delete


def test_bookmark_schema_has_generous_limits_and_optional_fields():
    assert "data.title.size() <= 8000" in RULES
    assert "data.summary.size() <= 60000" in RULES
    assert "data.title_ar == null" in RULES
    assert "data.summary_ar == null" in RULES
    assert "data.image == null" in RULES
    assert "data.genres.size() <= 30" in RULES
    assert "data.work_info.size() <= 40" in RULES
    assert "data.work_info.genres.size() <= 30" in RULES
    assert "hasOnly(" not in RULES
    assert "data.id == articleId" not in RULES


def test_default_deny_remains_for_other_paths():
    assert "match /{document=**}" in RULES
    assert "allow read, write: if false;" in RULES
