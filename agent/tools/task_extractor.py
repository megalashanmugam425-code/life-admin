"""
Task Extraction Tool (T1)

Parses natural-language input and extracts ONLY actionable tasks.

Handles:
  - Multi-task lists inside one sentence: "I have Python assignment,
    test and LeetCode" -> 3 separate tasks.
  - Task + duration continuation: "I have an interview next Monday and
    need 1 hour to prepare" -> 1 task with a 1h duration.
  - Single-task sentences with explicit duration/deadline.
  - Typed input (punctuated) and voice transcripts (no punctuation).

Explicit durations and deadlines are preserved. When a task states no
duration, `duration` is left None and `duration_assumed` flags that the
scheduler had to fall back to 1h — the UI asks the user to confirm it.
"""

import re
from typing import Optional

# ── Task type -> keywords + importance weight ─────────────────────────────────
TASK_PATTERNS = {
    "assignment":  {"keywords": ["assignment", "homework", "problem set", "ps", "lab report"], "weight": 0.8},
    "exam":        {"keywords": ["test", "exam", "quiz", "midterm", "final", "semester exam"], "weight": 0.95},
    "project":     {"keywords": ["project", "presentation", "report", "thesis"],                "weight": 0.75},
    "application": {"keywords": ["application", "apply", "internship", "scholarship"],         "weight": 0.7},
    "interview":   {"keywords": ["interview", "interviews"],                                    "weight": 0.9},
    "meeting":     {"keywords": ["meeting", "call", "appointment", "doctor", "dentist"],       "weight": 0.6},
    "payment":     {"keywords": ["bill", "pay", "payment", "fee", "rent"],                     "weight": 0.85},
    "errand":      {"keywords": ["buy", "groceries", "pickup", "laundry", "clean"],            "weight": 0.3},
    "reading":     {"keywords": ["read", "reading", "chapter"],                                 "weight": 0.4},
    "email":       {"keywords": ["email", "reply", "respond"],                                  "weight": 0.5},
    "study":       {"keywords": ["study", "studying", "revision", "revise"],                     "weight": 0.85},
    "coding":      {"keywords": ["leetcode", "hackerrank", "codeforces", "coding practice",
                                  "practice problems", "algorithms"],                          "weight": 0.6},
    "prep":        {"keywords": ["prepare", "preparation"],                                     "weight": 0.8},
}

# Canonical title expansions for bare/short items — meaningful names,
# no invented details (the user's own expected labels).
TITLE_EXPANSIONS = {
    "test": "Test preparation",
    "exam": "Exam preparation",
    "midterm": "Midterm preparation",
    "final": "Final preparation",
    "quiz": "Quiz preparation",
    "leetcode": "LeetCode practice",
    "hackerrank": "HackerRank practice",
    "codeforces": "Codeforces practice",
    "interview": "Prepare for interview",
    "revision": "Revision",
    "studying": "Study session",
}

# Items that are duration/continuation clauses, never standalone tasks
NON_TASK_CLAUSE = re.compile(
    r"^\s*(need\s+\d+|needs?\s+\d+|takes?\s+\d+|will\s+take|that\s+will\s+take|"
    r"taking\s+\d+|to\s+prepare|and\s+need)",
    re.IGNORECASE,
)

# Sentences describing available time — not tasks
AVAILABILITY_PATTERN = re.compile(
    r"\bi\s+have\b.{0,30}\b(available|free)\b"
    r"|\b(available|free)\s+(time|hours?|today|from)\b"
    r"|\bfrom\s+\d{1,2}\s*(am|pm)\s+to\s+\d{1,2}\s*(am|pm)\b"
    r"|\b\d+\s+hours?\s+(available|free|today)\b",
    re.IGNORECASE,
)

# Imperative / meta-instruction verbs — user directions, not tasks
INSTRUCTION_PATTERN = re.compile(
    r"^\s*(please\s+)?"
    r"(prioritize|schedule|explain|tell me|show me|list|rank|sort|organize|"
    r"help me|create|generate|make|give me|provide|suggest|recommend|"
    r"plan|outline|summarize|analyse|analyze|identify|find|pick|choose|"
    r"remind|notify)\b",
    re.IGNORECASE,
)

# Questions — "How should I schedule?", "What about my tasks?"
QUESTION_PATTERN = re.compile(r"^\s*(how|what|when|where|which|why|who|can|could|should)\b", re.IGNORECASE)

# Fragment patterns that are never standalone tasks
INSTRUCTION_FRAGMENT_PATTERN = re.compile(
    r"^\s*(which tasks? (you |i )?(postpone|schedule|skip|defer|delay|"
    r"complete|finish|prioritize|rank)|"
    r"(based on|according to)\s+(urgency|importance|priority|deadline)|"
    r"(and\s+)?(why|how|when|what)|"
    r"within my (available )?time|"
    r"(urgency\s+and\s+importance|importance\s+and\s+urgency)|"
    r"^importance$|^urgency$|^why$|^how$|^when$)\s*$",
    re.IGNORECASE,
)

# Continuation clause — merged into the previous task before list splitting
CONTINUATION_PATTERN = re.compile(
    r"^\s*(and\s+)?need\s+(\d+(?:\.\d+)?)\s*(hours?|hrs?|h|minutes?|mins?)\s+"
    r"(to\s+)?(prepare|study|work|practice|review|complete|finish|do|read)\b",
    re.IGNORECASE,
)

DURATION_PATTERN = re.compile(r"(\d+(?:\.\d+)?)\s*(hours?|hrs?|h)\b", re.IGNORECASE)
MINUTE_PATTERN   = re.compile(r"(\d+)\s*(minutes?|mins?)\b", re.IGNORECASE)

# Trailing deadline clause shared by a whole list ("... due Friday")
TRAILING_DEADLINE = re.compile(
    r"\s+((?:due|by|before|until|till)\s+(?:next\s+|this\s+)?"
    r"(?:monday|tuesday|wednesday|thursday|friday|saturday|sunday|tomorrow|today|"
    r"weekend|next week)(?:\s+(?:morning|evening|night))?)\s*[.?!]?\s*$",
    re.IGNORECASE,
)

# Sentence splitting (non-capturing groups only)
# The last two rules handle SPEECH TRANSCRIPTS (no punctuation) and
# embedded questions ("...leetcode how should I schedule").
SPLIT_PATTERN = re.compile(
    r"(?<=[.!?])\s+"
    r"|(?<=\.)\s+"
    r"|;\s*"
    r"|,\s+(?=i\s+(?:have|also|need|must)\b)"
    r"|,\s+(?=please\b)"
    r"|\.\s+(?=i\s+(?:have|also|need|must)\b)"
    r"|\.\s+(?=please\b)"
    r"|\s+(?=i\s+(?:have|also|need|must)\b)"
    r"|\s+(?=(?:how|what|when|where|which|why)\s+(?:should|can|do|would|will|to|about)\b)",
    re.IGNORECASE,
)

# Noun-type keywords used to split keyword runs ("python assignment test")
NOUN_KEYWORDS = {
    "assignment", "homework", "problem set", "lab report", "test", "exam",
    "quiz", "midterm", "final", "semester exam", "project", "presentation",
    "report", "thesis", "application", "internship", "scholarship",
    "interview", "meeting", "appointment", "bill", "payment", "rent",
    "groceries", "leetcode", "hackerrank", "codeforces", "essay",
}


# ── Helpers ───────────────────────────────────────────────────────────────────

def _extract_duration(text: str) -> Optional[float]:
    m = DURATION_PATTERN.search(text)
    if m:
        return float(m.group(1))
    m = MINUTE_PATTERN.search(text)
    if m:
        return round(int(m.group(1)) / 60, 2)
    return None


def _classify(text: str) -> Optional[dict]:
    lower = text.lower()
    best = None
    for task_type, info in TASK_PATTERNS.items():
        for kw in info["keywords"]:
            if re.search(r"\b" + re.escape(kw) + r"\b", lower):
                if best is None or info["weight"] > best["weight"]:
                    best = {"type": task_type, "weight": info["weight"], "matched": kw}
    return best


def _strip_openers(text: str) -> str:
    return re.sub(
        r"^(i\s+(also\s+)?(have|need\s+to|must|want\s+to)|also)\s+",
        "", text, flags=re.IGNORECASE,
    )


def _clean_title(text: str) -> str:
    text = text.strip().strip(".;,").strip()
    text = _strip_openers(text)
    # Remove trailing duration clauses from the title
    text = re.sub(
        r"\s+(that\s+will\s+take|which\s+will\s+take|which\s+takes?|taking|for)\s+"
        r"\d+(\.\d+)?\s*(hours?|hrs?|h|minutes?|mins?)\b.*$",
        "", text, flags=re.IGNORECASE,
    )
    text = re.sub(
        r"\s+i\s+have\s+\d+\s+hours?\s+(available|free|today).*$",
        "", text, flags=re.IGNORECASE,
    )
    text = text.strip().strip(".;,").strip()
    if text:
        text = text[0].upper() + text[1:]
    return text


def _strip_articles(text: str) -> str:
    return re.sub(r"^(a|an|the)\s+", "", text.strip(), flags=re.IGNORECASE)


def _find_noun_positions(words: list[str]) -> list[tuple[int, int]]:
    """
    Find non-overlapping noun-keyword spans in a word list.
    Returns [(start, end_exclusive), ...] sorted, longest-first per position.
    """
    lower = [w.lower() for w in words]
    spans = []
    n = len(lower)
    taken = [False] * n

    # Check 2-word keywords first (longer match wins)
    for i in range(n - 1):
        two = lower[i] + " " + lower[i + 1]
        if two in NOUN_KEYWORDS and not taken[i] and not taken[i + 1]:
            spans.append((i, i + 2))
            taken[i] = taken[i + 1] = True

    # Then 1-word keywords on untaken words
    for i, w in enumerate(lower):
        if w in NOUN_KEYWORDS and not taken[i]:
            spans.append((i, i + 1))
            taken[i] = True

    return sorted(spans)


def _short_enough_for_list(item: str) -> bool:
    """
    Return True if an item looks like a short task label (a list member),
    after stripping trailing duration and deadline clauses that inflate word count.
    """
    stripped = item
    # Remove trailing duration clause: "that will take 2 hours"
    stripped = re.sub(
        r"\s+(that\s+will\s+take|which\s+takes?|taking|for)\s+\d+(\.\d+)?\s*(hours?|hrs?|h|minutes?|mins?)\b.*$",
        "", stripped, flags=re.IGNORECASE,
    )
    # Remove trailing deadline clause: "due tomorrow", "due Friday", "by next Monday"
    stripped = re.sub(
        r"\s+(due|by|before|until)\s+\S+(\s+\S+)?\s*$", "", stripped, flags=re.IGNORECASE,
    )
    return len(stripped.split()) <= 8


def _split_noun_run(item: str) -> list[str]:
    """
    Split an item that contains a RUN of task nouns:
      "python assignment test" -> ["python assignment", "test"]
    Guards:
      - needs >= 2 non-overlapping noun keyword spans
      - first keyword not at word 0, second at index >= 2
        (so "internship application" or "lab report" stay together)
    """
    words = _strip_articles(item).split()
    if len(words) > 8:
        return [item]

    spans = _find_noun_positions(words)
    if len(spans) < 2:
        return [item]

    first_start = spans[0][0]
    second_start = spans[1][0]
    # The 2nd keyword must be a separate trailing noun, not a compound
    if first_start < 1 or second_start < 2:
        return [item]

    left = " ".join(words[:second_start]).strip()
    right = " ".join(words[second_start:]).strip()
    if left and right:
        return [left, right]
    return [item]


def _expand_title(item: str, match: Optional[dict]) -> str:
    """Turn short/bare items into meaningful titles without inventing details."""
    bare = _strip_articles(item.strip().strip(".;,").strip()).lower()
    if bare in TITLE_EXPANSIONS:
        return TITLE_EXPANSIONS[bare]
    if len(bare.split()) == 1 and match and match["matched"].lower() == bare:
        if bare in TITLE_EXPANSIONS:
            return TITLE_EXPANSIONS[bare]
    cleaned = _clean_title(item)
    # Strip leading article from final title, then re-capitalise
    cleaned = re.sub(r"^(A|An|The)\s+", "", cleaned).strip()
    if cleaned:
        cleaned = cleaned[0].upper() + cleaned[1:]
    return cleaned


def _is_junk_segment(seg: str) -> bool:
    s = seg.strip()
    if len(s) < 4:
        return True
    if AVAILABILITY_PATTERN.search(s):
        return True
    if QUESTION_PATTERN.match(s):
        return True
    if INSTRUCTION_PATTERN.match(s):
        return True
    if INSTRUCTION_FRAGMENT_PATTERN.match(s):
        return True
    words = s.split()
    if len(words) <= 2 and _classify(s) is None:
        return True
    return False


def _merge_continuations(segments: list[str]) -> list[str]:
    merged = []
    for seg in segments:
        if merged and CONTINUATION_PATTERN.match(seg):
            merged[-1] = merged[-1].rstrip(" ,") + " and " + seg.strip()
        else:
            merged.append(seg)
    return merged


def _split_task_list(segment: str) -> tuple[list[str], str]:
    """
    Split a segment like "I have Python assignment, test and LeetCode"
    into task items, keeping any trailing shared deadline clause.

    Returns (items, shared_deadline_text).
    A segment that is not a short-item list returns a single item.
    """
    body = _strip_openers(segment.strip().strip(".;,"))

    # Pull a trailing deadline clause that applies to the whole list
    shared_deadline = ""
    m = TRAILING_DEADLINE.search(body)
    if m:
        shared_deadline = m.group(1)
        body = body[:m.start()].rstrip(" ,")

    # Split on commas and coordinating "and"
    parts = re.split(r",\s+|\s+and\s+", body)
    parts = [p.strip().strip(".;,").strip() for p in parts if p.strip()]

    # Guard: keep only parts that look like task items
    items = []
    for p in parts:
        if not p:
            continue
        if NON_TASK_CLAUSE.match(p):
            # duration/continuation clause — belongs to the previous item
            if items:
                items[-1] = items[-1] + " and " + p
            continue
        items.append(p)

    # It's a list only if 2+ items all short enough (after stripping duration/deadline clauses)
    if len(items) >= 2 and all(_short_enough_for_list(i) for i in items):
        return items, shared_deadline

    # Not a list — one task, restore the deadline clause into the item
    single = body
    if shared_deadline:
        single = single + " " + shared_deadline
    return [single], ""


# ── Main entry point ─────────────────────────────────────────────────────────

def extract_tasks(user_input: str) -> list[dict]:
    """
    Returns a list of raw task dicts:
        {title, type, importance_weight, duration, duration_assumed, raw_segment}
    duration is None when the user didn't state one (duration_assumed later).
    """
    if not user_input or not user_input.strip():
        return []

    segments = [s.strip() for s in SPLIT_PATTERN.split(user_input) if s.strip()]
    segments = _merge_continuations(segments)
    segments = [s for s in segments if not _is_junk_segment(s)]

    tasks = []
    seen_titles = set()

    for seg in segments:
        items, shared_deadline = _split_task_list(seg)
        is_list = len(items) >= 2

        # Apply noun-run splitting, then flatten
        expanded_items = []
        for item in items:
            expanded_items.extend(_split_noun_run(item))
        items = expanded_items
        if len(items) >= 2:
            is_list = True

        for item in items:
            match = _classify(item)
            if match is None and not is_list:
                # Prose segment with no task keyword — skip
                continue
            if match is None:
                # Explicit list item without a known keyword — still a task
                match = {"type": "general", "weight": 0.5, "matched": None}

            title = _expand_title(item, match)
            if not title or len(title) < 3:
                continue

            norm = re.sub(r"\s+", " ", title.lower().strip())
            if norm in seen_titles:
                continue
            seen_titles.add(norm)

            explicit_duration = _extract_duration(item)
            raw = item + (" " + shared_deadline if shared_deadline else "")

            tasks.append({
                "title": title,
                "type": match["type"],
                "importance_weight": match["weight"],
                "duration": explicit_duration,          # None when unstated
                "duration_assumed": explicit_duration is None,
                "raw_segment": raw,
            })

    return tasks
