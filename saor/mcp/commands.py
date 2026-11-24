"""The agent guide as a command.

MCP offers resources to the client application, and many clients never show
them to the model. A tool reaches every agent, and the HTTP API gets it too.
"""

from ..core.registry import command, markdown_result
from ..core.schema import obj
from .server import read_guide


@command("get_guide", category="help",
         summary="Read the agent guide: data-model cheat-sheet and worked examples.",
         description="Call once, before your first multi-step edit. Same text as the resource saor://guide.",
         params=obj({}), activity=lambda p, r: "Read the agent guide")
def get_guide(ctx, p):
    return markdown_result(read_guide())
