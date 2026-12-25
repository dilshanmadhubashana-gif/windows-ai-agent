"""Entry point for Hybrid Windows AI Agent."""

from __future__ import annotations

import argparse
import sys
import traceback

from agent.core import HybridAgent


def run_cli() -> None:
    agent = HybridAgent()
    eff = "ONLINE" if agent.is_effectively_online() else "OFFLINE"
    print(f"=== Hybrid PC AI Agent (CLI Mode | Active: {eff}) ===")
    print("Type 'help' for commands, 'voice' to speak, or 'exit' to quit.\n")

    while True:
        try:
            user_input = input("You> ").strip()
        except (EOFError, KeyboardInterrupt):
            print("\nBye!")
            break

        if not user_input:
            continue
        if user_input.lower() in {"exit", "quit", "bye"}:
            print("Agent> Catch you later, machan!")
            break

        if user_input.lower() == "voice":
            online = agent.is_effectively_online()
            print(f"[Listening for 5 seconds ({'online' if online else 'offline'} STT)...]")
            try:
                user_input = agent.voice.listen(online=online, duration_sec=5.0)
                print(f"Heard> {user_input}")
                if not user_input:
                    print("Agent> Didn't catch that.")
                    continue
            except Exception as exc:
                print(f"Agent> Voice error: {exc}")
                continue

        resp = agent.process(user_input)
        print(f"Agent [{resp.mode_used.upper()}]> {resp.text}")
        if resp.speak:
            agent.voice.speak_async(resp.text, online=agent.is_effectively_online())


def main() -> int:
    parser = argparse.ArgumentParser(description="Hybrid Windows AI Agent (Offline + Online)")
    parser.add_argument("--cli", action="store_true", help="Run in terminal mode instead of GUI")
    args = parser.parse_args()

    if args.cli:
        run_cli()
        return 0

    try:
        from ui.app import launch_gui
    except ImportError as exc:
        print(f"GUI dependencies missing ({exc}). Falling back to CLI mode.\n")
        run_cli()
        return 0

    try:
        launch_gui()
    except Exception:
        traceback.print_exc()
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
