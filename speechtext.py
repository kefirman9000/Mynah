"""Turn written text into words a voice can read naturally.

"$3.50" -> "three dollars and fifty cents", "e.g." -> "for example",
"10:30 pm" -> "ten thirty PM", "1990s" -> "nineteen nineties", emojis dropped.
No extra packages needed.
"""
import re

ONES = ["zero", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten",
        "eleven", "twelve", "thirteen", "fourteen", "fifteen", "sixteen", "seventeen", "eighteen", "nineteen"]
TENS = ["", "", "twenty", "thirty", "forty", "fifty", "sixty", "seventy", "eighty", "ninety"]
BIG = [(10**12, "trillion"), (10**9, "billion"), (10**6, "million"), (1000, "thousand")]
ORD = {"one": "first", "two": "second", "three": "third", "five": "fifth", "eight": "eighth",
       "nine": "ninth", "twelve": "twelfth"}


def words(n):
    n = int(n)
    if n < 0:
        return "minus " + words(-n)
    if n < 20:
        return ONES[n]
    if n < 100:
        return TENS[n // 10] + ("-" + ONES[n % 10] if n % 10 else "")
    if n < 1000:
        return ONES[n // 100] + " hundred" + (" " + words(n % 100) if n % 100 else "")
    for size, name in BIG:
        if n >= size:
            return words(n // size) + " " + name + (" " + words(n % size) if n % size else "")
    return str(n)


def ordinal(n):
    w = words(n)
    head, _, last = w.rpartition(" ")
    pre, dash, tail = last.rpartition("-")
    if tail in ORD:
        tail = ORD[tail]
    elif tail.endswith("y"):
        tail = tail[:-1] + "ieth"
    else:
        tail += "th"
    last = pre + dash + tail
    return (head + " " + last).strip()


def year(n):
    n = int(n)
    if 2000 <= n <= 2009:
        return words(n)
    hi, lo = divmod(n, 100)
    if lo == 0:
        return words(hi) + " hundred"
    return words(hi) + " " + ("oh-" + words(lo) if lo < 10 else words(lo))


def plural(w):
    if w.endswith("y"):
        return w[:-1] + "ies"
    return w + ("es" if w.endswith(("x", "s")) else "s")


def decimal(s):
    whole, _, frac = s.partition(".")
    out = words(int(whole or 0))
    if frac:
        out += " point " + " ".join(ONES[int(d)] for d in frac)
    return out


ABBR = [
    (r"\be\.g\.,?", "for example,"), (r"\bi\.e\.,?", "that is,"), (r"\betc\.", "and so on."),
    (r"\bvs\.?(?=\s)", "versus"), (r"\bapprox\.", "about"), (r"\bMr\.", "Mister"), (r"\bMrs\.", "Missus"),
    (r"\bMs\.", "Miz"), (r"\bDr\.", "Doctor"), (r"\bProf\.", "Professor"), (r"\bSt\.(?= [A-Z])", "Saint"),
    (r"\bJr\.", "Junior"), (r"\bSr\.", "Senior"), (r"\bNo\.(?= ?\d)", "number"), (r"\bmin\.", "minutes"),
    (r"\bsec\.", "seconds"), (r"\bhrs?\.", "hours"), (r"\bft\.", "feet"), (r"\bin\.(?= ?\d)", "inches"),
    (r"\bw/o\b", "without"), (r"\bw/(?=\s)", "with"), (r"\bU\.S\.A?\.?", "U S"), (r"\bU\.K\.", "U K"),
    (r"\ba\.m\.", "AM"), (r"\bp\.m\.", "PM"),
]
UNITS = {"km": "kilometer", "kg": "kilogram", "cm": "centimeter", "mm": "millimeter", "m": "meter",
         "g": "gram", "mb": "megabyte", "gb": "gigabyte", "tb": "terabyte", "kb": "kilobyte",
         "mph": "miles per hour", "kph": "kilometers per hour", "hz": "hertz", "ghz": "gigahertz",
         "mhz": "megahertz", "ms": "millisecond", "lb": "pound", "lbs": "pound", "oz": "ounce",
         "ml": "milliliter", "l": "liter", "fps": "frames per second", "px": "pixel", "k": "thousand"}
SYMBOLS = {"&": " and ", "+": " plus ", "=": " equals ", "@": " at ", "°F": " degrees Fahrenheit",
           "°C": " degrees Celsius", "°": " degrees", "→": ", then ", "->": ", then ", "←": " from ",
           "×": " times ", "÷": " divided by ", "≈": " about ", "~": " about ", "½": " and a half",
           "¼": " and a quarter", "¾": " and three quarters", "#": " number ", "/": " or "}
EMOJI_RE = re.compile("[\U0001F000-\U0001FAFF\U00002600-\U000027BF\U0001F1E6-\U0001F1FF‍️⭐⬆↔-⇿]")


def _money(m):
    sym, amt, scale = m.group(1), m.group(2).replace(",", ""), (m.group(3) or "").lower()
    unit = {"$": "dollar", "£": "pound", "€": "euro"}[sym]
    if scale:
        big = {"k": "thousand", "m": "million", "b": "billion", "bn": "billion", "million": "million",
               "billion": "billion", "thousand": "thousand", "trillion": "trillion"}[scale]
        return f"{decimal(amt)} {big} {plural(unit)}"
    whole, _, cents = amt.partition(".")
    w = int(whole or 0)
    out = f"{words(w)} {unit if w == 1 else plural(unit)}"
    if cents and int(cents[:2].ljust(2, "0")):
        c = int(cents[:2].ljust(2, "0"))
        sub = {"$": "cent", "£": "pence", "€": "cent"}[sym]
        sub = sub if sym == "£" else (sub if c == 1 else sub + "s")
        out = (out + " and " if w else "") + f"{words(c)} {sub}"
    return out


def _time(m):
    h, mi, ap = int(m.group(1)), int(m.group(2)), (m.group(3) or "").replace(".", "").upper()
    if mi == 0:
        t = words(h) + ("" if ap else " o'clock")
    elif mi < 10:
        t = f"{words(h)} oh-{words(mi)}"
    else:
        t = f"{words(h)} {words(mi)}"
    return t + (" " + ap if ap else "")


def _unit(m):
    num, u = m.group(1), m.group(2)
    name = UNITS[u.lower()]
    n = num.replace(",", "")
    spoken = decimal(n) if "." in n else words(int(n))
    if name == "thousand":
        return spoken + " thousand"
    return f"{spoken} {name if n in ('1', '1.0') else plural(name) if ' per ' not in name else name}"


def _number(m):
    s = m.group(0)
    n = s.replace(",", "")
    if "." in n:
        return decimal(n)
    if len(n) > 1 and n.startswith("0"):
        return " ".join(ONES[int(d)] for d in n)  # 007, zip codes
    v = int(n)
    if len(n) > 15:
        return " ".join(ONES[int(d)] for d in n)
    if "," not in s and 1100 <= v <= 2099 and len(n) == 4:
        return year(v)
    return words(v)


def prepare(text):
    """Written text -> text that reads aloud naturally. Keeps [sound tags] as they are."""
    t = str(text or "")
    t = EMOJI_RE.sub("", t)
    for pat, rep in ABBR:
        t = re.sub(pat, rep, t, flags=re.I if pat[2:4] in ("e\\", "i\\") else 0)
    t = re.sub(r"([$£€])\s?(\d[\d,]*(?:\.\d+)?)(?:\s?(k|m|bn|b|thousand|million|billion|trillion)\b)?", _money, t, flags=re.I)
    t = re.sub(r"(\d+(?:\.\d+)?)\s?%", lambda m: decimal(m.group(1)) + " percent", t)
    t = re.sub(r"\b(\d{1,2}):(\d{2})\s?([ap]\.?m\.?)?(?![\d:])", _time, t, flags=re.I)
    t = re.sub(r"\b(\d{1,2})\s?([ap])\.?m\.?\b", lambda m: words(int(m.group(1))) + " " + m.group(2).upper() + "M", t, flags=re.I)
    t = re.sub(r"\b(\d{1,2})(\d{2})s\b", lambda m: (year(int(m.group(1) + m.group(2)))[:-1] + "ies")
               if year(int(m.group(1) + m.group(2))).endswith("y") else plural(year(int(m.group(1) + m.group(2)))), t)
    t = re.sub(r"\b(\d+)(st|nd|rd|th)\b", lambda m: ordinal(m.group(1)), t, flags=re.I)
    t = re.sub(r"\b(\d+)/(\d+)\b(?!/)", lambda m: f"{words(m.group(1))} out of {words(m.group(2))}"
               if int(m.group(2)) > 4 else f"{words(m.group(1))} {['', '', 'half', 'third', 'quarter'][int(m.group(2))] if int(m.group(2)) <= 4 else ordinal(m.group(2))}{'s' if int(m.group(1)) > 1 and int(m.group(2)) > 2 else ''}", t)
    t = re.sub(r"(\d[\d,]*(?:\.\d+)?)\s?(" + "|".join(sorted(UNITS, key=len, reverse=True)) + r")\b", _unit, t, flags=re.I)
    t = re.sub(r"#\s?(?=\d)", "number ", t)
    t = re.sub(r"\b(\d+(?:\.\d+)?)x\b", lambda m: decimal(m.group(1)) + " times", t)
    t = re.sub(r"(?<=\d)\s?[-–]\s?(?=\d)", " to ", t)
    t = re.sub(r"\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?", _number, t)
    for k in sorted(SYMBOLS, key=len, reverse=True):
        if k == "/":
            t = re.sub(r"(?<=[A-Za-z])/(?=[A-Za-z])", " or ", t)
        elif k in ("+", "=", "~", "#"):
            t = re.sub(r"(?<=\s)" + re.escape(k) + r"(?=\s)|(?<=\w)" + re.escape(k) + r"(?=\w)", SYMBOLS[k], t)
        else:
            t = t.replace(k, SYMBOLS[k])
    t = re.sub(r"\s*[—–]\s*", ", ", t)          # dashes are pauses
    t = re.sub(r"\.{3,}", "…", t)
    t = re.sub(r"[*_`|<>{}\\^]", " ", t)
    t = re.sub(r"\s+([,.!?;:…])", r"\1", t)
    t = re.sub(r",\s*,", ",", t)
    return re.sub(r"[ \t]+", " ", t).strip()


if __name__ == "__main__":
    for s in ["It costs $3.50, about 25% less — e.g. 1,250 items in the 1990s.",
              "Meet Dr. Smith at 10:30 pm on the 21st, 2024.", "Lift 2.5kg 3-4 times. That's 1/2 or 3/4 😀!",
              "Version 3.12 is 2x faster → nice & quick. $5k or $2.3 million?", "Call 007 at 7am, 64GB RAM, 120 fps."]:
        print(prepare(s))
