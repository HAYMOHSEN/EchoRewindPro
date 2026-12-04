import re

import pytest

from echorewind import i18n
from echorewind.winsys.hotkeys import ShortcutError, display, normalise, parse


def test_every_string_has_arabic_and_matching_placeholders():
    for key, (en, ar) in i18n.S.items():
        assert en.strip(), key
        assert ar.strip(), f"missing Arabic for {key}"
        assert set(re.findall(r"{(\w+)}", en)) == set(re.findall(r"{(\w+)}", ar)), key


def test_language_switch_and_fallbacks():
    i18n.set_language("ar")
    assert i18n.is_rtl() and i18n.t("nav.settings") == "الإعدادات"
    assert i18n.t("no.such.key") == "no.such.key"
    assert i18n.minutes_phrase(1) == "دقيقة واحدة" and i18n.minutes_phrase(5) == "5 دقائق"
    i18n.set_language("en")
    assert not i18n.is_rtl() and i18n.t("home.replay", seconds="30 s") == "Replay last 30 s"
    assert i18n.seconds_label(60) == "1 min" and i18n.seconds_label(15) == "15 s"
    assert i18n.t("home.replay") == "Replay last {seconds}"          # missing value leaves text intact


def test_no_third_party_brand_names_in_ui_text():
    banned = ["zoom", "teams", "google", "youtube", "meet ", "skype", "discord", "whatsapp", "nvidia",
              "shadowplay", "spotify", "android", "iphone", "apple", "chatgpt", "openai", "whisper"]
    for key, pair in i18n.S.items():
        for text in pair:
            low = text.lower()
            for word in banned:
                assert word not in low, f"{key}: {word}"


@pytest.mark.parametrize("text,mods,vk", [
    ("Ctrl+Alt+Z", 0x3, 0x5A), ("ctrl+shift+F9", 0x6, 0x78), ("F8", 0x0, 0x77), ("Meta+Alt+R", 0x9, 0x52),
    ("Ctrl+Alt+Space", 0x3, 0x20), ("Alt+5", 0x1, 0x35), ("Ctrl+PgDown", 0x2, 0x22),
])
def test_parse_valid(text, mods, vk):
    p = parse(text)
    assert (p.mods, p.vk) == (mods, vk)


@pytest.mark.parametrize("text,code", [
    ("", "empty"), ("Z", "no_modifier"), ("Shift+Z", "no_modifier"), ("Ctrl+Alt", "unsupported_key"),
    ("Ctrl+Alt+Z+X", "unsupported_key"), ("Ctrl+Alt+é", "unsupported_key"), ("Ctrl+F25", "unsupported_key"),
])
def test_parse_invalid(text, code):
    with pytest.raises(ShortcutError) as e:
        parse(text)
    assert e.value.code == code


def test_normalise_and_display():
    assert normalise("alt+ctrl+z") == "Ctrl+Alt+Z"
    assert normalise("Shift+Meta+Ctrl+f5") == "Ctrl+Shift+Meta+F5"
    assert display("Meta+Alt+R") == "Alt+Win+R"
    assert display("") == ""
