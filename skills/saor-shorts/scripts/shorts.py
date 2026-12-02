"""Helpers for cutting shorts from a long recording with a timed transcript.

Standard library only; `pauses`, `offset` and `sizes` run the ffmpeg/ffprobe that Saor Studios already needs.

  python shorts.py lines    TRANSCRIPT [--from T] [--to T]
      Every transcript line with start, end and speaker. Use it to read the
      transcript and to find where sentences start and end.

  python shorts.py pauses   MEDIA T [T ...] [--window 1.5]
      The quiet gaps in MEDIA's sound around each time T, nearest first, with
      a suggested in-point (cut before speech) and out-point (cut after speech).
      Transcript times are only good to about a second; this finds the real gap.

  python shorts.py captions TRANSCRIPT --from T --to T [--max-chars 32] [--upper]
                            [--fix WRONG=RIGHT ...] [--keep-repeats] [--shift S]
                            [--style FILE --track ID [--id-prefix cap]]
      Caption chunks for the passage from..to, timed from the transcript and
      counted from --from (so 0 = the short's first frame). Stutters ("it's been
      it's been") are folded unless --keep-repeats; chunks that are only filler
      ("Right?", "Mhmm") are dropped unless --keep-filler. Lines starting
      "review:" (on stderr) point at captions a person should look at. With
      --style and --track it prints a ready `batch` {"commands": [...]} of add_text calls.

  python shorts.py offset   REFERENCE OTHER --at T1 --at T2 [--length 90] [--max-shift 20]
      How far OTHER's timeline is from REFERENCE's, by matching their sound:
      other_time = reference_time + delta. Measure inside long turns by the
      person on OTHER, at two places; use it when the verdict is "agreed".

  python shorts.py sizes    MEDIA [--from T] [--to T] [--step 10]
      The decoded picture size over time, as spans. Shows where a camera track
      drops to thumbnail size (a screen share was live) or has no picture.

Times are seconds (12.5) or [h:]mm:ss[.ms] (1:02:03.5). Output is JSON.
"""

import argparse
import json
import math
import re
import shutil
import struct
import subprocess
import sys
from pathlib import Path

# ----------------------------------------------------------------- time strings


def parse_time(text):
    """'75', '75.5', '1:15', '01:01:15.25' or '00:01:15,250' -> seconds."""
    text = str(text).strip().replace(",", ".")
    if ":" not in text:
        return float(text)
    seconds = 0.0
    for part in text.split(":"):
        seconds = seconds * 60 + float(part)
    return seconds


def clock(seconds):
    seconds = max(0.0, seconds)
    h, rest = divmod(seconds, 3600)
    m, s = divmod(rest, 60)
    return f"{int(h):02d}:{int(m):02d}:{s:05.2f}"


# ----------------------------------------------------------------- transcripts

STAMP = r"(\d{1,2}:\d{2}(?::\d{2})?(?:[.,]\d+)?)"
RESTREAM_HEAD = re.compile(rf"^{STAMP}\s+\[([^\]]+)\]\s*$")              # 00:01:02 [Speaker 1]
ONE_LINE = re.compile(rf"^\[?{STAMP}\]?\s*(?:\[([^\]]+)\]|([^:\[\]]{{1,40}}):)?\s*(.+)$")  # [00:01:02] Name: text
CUE = re.compile(rf"^{STAMP}\s*-->\s*{STAMP}")                            # SRT / WebVTT
WORDS_PER_SECOND = 2.6   # conversational speech; used only where the transcript gives no end time


def read_transcript(path):
    """Lines as [{start, end, speaker, text, turn}] from Restream .txt, SRT, WebVTT or '[hh:mm:ss] text' files.

    `turn` counts speaker turns / paragraphs (blank-line separated in Restream files).
    Where the file has start times only, a line ends where the next one starts, and lines
    that share one stamp split that time by length.
    """
    raw = Path(path).read_text(encoding="utf-8-sig", errors="replace").splitlines()
    if any(CUE.match(line.strip()) for line in raw[:50]):
        lines = _read_cues(raw)
    else:
        lines = _read_stamped(raw)
    if not lines:
        sys.exit(f"No timed lines found in {path}. Expected Restream .txt, SRT, WebVTT or '[hh:mm:ss] text' lines.")
    lines.sort(key=lambda l: l["start"])
    _fill_ends(lines)
    for line in lines:
        line["start"], line["end"] = round(line["start"], 3), round(line["end"], 3)
    return lines


def _read_cues(raw):
    lines, turn, i = [], 0, 0
    while i < len(raw):
        match = CUE.match(raw[i].strip())
        if not match:
            i += 1
            continue
        start, end = parse_time(match.group(1)), parse_time(match.group(2))
        i += 1
        text = []
        while i < len(raw) and raw[i].strip():
            text.append(raw[i].strip())
            i += 1
        content = re.sub(r"<[^>]+>", "", " ".join(text)).strip()
        speaker = None
        named = re.match(r"^(?:-\s*)?([A-Z][\w .'-]{0,30}):\s+(.*)$", content)
        if named:
            speaker, content = named.group(1), named.group(2)
        if content:
            turn += 1
            lines.append({"start": start, "end": end, "speaker": speaker, "text": content, "turn": turn})
    return lines


def _read_stamped(raw):
    lines, turn, current, pending = [], 0, None, None
    for row in raw:
        text = row.strip()
        if not text:
            pending = None
            current = None
            continue
        head = RESTREAM_HEAD.match(text)
        if head:
            speaker = head.group(2).strip()
            if current is None or speaker != current:
                turn += 1
                current = speaker
            pending = {"start": parse_time(head.group(1)), "speaker": speaker, "turn": turn}
            continue
        if pending is not None:
            lines.append({**pending, "text": text, "end": None})
            pending = None
            continue
        one = ONE_LINE.match(text)
        if one and ":" in one.group(1):
            speaker = (one.group(2) or one.group(3) or "").strip() or None
            if current is None or speaker != current:
                turn += 1
                current = speaker
            lines.append({"start": parse_time(one.group(1)), "speaker": speaker, "text": one.group(4).strip(),
                          "turn": turn, "end": None})
        elif lines:
            lines[-1]["text"] += " " + text           # a wrapped line
    return lines


def _speech_time(text):
    return max(0.6, len(text.split()) / WORDS_PER_SECOND)


def _fill_ends(lines):
    """Give every line an end; lines sharing one stamp share the time until the next stamp, by length."""
    i = 0
    while i < len(lines):
        j = i
        while j + 1 < len(lines) and abs(lines[j + 1]["start"] - lines[i]["start"]) < 1e-6:
            j += 1
        group = lines[i:j + 1]
        if all(l.get("end") is not None for l in group):
            i = j + 1
            continue
        start = group[0]["start"]
        natural = sum(_speech_time(l["text"]) for l in group)
        until = lines[j + 1]["start"] if j + 1 < len(lines) else start + natural
        span = min(until - start, natural + 1.0) if until > start else natural
        t = start
        for line in group:
            share = span * _speech_time(line["text"]) / natural
            line["start"], line["end"] = t, t + share
            t += share
        i = j + 1


def cmd_lines(args):
    lines = read_transcript(args.transcript)
    lo = parse_time(args.start) if args.start is not None else -1
    hi = parse_time(args.end) if args.end is not None else math.inf
    out = [l for l in lines if l["end"] > lo and l["start"] < hi]
    if args.json:
        print(json.dumps(out, ensure_ascii=False, indent=1))
        return
    turn = None
    for l in out:
        if l["turn"] != turn:
            turn = l["turn"]
            print(f"\n-- {l['speaker'] or 'speaker ?'}")
        print(f"{clock(l['start'])}-{clock(l['end'])}  {l['text']}")


# ----------------------------------------------------------------- captions

# Words a caption should not end on: the phrase obviously continues.
JOINERS = set("""a an the to of in on at for from with by and or but nor so as than that which who whom whose
if because while when where how what my your our their his her its this these those is are was were be been
i i'm i've i'll you we they he she it it's there's let's not no very just like""".split())


def collapse_repeats(text):
    """'it's been it's been good' -> 'it's been good': drop immediately repeated runs of 1-6 words."""
    words = text.split()
    key = [re.sub(r"[^\w']", "", w.lower()) for w in words]
    out, okey, i = [], [], 0
    while i < len(words):
        for n in (6, 5, 4, 3, 2, 1):
            if len(okey) >= n and key[i:i + n] == okey[-n:] and all(key[i:i + n]):
                i += n
                break
        else:
            out.append(words[i])
            okey.append(key[i])
            i += 1
    return " ".join(out)


def split_phrases(text, max_chars):
    """Split a line into caption chunks of at most max_chars.

    Chooses the breaks that keep chunks near two thirds of max_chars, prefer breaking after
    sentence or clause punctuation, and never end a chunk on a joining word ("to", "of", "the"...).
    """
    words = text.split()
    if not words:
        return []
    target = max_chars * 0.66

    def chunk_cost(i, j):          # words[i:j] as one chunk
        length = len(" ".join(words[i:j]))
        if length > max_chars and j - i > 1:
            return None
        cost = ((length - target) / target) ** 2
        last = words[j - 1]
        if j < len(words):
            if re.search(r"[.!?]$", last):
                cost += 0.0
            elif re.search(r"[,;:…]$|\.\.\.$", last):
                cost += 0.15
            elif re.sub(r"[^\w']", "", last.lower()) in JOINERS:
                cost += 1.5
            else:
                cost += 0.5
        return cost

    best = [0.0] + [None] * len(words)
    back = [0] * (len(words) + 1)
    for j in range(1, len(words) + 1):
        for i in range(j - 1, -1, -1):
            if best[i] is None:
                continue
            cost = chunk_cost(i, j)
            if cost is None:
                break
            total = best[i] + cost
            if best[j] is None or total < best[j]:
                best[j], back[j] = total, i
    chunks, j = [], len(words)
    while j > 0:
        chunks.append(" ".join(words[back[j]:j]))
        j = back[j]
    return chunks[::-1]


FILLER = {"right", "mhmm", "mhm", "mm", "hmm", "uh", "um", "uhm", "er", "yeah", "yep", "okay", "ok", "so", "like",
          "well", "and", "youknow", "imean"}
# A short that opens on one of these is usually mid-sentence or warming up ("and then...", "was a human...").
CONNECTORS = {"and", "so", "but", "like", "because", "right", "yeah", "okay", "ok", "um", "uh", "or", "then", "which",
              "was", "were", "is", "are", "to", "of"}


def is_filler(text):
    """'Right?', 'Mhmm.', 'You know?', 'Yeah. Yeah.': a chunk with nothing to read."""
    plain = re.sub(r"\b(you know|i mean)\b", lambda m: m.group(1).replace(" ", ""), text.lower())
    words = [w for w in (re.sub(r"[^\w']", "", w) for w in plain.split()) if w]
    return 0 < len(words) <= 4 and all(w in FILLER for w in words)


def review_notes(captions):
    """Things a person should look at before the captions go out."""
    notes = []
    if captions:
        first = re.sub(r"[^\w']", "", captions[0]["text"].split()[0].lower())
        if first in CONNECTORS or captions[0]["text"][:1].islower():
            notes.append(f"the first caption starts {captions[0]['text'][:30]!r}: is that the start of a sentence "
                         "that stands alone? If not, move the in-point to the sentence that carries the idea")
    for k, c in enumerate(captions):
        if c["text"].rstrip().endswith(("...", "…")):
            notes.append(f"caption {k} {c['text']!r} trails off: a false start or a cut-off; reword it, "
                         "join it to the next one or drop it")
    return notes


def apply_fixes(text, fixes):
    for wrong, right in fixes:
        text = re.sub(rf"(?<!\w){re.escape(wrong)}(?!\w)", right, text, flags=re.IGNORECASE)
    return text


def cmd_captions(args):
    lines = read_transcript(args.transcript)
    lo, hi = parse_time(args.start), parse_time(args.end)
    fixes = []
    for item in args.fix or []:
        if "=" not in item:
            sys.exit(f"--fix needs WRONG=RIGHT, got {item!r}")
        fixes.append(tuple(item.split("=", 1)))
    chunks = []
    for line in lines:
        if line["end"] <= lo or line["start"] >= hi:
            continue
        text = apply_fixes(line["text"], fixes)
        if not args.keep_repeats:
            text = collapse_repeats(text)
        parts = split_phrases(text, args.max_chars)
        weights = [len(p) + 3 for p in parts]
        t = line["start"]
        for part, weight in zip(parts, weights):
            d = (line["end"] - line["start"]) * weight / sum(weights)
            a, b = max(t, lo), min(t + d, hi)
            if not args.keep_filler and is_filler(part):
                t += d
                continue
            if b - a > 0.05:
                chunks.append({"start": a - lo + args.shift, "end": b - lo + args.shift,
                               "speaker": line["speaker"], "text": part.upper() if args.upper else part})
            t += d
    # Fold a chunk that is too short to read into its neighbour (same speaker, still within max_chars).
    k = 0
    while k < len(chunks):
        chunk = chunks[k]
        if chunk["end"] - chunk["start"] < args.min_duration:
            for other in (k + 1, k - 1):
                if 0 <= other < len(chunks) and chunks[other]["speaker"] == chunk["speaker"]:
                    a, b = sorted((k, other))
                    text = chunks[a]["text"] + " " + chunks[b]["text"]
                    if len(text) <= args.max_chars and chunks[b]["start"] - chunks[a]["end"] < 0.4:
                        chunks[a] = {**chunks[a], "end": chunks[b]["end"], "text": text}
                        del chunks[b]
                        k = a - 1
                        break
        k += 1
    # Close tiny gaps so captions do not flicker, and give very short chunks a readable minimum.
    for k, chunk in enumerate(chunks):
        nxt = chunks[k + 1]["start"] if k + 1 < len(chunks) else None
        if nxt is not None and 0 < nxt - chunk["end"] < 0.4:
            chunk["end"] = nxt
        if chunk["end"] - chunk["start"] < args.min_duration:
            want = chunk["start"] + args.min_duration
            if nxt is None or want <= nxt:
                chunk["end"] = want
            elif chunks[k + 1]["end"] - want >= args.min_duration:   # borrow from the next chunk
                chunk["end"] = chunks[k + 1]["start"] = want
    # Round each boundary once, so one caption's end is exactly the next one's start (the editor
    # refuses clips on one track that overlap by more than a microsecond).
    out, previous_end = [], -1.0
    for c in chunks:
        start, end = max(round(c["start"], 3), previous_end), round(c["end"], 3)
        if end - start > 0.05:
            out.append({"start": start, "duration": round(end - start, 3), "speaker": c["speaker"], "text": c["text"]})
            previous_end = end
    for note in review_notes(out):
        print("review:", note, file=sys.stderr)
    if args.style:
        if not args.track:
            sys.exit("--style needs --track (the caption track id).")
        style = json.loads(Path(args.style).read_text(encoding="utf-8"))
        commands = [{"name": "add_text", "params": {**style, "id": f"{args.id_prefix}{k:02d}", "trackId": args.track,
                                                    "content": c["text"], "start": c["start"],
                                                    "duration": c["duration"]}}
                    for k, c in enumerate(out)]
        print(json.dumps({"commands": commands}, ensure_ascii=False, indent=1))
    else:
        print(json.dumps(out, ensure_ascii=False, indent=1))


# ----------------------------------------------------------------- audio

def ffmpeg_path():
    path = shutil.which("ffmpeg")
    if not path:
        sys.exit("ffmpeg was not found on PATH (Saor Studios needs it too).")
    return path


def decode(media, start, length, rate):
    """Mono signed 16-bit samples of `media` from `start` for `length` seconds (silence-padded before 0)."""
    pad = max(0.0, -start)
    command = [ffmpeg_path(), "-hide_banner", "-nostdin", "-v", "error", "-ss", f"{max(0.0, start):.3f}",
               "-t", f"{max(0.01, length - pad):.3f}", "-i", str(media), "-map", "0:a:0", "-ac", "1",
               "-ar", str(rate), "-f", "s16le", "-"]
    proc = subprocess.run(command, capture_output=True)
    if proc.returncode != 0:
        sys.exit(f"ffmpeg could not read the sound of {media}: {proc.stderr.decode('utf-8', 'replace')[-500:]}")
    data = proc.stdout
    samples = list(struct.unpack(f"<{len(data) // 2}h", data[: len(data) // 2 * 2]))
    return [0] * int(pad * rate) + samples


def envelope_db(samples, rate, hop):
    """RMS level in dBFS per `hop` seconds."""
    n = max(1, int(rate * hop))
    out = []
    for i in range(0, len(samples) - n + 1, n):
        block = samples[i:i + n]
        rms = math.sqrt(sum(s * s for s in block) / n) / 32768
        out.append(20 * math.log10(rms) if rms > 0 else -120.0)
    return out


def cmd_pauses(args):
    rate, hop = 16000, 0.02
    results = []
    for raw in args.times:
        t = parse_time(raw)
        start = t - args.window
        levels = envelope_db(decode(args.media, start, 2 * args.window, rate), rate, hop)
        if not levels:
            results.append({"time": round(t, 3), "error": "no sound decoded here"})
            continue
        ordered = sorted(levels)
        floor = ordered[int(len(ordered) * 0.1)]
        speech = ordered[int(len(ordered) * 0.85)]
        threshold = max(floor + 6, speech - 22)
        gaps, run = [], None
        for k, level in enumerate(levels + [0.0]):
            if level < threshold and k < len(levels):
                run = k if run is None else run
            elif run is not None:
                a, b = start + run * hop, start + k * hop
                if b - a >= args.min_gap:
                    gaps.append({"from": round(a, 3), "to": round(b, 3), "length": round(b - a, 3),
                                 "in": round(max(a, b - 0.12), 3), "out": round(min(b, a + 0.15), 3),
                                 "distance": round(min(abs(t - a), abs(t - b)) if not a <= t <= b else 0, 3)})
                run = None
        gaps.sort(key=lambda g: (g["distance"], -g["length"]))
        results.append({"time": round(t, 3), "speechDb": round(speech, 1), "quietDb": round(floor, 1),
                        "gaps": gaps[: args.limit],
                        "note": None if gaps else "no pause here: the speech runs through; move the cut "
                                                  "to another sentence boundary or widen --window"})
    print(json.dumps({"media": str(args.media), "results": results,
                      "how": "Cut a short's start at a gap's 'in' (just before speech) and its end at a gap's "
                             "'out' (just after speech). Times are on MEDIA's own timeline."}, indent=1))


def _normalise(values):
    values = [max(v, -70.0) for v in values]
    mean = sum(values) / len(values)
    values = [v - mean for v in values]
    norm = math.sqrt(sum(v * v for v in values)) or 1.0
    return [v / norm for v in values]


def measure_offset(reference, other, at, length, shift):
    rate, hop = 4000, 0.01
    ref = envelope_db(decode(reference, at, length, rate), rate, hop)
    oth = envelope_db(decode(other, at - shift, length + 2 * shift, rate), rate, hop)
    if len(ref) < 100 or len(oth) < len(ref):
        return {"at": at, "error": "not enough sound decoded here"}
    ref_n = _normalise(ref)
    scores = []
    for lag in range(0, 2 * int(shift / hop) + 1):
        window = oth[lag:lag + len(ref)]
        if len(window) < len(ref):
            break
        scores.append((sum(a * b for a, b in zip(ref_n, _normalise(window))), lag))
    scores.sort(reverse=True)
    best, lag = scores[0]
    runner = next((s for s, l in scores if abs(l - lag) > 50), 0.0)  # best match at least 0.5 s away
    clear = best >= 0.3 and best >= 2 * runner
    return {"at": at, "delta": round(lag * hop - shift, 3), "match": round(best, 3), "nextBest": round(runner, 3),
            "clear": clear}


def cmd_offset(args):
    points = [measure_offset(args.reference, args.other, parse_time(at), args.length, args.max_shift)
              for at in (args.at or ["300"])]
    clear = [p for p in points if p.get("clear")]
    deltas = sorted(p["delta"] for p in clear)
    if len(points) < 2:
        verdict = "measure at a second place (another --at) to confirm"
    elif len(clear) >= 2 and deltas[-1] - deltas[0] <= 0.05:
        verdict = "agreed"
    elif len(clear) >= 2:
        verdict = "the clear measurements disagree: the offset drifts or one is wrong; measure at more places"
    else:
        verdict = "not clear: measure where the person on OTHER talks for a long stretch (see the transcript)"
    delta = deltas[len(deltas) // 2] if deltas else None
    print(json.dumps({"reference": str(args.reference), "other": str(args.other), "points": points,
                      "delta": delta, "verdict": verdict,
                      "how": None if delta is None else
                      f"other_time = reference_time + ({delta}). A clip of OTHER that lines up with reference "
                      f"time R needs trimStart = R + ({delta})."}, indent=1))


def cmd_sizes(args):
    """Decoded picture size over time: shows where a camera track drops to thumbnail size (screen share)."""
    probe = shutil.which("ffprobe")
    if not probe:
        sys.exit("ffprobe was not found on PATH (Saor Studios needs it too).")
    lo, hi = parse_time(args.start), parse_time(args.end) if args.end else None
    if hi is None:
        out = subprocess.run([probe, "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0",
                              str(args.media)], capture_output=True, text=True)
        hi = float(out.stdout.strip() or 0)
    times = []
    t = lo
    while t <= hi:
        times.append(round(t, 3))
        t += args.step
    sizes = []
    for k in range(0, len(times), 200):   # keep the command line short
        batch = times[k:k + 200]
        intervals = ",".join(f"{t}%+#1" for t in batch)
        out = subprocess.run([probe, "-v", "error", "-read_intervals", intervals, "-select_streams", "v:0",
                              "-show_entries", "frame=width,height,best_effort_timestamp_time",
                              "-of", "compact=p=0", str(args.media)], capture_output=True, text=True)
        rows = []
        for line in out.stdout.splitlines():
            fields = dict(part.split("=", 1) for part in line.strip().split("|") if "=" in part)
            try:
                rows.append((float(fields["best_effort_timestamp_time"]), int(fields["width"]),
                             int(fields["height"])))
            except (KeyError, ValueError):
                continue
        rows.sort()
        for t in batch:   # the first decoded frame at or after each sample time
            match = next(((w, h) for ts, w, h in rows if ts >= t - 0.05), None)
            sizes.append((t, match))
    spans = []
    for t, size in sizes:
        label = f"{size[0]}x{size[1]}" if size else "no picture"
        if spans and spans[-1]["size"] == label:
            spans[-1]["to"] = t
        else:
            spans.append({"from": t, "to": t, "size": label})
    print(json.dumps({"media": str(args.media), "step": args.step,
                      "spans": [{**s, "fromClock": clock(s["from"]), "toClock": clock(s["to"])} for s in spans],
                      "how": "Times are on MEDIA's own timeline, sampled every step seconds, so each change "
                             "happened within one step before the span's 'from'."}, indent=1))


# ----------------------------------------------------------------- main

def main():
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(encoding="utf-8", errors="replace")
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("lines", help="list transcript lines with start, end and speaker")
    p.add_argument("transcript")
    p.add_argument("--from", dest="start")
    p.add_argument("--to", dest="end")
    p.add_argument("--json", action="store_true")
    p.set_defaults(run=cmd_lines)

    p = sub.add_parser("captions", help="timed caption chunks for a passage")
    p.add_argument("transcript")
    p.add_argument("--from", dest="start", required=True)
    p.add_argument("--to", dest="end", required=True)
    p.add_argument("--max-chars", type=int, default=32)
    p.add_argument("--min-duration", type=float, default=0.7)
    p.add_argument("--upper", action="store_true", help="capital letters")
    p.add_argument("--fix", action="append", metavar="WRONG=RIGHT", help="replace a misheard word (repeatable)")
    p.add_argument("--keep-repeats", action="store_true", help="keep stutters such as 'it's been it's been'")
    p.add_argument("--keep-filler", action="store_true", help="keep chunks that are only 'Right?', 'Mhmm', 'Yeah'...")
    p.add_argument("--shift", type=float, default=0.0, help="add S seconds to every caption time")
    p.add_argument("--style", help="JSON file of add_text params (x, y, style...) for every caption")
    p.add_argument("--track", help="caption track id (with --style)")
    p.add_argument("--id-prefix", default="cap")
    p.set_defaults(run=cmd_captions)

    p = sub.add_parser("pauses", help="quiet gaps near cut points")
    p.add_argument("media")
    p.add_argument("times", nargs="+")
    p.add_argument("--window", type=float, default=1.5, help="seconds searched either side (default 1.5)")
    p.add_argument("--min-gap", type=float, default=0.12)
    p.add_argument("--limit", type=int, default=3)
    p.set_defaults(run=cmd_pauses)

    p = sub.add_parser("offset", help="time offset between two recordings of the same session")
    p.add_argument("reference")
    p.add_argument("other")
    p.add_argument("--at", action="append",
                   help="reference time to measure at, inside a long turn by the person on OTHER; give it twice")
    p.add_argument("--length", type=float, default=90.0)
    p.add_argument("--max-shift", type=float, default=20.0)
    p.set_defaults(run=cmd_offset)

    p = sub.add_parser("sizes", help="picture size over time (finds thumbnail-size camera sections)")
    p.add_argument("media")
    p.add_argument("--from", dest="start", default="0")
    p.add_argument("--to", dest="end")
    p.add_argument("--step", type=float, default=10.0)
    p.set_defaults(run=cmd_sizes)

    args = parser.parse_args()
    args.run(args)


if __name__ == "__main__":
    main()
