from __future__ import annotations

from furby_toontown.gamewatch import is_corporate_clash_process


def test_corporate_clash_process_names() -> None:
    assert is_corporate_clash_process("corporateclash.exe")
    assert is_corporate_clash_process("Corporate Clash")
    assert is_corporate_clash_process("launcher", "/Applications/Corporate Clash.app/Contents/MacOS/cc")
    assert is_corporate_clash_process("cc", "/opt/corporate-clash/CorporateClash")


def test_other_processes_are_not_corporate_clash() -> None:
    assert not is_corporate_clash_process("TTREngine.exe")
    assert not is_corporate_clash_process("FurbyToontown")
    assert not is_corporate_clash_process("Safari", "/Applications/Safari.app")
    assert not is_corporate_clash_process(
        "bash", "/bin/bash", ["bash", "-c", "echo corporateclash"]
    )
