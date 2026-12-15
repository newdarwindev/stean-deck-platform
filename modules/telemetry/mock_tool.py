"""Print one prerecorded exhibit card for Codex's read-only fixture tool call."""

import argparse

from mock_llm import FIXTURES


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("fixture", choices=FIXTURES)
    print(FIXTURES[parser.parse_args().fixture]["tool_output"])
