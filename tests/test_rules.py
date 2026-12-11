"""The word splitter, the rule reader and the phrase matcher (the Rust
crate's unit tests)."""

import pytest

import targa_unmask
from targa_profile import _rules, _token, _wording
from targa_profile._rules import GAP, NUMBER, Prefix, Word, pattern
from targa_profile._scan import _quoted


def words(text):
    return [t.text for t in _token.tokens(text)]


def test_splits():
    assert words("earn $1,500/day — from home!") == ["earn", "1,500", "day", "from", "home"]
    assert words("日赚500元") == ["日", "赚", "500", "元"]
    assert words("500k 3.5%") == ["500", "k", "3.5"]
    assert words("от 50 000 ₽, 1 2") == ["от", "50 000", "1", "2"]
    assert words("ganhe R$300, US$ 5") == ["ganhe", "300", "5"]
    assert words("ещё") == ["еще"]
    assert words("नमस्ते दुनिया") == ["नमस्ते", "दुनिया"]
    assert words("") == []
    t = _token.tokens("no. guaranteed")
    assert t[1].after_break and not t[0].after_break
    assert len(_token.tokens("1. 2")) == 2


def test_patterns():
    lower = str.lower
    assert pattern("Earn {n} ~ from home*", lower) == (Word("earn"), NUMBER, GAP, Word("from"), Prefix("home"))
    assert pattern("日赚{n}", lower) == (Word("日"), Word("赚"), NUMBER)
    for bad in ("day*", "free", "ab* cd", "~ free money", "free ~ ~ money", "{n} {n}", "free 100"):
        with pytest.raises(ValueError):
            pattern(bad, lower)
    assert pattern("money*  makers*", lower)


def test_bundled_files_load():
    rules = _rules.load(_wording.bundled_files(), str.lower)
    assert len(rules.categories) == 6
    assert rules.languages == ["en", "es", "pt", "ru", "zh"]


def test_rule_file_errors_name_the_file():
    files = _wording.bundled_files()
    broken = [(n, t.replace('"version": 1', '"version": 2')) if n == "ru.json" else (n, t) for n, t in files]
    with pytest.raises(ValueError, match="ru.json"):
        _rules.load(broken, str.lower)
    with pytest.raises(ValueError, match="categories.json is missing"):
        _rules.load([f for f in files if f[0] != "categories.json"], str.lower)


def found(text):
    m = _wording.matcher()
    plain = targa_unmask.unmask(text, _wording.unmask_options())
    toks = _token.tokens(plain)
    out = []
    for h in m.hits(toks):
        name = m.category(h.role).name if h.role >= 0 else ("ask" if h.role == _rules.ASK else "warning")
        out.append((name, plain[toks[h.first].start : toks[h.end - 1].end], h.strong))
    return out


def test_matches_phrases():
    assert found("GUARANTEED 30% weekly profit") == [("investment", "guaranteed 30% weekly profit", True)]
    assert found("earn $300/day from home")[0][0] == "job"
    assert found("日赚500元")[0][0] == "job"
    assert found("Гарантированный доход")[0][0] == "investment"
    assert found("unguaranteed profitability") == []
    assert found("there are no guaranteed returns") == []
    assert len(found("No fees. Guaranteed returns")) == 1
    assert found("free") == []
    assert found("satisfaction guaranteed, no profit motive") == []
    assert found("it is guaranteed. Profit") == []


def test_quotes():
    text = "red flags: 'guaranteed returns', «доход», “free usdt” and don't say it's fine; \"open"
    assert [text[a:b] for a, b in _quoted(text)] == ["guaranteed returns", "доход", "free usdt"]


def test_alphanumeric_table_matches_rust_edges():
    assert _token.is_alphanumeric("a") and _token.is_alphanumeric("٣") and _token.is_alphanumeric("Ⅻ")
    assert _token.is_alphanumeric("ा")  # Devanagari vowel sign: Alphabetic in Rust, not isalpha()
    assert not _token.is_alphanumeric("-") and not _token.is_alphanumeric("́")
