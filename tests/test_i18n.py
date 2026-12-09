"""
Tests for the translations of lib/i18n.py: a translation keeps the placeholders of its English text, English stays
as it is, and the names of sketches and planes are put together from their pieces.
"""

import os
import re
import string
import importlib.util

import pytest


def _load_i18n():
    path = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "lib", "i18n.py")
    spec = importlib.util.spec_from_file_location("i18nTest", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


i18n = _load_i18n()


@pytest.fixture
def german():
    i18n._language = "de"
    yield i18n
    i18n._language = None


@pytest.fixture
def english():
    i18n._language = "en"
    yield i18n
    i18n._language = None


def _placeholders(text: str) -> set[str]:
    return {name for (_, name, _, _) in string.Formatter().parse(text) if name}


@pytest.mark.parametrize("language,key", [(language, key) for (language, texts) in i18n.TRANSLATIONS.items() for key in texts])
def test_translation_keeps_placeholders(language, key):
    assert key in i18n.TRANSLATIONS["en"]
    assert _placeholders(i18n.TRANSLATIONS[language][key]) == _placeholders(i18n.TRANSLATIONS["en"][key])


def test_keys_are_not_texts():
    """Keys are names like bin.main_dimensions, so the English text can change without touching the code or the other languages"""
    for key in i18n.TRANSLATIONS["en"]:
        assert re.fullmatch(r"[a-z0-9]+\.[a-z0-9_]+", key), key


def _repeated(texts: dict[str, str]) -> dict[str, list[str]]:
    """English texts kept under more than one key, value() finds an English text's key, so it'd pick one of them"""
    keys: dict[str, list[str]] = {}
    for key, text in texts.items():
        keys.setdefault(text, []).append(key)
    return {text: found for (text, found) in keys.items() if len(found) > 1}


def test_an_english_text_has_one_key():
    assert _repeated(i18n.TRANSLATIONS["en"]) == {}


def test_the_keys_the_code_uses_have_an_english_text():
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    used = set()
    for folder, _, files in os.walk(root):
        if any(skipped in folder for skipped in (os.sep + "tests", ".git")):
            continue
        for name in files:
            if name.endswith(".py") and name != "i18n.py":
                with open(os.path.join(folder, name), encoding="utf-8") as source:
                    used |= set(re.findall(r"i18n\.t\(\s*['\"]([^'\"]+)['\"]", source.read()))
    assert used
    assert used <= set(i18n.TRANSLATIONS["en"])


def test_every_language_has_its_pieces_of_names():
    assert set(i18n.PARTS) == set(i18n.TRANSLATIONS) - {"en"}
    assert set(i18n.FUSION_LANGUAGES.values()) <= set(i18n.TRANSLATIONS)


def test_english_stays_as_it_is(english):
    assert english.t("common.version", version="2.6.0.0") == "Version 2.6.0.0"
    assert english.t("common.info") == english.TRANSLATIONS["en"]["common.info"]
    assert english.sketchName("Foot sketch") == "Foot sketch"
    assert english.pageQuery() == ""


def test_german_text_with_values(german):
    assert german.t("common.version", version="2.6.0.0") == "Version 2.6.0.0"
    assert german.t("common.preview") == german.TRANSLATIONS["de"]["common.preview"] != german.TRANSLATIONS["en"]["common.preview"]
    assert german.pageQuery() == "?lang=de"


def test_text_without_translation_stays_english(german):
    assert german.t("not.a_key_of_the_add_in") == "not.a_key_of_the_add_in"
    english = german.TRANSLATIONS["en"]
    missing = next((key for key in english if key not in german.TRANSLATIONS["de"]), None)
    if missing:
        assert german.t(missing) == english[missing]


def test_value_translates_an_english_text_the_add_in_got_as_data(german):
    assert german.value("Hollow") != "Hollow"
    assert german.value("Not a text of the add-in") == "Not a text of the add-in"


def test_the_straight_lip_shows_translated_and_reads_back_in_english(german):
    shown = german.item("Light straight")
    assert shown == "Leicht, gerade"
    assert german.key(shown) == "Light straight"


def test_dropdown_item_reads_back_in_english(german):
    shown = german.item("Hollow")
    assert shown != "Hollow"
    assert german.key(shown) == "Hollow"
    assert german.key("Not shown") == "Not shown"


def test_sketch_and_plane_names_from_pieces(german):
    assert german.sketchName("Compartment 2 label icon sketch") == "Skizze Fach 2, Beschriftung, Symbol"
    assert german.planeName("Lip cutout plane") == "Ebene Stapelrand-Ausschnitt"


PAGES = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "lib", "ui", "html")


def _page_texts(language: str) -> dict[str, str]:
    """The texts of translations/<language>.js, by key"""
    with open(os.path.join(PAGES, "translations", f"{language}.js"), encoding="utf-8") as script:
        return {key: text for (key, text) in re.findall(r"^    '([a-z0-9_.]+)': '((?:[^'\\]|\\.)*)',$", script.read(), re.M)}


def _page_files() -> list[str]:
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    found = []
    for folder, _, files in os.walk(root):
        found += [os.path.join(folder, name) for name in files if name.endswith(".html") and "i18n.js" in open(os.path.join(folder, name), encoding="utf-8").read()]
    return found


def test_page_languages_translate_what_english_has():
    english = _page_texts("en")
    assert english
    for language in ("de",):
        texts = _page_texts(language)
        assert set(texts) <= set(english)
        for key, text in texts.items():
            assert _placeholders(text) == _placeholders(english[key]), key


def test_page_keys_are_not_texts():
    assert all(re.fullmatch(r"[a-z0-9]+\.[a-z0-9_]+", key) for key in _page_texts("en"))



def test_an_english_page_text_has_one_key():
    assert _repeated(_page_texts("en")) == {}

def test_the_keys_of_the_pages_have_an_english_text():
    english = _page_texts("en")
    used = set()
    for path in _page_files():
        with open(path, encoding="utf-8") as page:
            source = page.read()
        used |= set(re.findall(r"data-i18n(?:-title|-placeholder)?=\"([^\"]+)\"", source))
        used |= set(re.findall(r"i18n\.t\('([a-z0-9_.]+)'", source))
        # the markup keeps the English text for when the script fails
        for (key, text) in re.findall(r"data-i18n=\"([^\"]+)\">\s*([^<]*?)\s*</", source):
            assert english[key] == text.strip(), key
    assert used
    assert used <= set(english)
    # keys made up from a value
    assert {f"layout.padding_{side}" for side in ("left", "right", "top", "bottom")} <= set(english)


def test_pages_have_the_same_language_switch():
    """The pages read the language from their address, which pageUrl gives them"""
    path = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "lib", "ui", "html", "i18n.js")
    script = open(path, encoding="utf-8").read()
    assert re.search(r"URLSearchParams\(window\.location\.search\)\.get\('lang'\)", script)
