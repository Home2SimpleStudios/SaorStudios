// <NumberField> — numeric input with drag-to-scrub label, arrow-key stepping,
// unit suffix and clamping.
//
// Event contract (the inspector depends on it):
//   onInput(v)  fires continuously while the user scrubs (live preview, no undo entry)
//   onCommit(v, { via }) fires once when an edit is finished: scrub release, Enter, blur,
//               or each arrow-key step. Create undo entries / send commands here.
//               via: 'scrub' (label drag released) | 'type' (Enter/blur after typing)
//                    | 'step' (arrow key) — e.g. coalesce undo only for repeated steps.
import { html, useRef, useState } from '../lib/html.js';

const decimalsOf = (n) => {
  const s = String(n);
  return s.includes('.') ? s.length - s.indexOf('.') - 1 : 0;
};

/**
 * @param {object} p
 * @param {number} p.value
 * @param {(v:number)=>void} [p.onInput]
 * @param {(v:number, info:{via:'scrub'|'type'|'step'})=>void} [p.onCommit]
 * @param {string|*} [p.label]    short label inside the field (text like "X" or an <Icon>); drag it to scrub
 * @param {string} [p.unit]       suffix shown after the number ("px", "%", "°", "s", "×")
 * @param {number} [p.min=-Infinity]
 * @param {number} [p.max=Infinity]
 * @param {number} [p.step=1]     arrow-key step (Shift ×10, Alt ×0.1)
 * @param {number} [p.scrubStep]  value change per pixel dragged (defaults to step)
 * @param {number} [p.precision]  decimals shown (defaults to decimals of step)
 * @param {boolean} [p.disabled]
 * @param {string} [p['aria-label']]  required when there is no label
 */
export function NumberField({
  value, onInput, onCommit, label, unit, min = -Infinity, max = Infinity, step = 1,
  scrubStep, precision, disabled = false, class: cls = '', id, ...rest
}) {
  const [draft, setDraft] = useState(null);
  const [scrubbing, setScrubbing] = useState(false);
  const inputRef = useRef(null);
  const drag = useRef(null);
  const digits = precision ?? decimalsOf(step);

  const clampRound = (v) => {
    const f = 10 ** digits;
    return Math.min(max, Math.max(min, Math.round(v * f) / f));
  };
  const format = (v) => (Number.isFinite(v) ? v.toFixed(digits) : '');
  const emit = (v, via) => {
    onInput?.(v);
    onCommit?.(v, { via });
  };
  const multiplier = (e) => (e.shiftKey ? 10 : e.altKey ? 0.1 : 1);

  // ---- typing ----
  const commitDraft = () => {
    if (draft == null) return;
    const parsed = parseFloat(draft);
    setDraft(null);
    if (Number.isFinite(parsed)) {
      const v = clampRound(parsed);
      if (v !== value) emit(v, 'type');
    }
  };
  const onKeyDown = (e) => {
    if (e.key === 'ArrowUp' || e.key === 'ArrowDown') {
      e.preventDefault();
      const dir = e.key === 'ArrowUp' ? 1 : -1;
      const base = draft != null && Number.isFinite(parseFloat(draft)) ? parseFloat(draft) : value;
      setDraft(null);
      emit(clampRound(base + dir * step * multiplier(e)), 'step');
    } else if (e.key === 'Enter') {
      commitDraft();
      e.currentTarget.select();
    } else if (e.key === 'Escape') {
      setDraft(null);
      e.currentTarget.blur();
    }
  };

  // ---- scrubbing on the label ----
  const onPointerDown = (e) => {
    if (disabled || e.button !== 0) return;
    e.preventDefault();
    e.currentTarget.setPointerCapture(e.pointerId);
    drag.current = { x: e.clientX, start: value, last: value, moved: false };
  };
  const onPointerMove = (e) => {
    const d = drag.current;
    if (!d) return;
    const dx = e.clientX - d.x;
    if (!d.moved && Math.abs(dx) < 3) return;
    if (!d.moved) { d.moved = true; setScrubbing(true); document.body.classList.add('is-scrubbing'); }
    const v = clampRound(d.start + dx * (scrubStep ?? step) * multiplier(e));
    if (v !== d.last) { d.last = v; onInput?.(v); }
  };
  const onPointerUp = () => {
    const d = drag.current;
    drag.current = null;
    if (!d) return;
    if (d.moved) {
      setScrubbing(false);
      document.body.classList.remove('is-scrubbing');
      onCommit?.(d.last, { via: 'scrub' });
    } else {
      inputRef.current?.focus();
      inputRef.current?.select();
    }
  };

  const classes = ['number-field', scrubbing && 'is-scrubbing', disabled && 'is-disabled', cls].filter(Boolean).join(' ');
  return html`
    <div class=${classes}>
      ${label && html`
        <span
          class="number-field-label"
          aria-hidden="true"
          title=${disabled ? undefined : 'Drag to adjust'}
          onPointerDown=${onPointerDown}
          onPointerMove=${onPointerMove}
          onPointerUp=${onPointerUp}
          onPointerCancel=${onPointerUp}
        >${label}</span>
      `}
      <input
        ref=${inputRef}
        id=${id}
        class="number-field-input"
        type="text"
        inputmode="decimal"
        spellcheck="false"
        autocomplete="off"
        role="spinbutton"
        aria-valuenow=${value}
        aria-valuemin=${Number.isFinite(min) ? min : undefined}
        aria-valuemax=${Number.isFinite(max) ? max : undefined}
        aria-label=${rest['aria-label'] ?? (typeof label === 'string' ? label : undefined)}
        disabled=${disabled}
        value=${draft ?? format(value)}
        onInput=${(e) => setDraft(e.currentTarget.value)}
        onKeyDown=${onKeyDown}
        onBlur=${commitDraft}
        onFocus=${(e) => e.currentTarget.select()}
      />
      ${unit && html`<span class="number-field-unit" aria-hidden="true">${unit}</span>`}
    </div>
  `;
}
