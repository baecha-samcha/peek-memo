from peekmemo.models import AppSettings, CollapseStrategy, DockSide, SortMode, ThemeMode, parse_settings


def test_settings_defaults_and_independent_recovery():
    settings, warnings = parse_settings({
        "dock_side": "left", "reveal_width": 1000, "auto_hide": "yes",
        "theme": "dark", "opacity": 80, "unknown": 3,
    })
    assert settings.dock_side == DockSide.LEFT
    assert settings.theme == ThemeMode.DARK
    assert settings.opacity == 80
    assert settings.reveal_width == AppSettings().reveal_width
    assert settings.auto_hide is True
    assert len(warnings) == 2


def test_settings_round_trip_keeps_enums():
    original = AppSettings(collapse_strategy=CollapseStrategy.RESIZE, sort_mode=SortMode.TITLE)
    parsed, warnings = parse_settings(original.to_dict())
    assert not warnings
    assert parsed == original

