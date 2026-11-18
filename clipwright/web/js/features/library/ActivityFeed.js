// Activity tab: every command run by the agent (MCP), this GUI or scripts (HTTP),
// oldest at the top, auto-scrolling to the newest unless the user scrolled up.
import { html, useEffect, useLayoutEffect, useRef, useState } from '../../lib/html.js';
import { EmptyState, Icon, Tabs } from '../../ui/index.js';
import { useNow, useStore } from '../../core/hooks.js';
import { actorOf, relativeTime } from '../../core/activity.js';

const ACTOR = {
  agent: { icon: 'bot', label: 'Agent' },
  user: { icon: 'user', label: 'You' },
  api: { icon: 'terminal', label: 'Script (HTTP API)' },
};

function ActivityItem({ entry, now }) {
  const actor = actorOf(entry);
  return html`
    <li class=${`activity-item activity-item--${actor} ${entry.ok ? 'is-ok' : 'is-error'}`}>
      <span class="activity-avatar" title=${ACTOR[actor].label} aria-label=${ACTOR[actor].label}>
        <${Icon} name=${ACTOR[actor].icon} size="sm" />
      </span>
      <div class="activity-content">
        <div class="activity-row">
          <code class="activity-tool">${entry.name}</code>
          <time class="activity-time" datetime=${entry.at} title=${new Date(entry.at).toLocaleString()}>${relativeTime(entry.at, now)}</time>
        </div>
        <p class="activity-summary">${entry.ok ? entry.summary : entry.error?.message ?? entry.error ?? entry.summary}</p>
      </div>
      <span class="activity-status" aria-label=${entry.ok ? 'Succeeded' : 'Failed'}>
        <${Icon} name=${entry.ok ? 'check' : 'error'} size="sm" />
      </span>
    </li>
  `;
}

export function ActivityFeed({ scroller }) {
  const activity = useStore((s) => s.activity);
  const [who, setWho] = useState('all');
  const now = useNow(10000);
  const stickToBottom = useRef(true);
  const list = activity.filter((a) => who === 'all' || actorOf(a) === who);

  // Follow new entries while the user is at the bottom of the scroll container.
  useEffect(() => {
    const el = scroller?.current;
    if (!el) return undefined;
    const onScroll = () => { stickToBottom.current = el.scrollHeight - el.scrollTop - el.clientHeight < 24; };
    el.addEventListener('scroll', onScroll);
    return () => el.removeEventListener('scroll', onScroll);
  }, [scroller]);
  useLayoutEffect(() => {
    const el = scroller?.current;
    if (el && stickToBottom.current) el.scrollTop = el.scrollHeight;
  }, [list.length, who]);

  return html`
    <div class="activity">
      <div class="activity-filters">
        <${Tabs} variant="pill" idPrefix="activity" aria-label="Filter activity" value=${who} onChange=${setWho}
          items=${[{ id: 'all', label: 'All' }, { id: 'agent', label: 'Agent' }, { id: 'user', label: 'You' }]} />
      </div>
      ${list.length
        ? html`<ol class="activity-list" aria-live="polite">${list.map((a) => html`<${ActivityItem} key=${a.id} entry=${a} now=${now} />`)}</ol>`
        : html`<${EmptyState} compact icon="activity" title="Nothing here yet"
            description=${who === 'agent' ? 'Commands an agent runs over MCP show up here as it works.' : 'Every edit shows up here as it happens.'} />`}
    </div>
  `;
}
