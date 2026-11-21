// Agent presence and activity-feed helpers (ARCHITECTURE 10.10). Pure module.

export const ACTING_MS = 2500;
// MCP is stateless (no session to watch), so "connected" means "used recently".
export const CONNECTED_MS = 5 * 60 * 1000;

/** Time of the newest MCP entry (ms since epoch), or null. */
function lastAgentAt(activity) {
  for (let i = activity.length - 1; i >= 0; i--) if (activity[i].source === 'mcp') return Date.parse(activity[i].at);
  return null;
}

/**
 * 'acting' when an MCP command arrived in the last 2.5 s, 'connected' when one
 * arrived in the last 5 minutes, otherwise 'disconnected'.
 */
export function agentPresence(activity, now = Date.now()) {
  const last = lastAgentAt(activity);
  if (last === null) return 'disconnected';
  const age = now - last;
  return age < ACTING_MS ? 'acting' : age < CONNECTED_MS ? 'connected' : 'disconnected';
}

/** Milliseconds until 'acting' turns into 'connected' (null if not acting). */
export function actingRemainingMs(activity, now = Date.now()) {
  const last = lastAgentAt(activity);
  const left = last === null ? 0 : last + ACTING_MS - now;
  return left > 0 ? left : null;
}

/** Milliseconds until agentPresence() changes without new activity (null if it never will). */
export function nextPresenceChangeMs(activity, now = Date.now()) {
  const last = lastAgentAt(activity);
  if (last === null) return null;
  for (const limit of [ACTING_MS, CONNECTED_MS]) if (last + limit - now > 0) return last + limit - now;
  return null;
}

/** Who issued an activity entry: 'agent' (MCP), 'user' (this GUI) or 'api' (scripts/HTTP). */
export const actorOf = (entry) => ({ mcp: 'agent', gui: 'user' }[entry.source] ?? 'api');

/** "just now", "12 s ago", "5 min ago", "2 h ago", "3 d ago". */
export function relativeTime(iso, now = Date.now()) {
  const s = Math.max(0, Math.round((now - Date.parse(iso)) / 1000));
  if (s < 5) return 'just now';
  if (s < 60) return `${s} s ago`;
  if (s < 3600) return `${Math.floor(s / 60)} min ago`;
  if (s < 86400) return `${Math.floor(s / 3600)} h ago`;
  return `${Math.floor(s / 86400)} d ago`;
}
