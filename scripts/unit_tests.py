#!/usr/bin/env python3
"""Run the release's unit tests with pytest.

This is the same suite release.yml, pages.yml and scripts/release.py run. Run it
inside the uv environment: `uv run python scripts/unit_tests.py` (or
directly after `direnv allow`). Browser tests skip when Playwright's Chromium is
not installed; run `uv run python -m playwright install chromium`.
"""

from __future__ import annotations

from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]

SCRIPTS_SUITE = (
    "test_version",
    "test_prepare",
    "test_uv_config",
    "test_build_jdk",
    "test_release",
    "test_release_assets",
    "test_notices",
    "test_sync_notice_prices",
    "test_history_runs",
    "test_tower_floors",
    "test_event_banners",
    "test_recreate_promotions",
    "test_check_run_quests",
    "test_build_event_notices",
    "test_audit_notices",
    "test_audit_summon_links",
    "test_build_remaining_summon_notices",
    "test_build_summon_notice_repair_pack",
    "test_native_notice_costume_bonus",
    "test_notice_event_bonuses",
    "test_notice_fidelity",
    "test_notice_icons",
    "test_notice_templates",
    "test_rich_notice_content",
    "test_game_text",
    "test_master_text",
    "test_export_translations",
    "test_language_packs",
    "test_check_translations",
    "test_make_noto_subsets",
    "test_serve",
)

ANDROID_SUITE = (
    "test_privacy",
    "test_second_screen_text",
    "test_second_runtime",
    "test_second_map",
    "test_second_map_page",
    "test_second_battle",
    "test_second_battle_page",
    "test_battle_live",
    "test_map_live",
    "test_second_screen_manifest",
    "test_second_screen_close",
    "test_update_apk",
    "test_build_info",
    "test_notice_pack",
    "test_master_patch",
    "test_daily_sets",
    "test_mission_windows",
    "test_assemble_stream",
    "test_client_days",
    "test_bunker_button",
    "test_game_regions",
    "test_game_apk",
    "test_build_signing",
    "test_bunker_language",
    "test_textures_page",
    "test_frame_stats",
    "test_summon_select",
    "test_game_fonts",
    "test_info_icon_size",
    "test_bunker_text",
    "test_bunker_catalogue",
    "test_bunker_pseudo",
    "test_player_pages",
    "test_deckbuilder_text",
    "test_launcher_status",
    "test_sign_off",
    "test_bunker_text_java",
    "test_launcher_text",
    "test_android_auto_deploy",
    "test_battle_mods",
    "test_free_cam",
    "test_follow_stairs",
    "test_arena_points",
    "test_set_items",
    "test_archive_search",
    "test_story_enemies_update",
    "test_mods",
    "test_challenges",
    "test_challenges_live",
    "test_controller_rules",
    "test_controller_frame",
    "test_mod_pad",
    "test_controller_page",
    "test_content_choices",
    "test_calendar_timeline",
    "test_presets",
    "test_players",
    "test_archive_links",
    "test_archive_track_titles",
    "test_voice_language",
    "test_title_now",
    "test_display",
    "test_scene",
    "test_pods_served",
    "test_http_contract",
    "test_bunker_http",
    "test_visual_bunker",
    "test_remote_server",
)

ANDROID_BROWSER = (
    "test_deck_builder_page",
    "test_tab_strip",
    "test_timeline_scroll",
    "test_page_transition",
    "test_archive_landscape",
    "test_archive_viewer",
    "test_launcher_navigation",
    "test_launcher_overview",
    "test_content_picker",
    "test_inventory_filters",
    "test_summon_scroll",
)

IOS_SUITE = (
    "test_ipa_stream",
    "test_sign_ipa",
    "test_release_updater",
    "test_lt_text",
    "test_framework_build",
    "test_ios_auto_deploy",
    "test_ios_regions",
    "test_server_setting",
)


def pytest_run(directory: str, tests: tuple[str, ...], *, xdist: bool = False) -> None:
    command = [sys.executable, "-m", "pytest", "-q"]
    if xdist:
        command.extend(["-n", "auto", "--dist", "loadfile"])
    command.extend(f"{name}.py" for name in tests)
    subprocess.run(command, cwd=ROOT / directory, check=True)


def run_suite() -> int:
    pytest_run("scripts/tests", ("test_shared_mods",))
    pytest_run("scripts/tests", SCRIPTS_SUITE, xdist=True)
    pytest_run("android/tests", ANDROID_SUITE, xdist=True)
    # One process for all browser tests, as the shared browser fixture expects.
    pytest_run("android/tests", ANDROID_BROWSER)
    pytest_run("android/tests", ("test_archive_launcher", "test_pod_static"))
    pytest_run("ios/tools", IOS_SUITE, xdist=True)
    pytest_run("web", ("test_build_site",))
    # The release notes: CHANGELOG.md has a section for VERSION.
    subprocess.run(
        [
            sys.executable,
            "-c",
            "import sys; sys.path.insert(0, 'scripts'); import release_assets; "
            "release_assets.changelog_section(open('CHANGELOG.md', encoding='utf-8').read(), open('VERSION').read().strip())",
        ],
        cwd=ROOT,
        check=True,
    )
    return 0


def main() -> int:
    return run_suite()


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (OSError, subprocess.CalledProcessError) as error:
        print(f"unit_tests: {error}", file=sys.stderr)
        sys.exit(1)
