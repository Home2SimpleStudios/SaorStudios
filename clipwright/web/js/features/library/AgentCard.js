// "Connect an AI agent" card: the MCP URL and the one-line setup command.
import { html, useState } from '../../lib/html.js';
import { Icon, IconButton, toast } from '../../ui/index.js';
import { useAgentPresence } from '../../core/hooks.js';

const mcpUrl = () => `${location.origin}/mcp`;
const setupCommand = () => `claude mcp add --transport http clipwright ${mcpUrl()}`;

function CopyRow({ text, label }) {
  const [copied, setCopied] = useState(false);
  const copy = async () => {
    try {
      await navigator.clipboard.writeText(text);
      setCopied(true);
      setTimeout(() => setCopied(false), 1600);
    } catch {
      toast('Copying is blocked here; select the text and copy it by hand.', { kind: 'warning' });
    }
  };
  return html`
    <div class="agent-card-url">
      <code class="agent-card-code" title=${text}>${text}</code>
      <${IconButton} icon=${copied ? 'check' : 'copy'} label=${copied ? 'Copied' : label} onClick=${copy} />
    </div>
  `;
}

/** `detailed` adds the setup command (Activity tab); elsewhere the card stays compact. */
export function AgentCard({ detailed = false }) {
  const status = useAgentPresence();
  const connected = status !== 'disconnected';
  return html`
    <div class=${`agent-card ${connected ? 'is-connected' : ''}`}>
      <div class="agent-card-head">
        <span class="agent-card-icon"><${Icon} name="plug" size="sm" /></span>
        <span class="agent-card-title">${connected ? 'AI agent active' : 'Connect an AI agent'}</span>
        ${connected && html`<span class=${`status-dot status-dot--agent ${status === 'acting' ? 'is-live' : ''}`} aria-hidden="true" />`}
      </div>
      <p class="agent-card-text">${connected
        ? 'An agent ran a command in the last 5 minutes. Its edits show up live.'
        : 'Add this MCP server to any MCP client so an agent can edit with you.'}</p>
      ${detailed && !connected && html`
        <p class="agent-card-text">One-line setup from a terminal (other MCP clients: see <code>docs/MCP.md</code>):</p>
        <${CopyRow} text=${setupCommand()} label="Copy setup command" />
        <p class="agent-card-text">MCP URL (streamable HTTP):</p>
      `}
      <${CopyRow} text=${mcpUrl()} label="Copy MCP URL" />
    </div>
  `;
}
