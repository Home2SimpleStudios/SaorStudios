"""The one error type commands raise.

Every failure an agent or the GUI can see is a CommandError with a stable
machine-readable `code` and a human/agent-readable `message` that says what
was wrong and what would be valid. HTTP maps `code` to a status; MCP returns
the message as an error result.
"""

# code -> HTTP status. Keep this list short; prefer a precise message over a new code.
HTTP_STATUS = {
    "invalid_params": 422,   # params failed schema or range validation
    "unknown_command": 404,  # no command with that name
    "not_found": 404,        # an id (clip, track, asset, project, job...) does not exist
    "conflict": 409,         # e.g. clips would overlap on a track
    "locked": 409,           # the target track is locked
    "invalid_state": 409,    # e.g. nothing to undo, project is not open
    "unsupported": 400,      # valid request the current build cannot do
    "internal": 500,         # a bug; message carries the exception text
}


class CommandError(Exception):
    def __init__(self, code, message, details=None):
        super().__init__(message)
        self.code = code if code in HTTP_STATUS else "internal"
        self.message = message
        self.details = details

    @property
    def http_status(self):
        return HTTP_STATUS[self.code]

    def to_dict(self):
        error = {"code": self.code, "message": self.message}
        if self.details is not None:
            error["details"] = self.details
        return error


def not_found(kind, wanted, existing_ids):
    """Build a not_found error that lists the ids an agent could use instead."""
    ids = list(existing_ids)
    shown = ", ".join(ids[:20]) + (" ..." if len(ids) > 20 else "")
    hint = f"Existing {kind} ids: {shown}." if ids else f"There are no {kind}s yet."
    return CommandError("not_found", f"No {kind} with id '{wanted}'. {hint}", {"kind": kind, "id": wanted})
