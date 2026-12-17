"""Turn two-step sign-in off for one account, for someone who lost their phone and their backup codes.

    python scripts/reset_two_step.py <username>

Run it on the server itself. The person can then sign in with their password and set it up again."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

from core import two_step  # noqa: E402
from core.auth import audit_log, get_user_by_username, revoke_user_access  # noqa: E402


def main(argv):
    if len(argv) != 1:
        print(__doc__)
        return 2
    user = get_user_by_username(argv[0])
    if not user:
        print("No such user.")
        return 1
    two_step.disable(user["id"])
    revoke_user_access(user["id"])
    audit_log("two_step_reset", user_id=user["id"], username=user["username"], detail={"by": "script"})
    print(f"Two-step sign-in is off for {user['username']}, and their sessions were ended.")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
