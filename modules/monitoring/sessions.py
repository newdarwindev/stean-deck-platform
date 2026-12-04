"""Show the latest observed turn for each session in the provisioned project."""

from observations_api import Project


def main():
    sessions = {}
    for row in Project().observations():
        key = row.get("sessionId")
        if key:
            sessions.setdefault(key, row)
    print("Observed sessions · isolated project")
    for key, row in sessions.items():
        print(key, row["startTime"], row.get("traceName", ""))
    if not sessions:
        print("No reporting sessions")


if __name__ == "__main__":
    try:
        main()
    except (KeyError, OSError, ValueError):
        print("Session service unavailable")
