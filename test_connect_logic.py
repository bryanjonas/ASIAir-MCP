"""Unit tests for guider-host candidates and camera picking (pure logic)."""
import os
import sys
import tempfile

os.environ.setdefault("ASIAIR_MCP_BASE", tempfile.mkdtemp())
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import server  # noqa: E402


def test_guider_candidates_env_pins():
    assert server._guider_candidates("10.0.0.2", "10.0.0.3", "192.0.2.1") == ["192.0.2.1"]


def test_guider_candidates_detected_first_then_last_good():
    assert server._guider_candidates("10.0.0.2", "10.0.0.3") == ["10.0.0.2", "10.0.0.3"]


def test_guider_candidates_dedupes_and_falls_back():
    assert server._guider_candidates("10.0.0.2", "10.0.0.2") == ["10.0.0.2"]
    assert server._guider_candidates(None, None) == ["127.0.0.1"]
    assert server._guider_candidates("127.0.0.1", "10.0.0.3") == ["127.0.0.1", "10.0.0.3"]


CAMS = [{"name": "guide", "id": 0, "chip_size": [1920, 1080]},
        {"name": "main", "id": 1, "chip_size": [3840, 2160]}]


def test_pick_main_and_guide():
    main = server._pick_main_camera(CAMS)
    assert main["name"] == "main"
    assert server._pick_guide_camera(CAMS, main)["name"] == "guide"
    assert server._pick_main_camera([]) is None
    assert server._pick_guide_camera([CAMS[1]], CAMS[1]) is None


if __name__ == "__main__":
    test_guider_candidates_env_pins()
    test_guider_candidates_detected_first_then_last_good()
    test_guider_candidates_dedupes_and_falls_back()
    test_pick_main_and_guide()
    print("ok")
