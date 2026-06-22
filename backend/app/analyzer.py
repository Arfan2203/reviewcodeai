from __future__ import annotations

import ast
import json
import re
from pathlib import Path
from typing import Any

LANG_BY_EXT = {
    ".py": "python",
    ".js": "javascript",
    ".jsx": "react",
    ".ts": "typescript",
    ".tsx": "react-typescript",
    ".java": "java",
    ".html": "html",
    ".htm": "html",
    ".css": "css",
    ".json": "json",
    ".txt": "text",
}

EXT_BY_LANG = {
    "python": ".py",
    "javascript": ".js",
    "react": ".jsx",
    "typescript": ".ts",
    "react-typescript": ".tsx",
    "java": ".java",
    "html": ".html",
    "css": ".css",
    "json": ".json",
    "text": ".txt",
    "unknown": ".txt",
}

LANG_OPTIONS = set(EXT_BY_LANG.keys()) | {"auto"}
SEVERITY_POINTS = {"High": 24, "Medium": 12, "Low": 5}


def strip_markdown_fences(code: str) -> str:
    """Users often paste code from ChatGPT with ``` fences. Remove only fence lines."""
    if not code:
        return ""
    text = code.replace("\r\n", "\n").replace("\r", "\n")
    cleaned: list[str] = []
    for line in text.split("\n"):
        if line.strip().startswith("```"):
            continue
        cleaned.append(line.rstrip())
    return "\n".join(cleaned).strip("\n")




def normalize_python_paste(code: str) -> str:
    """Clean tiny paste artifacts that make otherwise valid Python fail review.

    Example: users sometimes paste code with two spaces before the first top-level
    import line. Python treats that as an unexpected indent even though the code is
    logically clean. This removes only that accidental first-line indent when the
    corrected version parses successfully.
    """
    if not code.strip():
        return code
    try:
        ast.parse(code)
        return code
    except IndentationError as exc:
        lines = code.splitlines()
        idx = (exc.lineno or 1) - 1
        if 0 <= idx < len(lines):
            stripped = lines[idx].lstrip()
            top_level_pattern = r"^(import\s+|from\s+|def\s+|class\s+|[A-Za-z_][A-Za-z0-9_]*\s*=)"
            if lines[idx] != stripped and re.match(top_level_pattern, stripped):
                candidate_lines = lines[:]
                candidate_lines[idx] = stripped
                candidate = "\n".join(candidate_lines)
                try:
                    ast.parse(candidate)
                    return candidate
                except SyntaxError:
                    return code
    except SyntaxError:
        return code
    return code


def normalize_choice(value: str | None) -> str:
    v = (value or "auto").strip().lower()
    return v if v in LANG_OPTIONS else "auto"


def issue(severity: str, category: str, title: str, line: int, evidence: str, suggestion: str, example: str) -> dict[str, Any]:
    return {
        "severity": severity,
        "category": category,
        "title": title,
        "line": max(1, int(line or 1)),
        "evidence": (evidence or "").strip()[:320],
        "suggestion": suggestion,
        "example": example,
    }


def add_issue(issues: list[dict[str, Any]], item: dict[str, Any]) -> None:
    key = (item["title"], item["line"], item["severity"])
    if not any((x["title"], x["line"], x["severity"]) == key for x in issues):
        issues.append(item)


def line_no(code: str, needle: str | re.Match[str] | None) -> int:
    if not needle:
        return 1
    if hasattr(needle, "start"):
        return code[: needle.start()].count("\n") + 1  # type: ignore[attr-defined]
    value = str(needle)
    for idx, line in enumerate(code.splitlines(), 1):
        if value in line:
            return idx
    return 1


def line_text(code: str, line: int) -> str:
    lines = code.splitlines()
    return lines[line - 1].strip() if 1 <= line <= len(lines) else ""


def detect_content_language(code: str) -> tuple[str, int, dict[str, int]]:
    clean = strip_markdown_fences(code)
    scores = {"python": 0, "javascript": 0, "java": 0, "html": 0, "css": 0, "json": 0, "text": 0}
    stripped = clean.strip()
    lower = stripped.lower()

    # JSON first, because JSON also has braces/colons.
    try:
        parsed = json.loads(stripped)
        if isinstance(parsed, (dict, list)):
            scores["json"] += 12
    except Exception:
        pass

    html_patterns = [r"<!doctype\s+html", r"<html\b", r"<body\b", r"<div\b", r"<script\b", r"</[a-z]+>"]
    for pattern in html_patterns:
        if re.search(pattern, lower, re.I):
            scores["html"] += 3

    py_patterns = [
        r"^\s*def\s+\w+\s*\(", r"^\s*class\s+\w+\s*[:(]", r"^\s*import\s+[\w.]", r"^\s*from\s+[\w.]+\s+import",
        r"sqlite3\.connect", r"cursor\.execute\s*\(", r"print\s*\(", r"input\s*\(", r"Path\(", r"os\.getenv",
        r"if\s+[^\n]+:\s*$", r"with\s+.+:\s*$",
    ]
    for pattern in py_patterns:
        if re.search(pattern, clean, re.M):
            scores["python"] += 2

    js_patterns = [
        r"\bfunction\s+\w+\s*\(", r"\b(?:const|let|var)\s+\w+\s*=", r"=>", r"fetch\s*\(", r"document\.getElementById",
        r"console\.(log|debug|error)", r"localStorage\.", r"export\s+(async\s+)?function", r"\.then\s*\(",
        r"Number\.isFinite", r"\?\.",
    ]
    for pattern in js_patterns:
        if re.search(pattern, clean, re.M):
            scores["javascript"] += 2

    java_patterns = [
        r"public\s+class\s+\w+", r"private\s+\w+\s+\w+", r"public\s+static\s+void\s+main", r"System\.out\.println",
        r"PreparedStatement", r"SQLException", r"Connection\s+\w+", r"import\s+java\.", r"new\s+Scanner\(",
    ]
    for pattern in java_patterns:
        if re.search(pattern, clean, re.M):
            scores["java"] += 3

    # CSS: look for selector blocks with property declarations. Avoid JSON/Python dict false positives.
    css_blocks = re.findall(r"([^{}\n]+)\{([^{}]+:[^{};]+;?[^{}]*)\}", clean, re.S)
    for selector, body in css_blocks:
        if re.search(r"[.#]?[A-Za-z0-9_\-:\s,>]+$", selector.strip()) and re.search(r"[a-z-]+\s*:\s*[^;]+;", body, re.I):
            scores["css"] += 4
    if re.search(r"@media\s*[^{}]+\{", clean, re.I):
        scores["css"] += 4

    if "usestate" in lower or "useeffect" in lower or re.search(r"return\s*\(\s*<", clean):
        scores["javascript"] += 4
        return "react", scores["javascript"], scores

    language = max(scores, key=scores.get)
    confidence = scores[language]
    return language if confidence > 0 else "text", confidence, scores


def suggest_file_name(stem_source: str, language: str) -> str:
    stem = Path(stem_source or "reviewed-code").stem
    stem = re.sub(r"[^A-Za-z0-9_-]+", "-", stem).strip("-").lower() or "reviewed-code"
    ext = EXT_BY_LANG.get(language, ".txt")
    return f"{stem}{ext}"


def detect_language(file_name: str | None, code: str, selected: str = "auto") -> dict[str, Any]:
    clean_code = strip_markdown_fences(code)
    selected = normalize_choice(selected)
    original = Path(file_name or "reviewed-code").name or "reviewed-code"
    suffix = Path(original).suffix.lower()
    file_language = LANG_BY_EXT.get(suffix, "unknown")
    content_language, confidence, scores = detect_content_language(clean_code)

    notes: list[str] = []
    source = "auto detect"

    if selected != "auto":
        # A professional tool should not review obvious JS as Python just because the dropdown was wrong.
        if content_language not in {"text", selected} and confidence >= 6:
            language = content_language
            source = "code content override"
            notes.append(f"Manual choice was {selected}, but the pasted code looks like {content_language}. Reviewed as {content_language} to avoid a wrong result.")
        else:
            language = selected
            source = "manual selection"
    elif content_language != "text" and confidence >= 3:
        language = content_language
        source = "code content"
    elif file_language != "unknown":
        language = file_language
        source = "file extension"
    else:
        language = "text"
        source = "fallback"

    if file_language != "unknown" and file_language != "text" and language != file_language:
        notes.append(f"File name suggests {file_language}, but the code was reviewed as {language}.")
    elif file_language == "text" and language != "text":
        notes.append(f"The file name ends with .txt, but the code looks like {language}. Download will use the {EXT_BY_LANG.get(language, '.txt')} extension.")

    # For pasted code, never force the user to rename input. Downloads use this name automatically.
    if language == "python":
        normalized = normalize_python_paste(clean_code)
        if normalized != clean_code:
            clean_code = normalized
            notes.append("Removed accidental leading indentation from pasted Python code before review.")

    stem_source = original if suffix else "reviewed-code"
    recommended = suggest_file_name(stem_source, language)

    return {
        "language": language,
        "extension": EXT_BY_LANG.get(language, ".txt"),
        "selected_language": selected,
        "file_language": file_language,
        "content_language": content_language,
        "content_confidence": confidence,
        "language_scores": scores,
        "language_source": source,
        "language_mismatch": bool(notes),
        "language_note": " ".join(notes),
        "recommended_file_name": recommended,
        "clean_code": clean_code,
    }


def count(issues: list[dict[str, Any]], severity: str) -> int:
    return sum(1 for item in issues if item["severity"] == severity)


def calculate_score(issues: list[dict[str, Any]], code: str) -> int:
    if not code.strip():
        return 0
    if not issues:
        return 100
    penalty = sum(SEVERITY_POINTS.get(item["severity"], 6) for item in issues)
    high = count(issues, "High")
    medium = count(issues, "Medium")
    if high >= 2:
        penalty += 14
    if high >= 4:
        penalty += 16
    if medium >= 5:
        penalty += 10
    if len(issues) >= 10:
        penalty += 12
    return max(5, min(99, 100 - penalty))


def js_functions(code: str) -> list[str]:
    names = re.findall(r"(?:export\s+)?(?:async\s+)?function\s+(\w+)\s*\(", code)
    names += re.findall(r"(?:export\s+)?const\s+(\w+)\s*=\s*(?:async\s*)?\([^)]*\)\s*=>", code)
    return list(dict.fromkeys(names))


def py_functions(code: str) -> list[str]:
    return list(dict.fromkeys(re.findall(r"^\s*def\s+(\w+)\s*\(", code, re.M)))


def analyze_javascript(code: str, issues: list[dict[str, Any]], strengths: list[str]) -> None:
    fns = js_functions(code)
    if fns:
        strengths.append("Detected callable JavaScript function(s): " + ", ".join(fns[:6]) + ".")

    for pattern, title in [
        (r"(?i)\b(secretKey|apiKey|api_key|token|accessToken|clientSecret)\w*\s*=\s*[\"'][^\"']{4,}[\"']", "Hardcoded secret or credential"),
        (r"sk_(?:live|test)_[A-Za-z0-9_\-]{6,}", "Possible exposed API key"),
        (r"(?i)\bpassword\w*\s*=\s*[\"'][^\"']{3,}[\"']", "Hardcoded password"),
        (r"(?i)password\s*==?=?\s*[\"'][^\"']{3,}[\"']", "Password is compared against a hardcoded value"),
    ]:
        for m in re.finditer(pattern, code):
            ln = line_no(code, m)
            add_issue(issues, issue("High", "Security", title, ln, line_text(code, ln), "Move secrets and password checks to a backend/auth provider. Rotate exposed keys.", "const apiKey = process.env.API_KEY;"))

    for m in re.finditer(r"console\.(log|debug)\s*\([^\n]*\)", code):
        ln = line_no(code, m)
        sensitive = bool(re.search(r"password|token|secret|user|login", m.group(0), re.I))
        add_issue(issues, issue("Medium" if sensitive else "Low", "Security" if sensitive else "Maintainability", "Sensitive/debug data is logged" if sensitive else "Debug logging left in code", ln, line_text(code, ln), "Remove debug logs or use structured logging without sensitive values.", "logger.info('operation completed', { requestId });"))

    for m in re.finditer(r"\.innerHTML\s*=", code):
        ln = line_no(code, m)
        add_issue(issues, issue("High", "Security", "Unsafe HTML injection through innerHTML", ln, line_text(code, ln), "Use textContent for text or sanitize trusted HTML before rendering.", "element.textContent = String(value ?? '');"))

    for m in re.finditer(r"if\s*\([^)]*\b\w+(?:\.\w+)?\s*=\s*(?:true|false|[\"'][^\"']+[\"']|\d+)\s*\)", code):
        ln = line_no(code, m)
        add_issue(issues, issue("High", "Correctness", "Assignment used inside if condition", ln, line_text(code, ln), "Use strict comparison instead of assignment inside conditions.", "if (user.isAdmin === true) { ... }"))

    loose = re.search(r"(?<![=!])==(?!=)", code)
    if loose:
        ln = line_no(code, loose)
        add_issue(issues, issue("Low", "Correctness", "Loose equality can cause type coercion bugs", ln, line_text(code, ln), "Use === or !== for predictable comparisons.", "if (role === 'admin') { ... }"))

    if "fetch(" in code:
        if not re.search(r"\.catch\s*\(|try\s*\{", code, re.S):
            ln = line_no(code, "fetch(")
            add_issue(issues, issue("Medium", "Reliability", "Network request has no error handling", ln, line_text(code, ln), "Wrap fetch in try/catch or add .catch to handle failed requests.", "try { const res = await fetch(url); } catch (error) { ... }"))
        if not re.search(r"\.ok\b|status\s*[!<>=]", code):
            ln = line_no(code, "fetch(")
            add_issue(issues, issue("Medium", "Reliability", "Fetch response status is not checked", ln, line_text(code, ln), "Check response.ok before parsing JSON.", "if (!response.ok) throw new Error(`Request failed: ${response.status}`);"))

    implicit_loop = re.search(r"for\s*\(\s*i\s*=", code)
    if implicit_loop:
        ln = line_no(code, implicit_loop)
        add_issue(issues, issue("Medium", "Correctness", "Loop counter is an implicit global", ln, line_text(code, ln), "Declare loop variables with let or const.", "for (let i = 0; i < items.length; i++) { ... }"))

    if re.search(r"\buser\.role\b", code) and not re.search(r"user\s*=\s*\{\s*\}|user\?\.|typeof\s+user\.role|\(user\s*\|\|\s*\{\s*\}\)", code):
        ln = line_no(code, "user.role")
        add_issue(issues, issue("Medium", "Reliability", "User object is used without a null guard", ln, line_text(code, ln), "Default user to {} or use optional chaining before reading user.role.", "function calculateDiscount(price, user = {}) { ... }"))

    if re.search(r"price\s*[*/+\-]", code) and not re.search(r"Number\.isFinite\s*\(\s*price|typeof\s+price", code):
        ln = line_no(code, "price")
        add_issue(issues, issue("Medium", "Correctness", "Money calculation has no price validation", ln, line_text(code, ln), "Validate price is finite and non-negative before calculations.", "if (!Number.isFinite(price) || price < 0) throw new Error('Invalid price');"))

    if re.search(r"localStorage\.setItem\s*\(\s*[\"']role[\"']", code):
        ln = line_no(code, "localStorage.setItem")
        add_issue(issues, issue("Medium", "Security", "Authorization role stored on the client", ln, line_text(code, ln), "Do not trust localStorage for authorization. Validate roles on the server.", "Server checks session role before returning admin data."))


def analyze_python(code: str, issues: list[dict[str, Any]], strengths: list[str]) -> None:
    fns = py_functions(code)
    if fns:
        strengths.append("Detected Python function(s): " + ", ".join(fns[:6]) + ".")

    try:
        ast.parse(code)
    except SyntaxError as exc:
        add_issue(issues, issue("High", "Syntax", "Python syntax or indentation error", exc.lineno or 1, line_text(code, exc.lineno or 1), "Fix indentation and remove copied markdown before running this Python file.", "Use consistent 4-space indentation under every def/if/with block."))

    for pattern, title in [
        (r"(?i)\b(API_KEY|SECRET_KEY|TOKEN|PASSWORD|ADMIN_PASSWORD)\s*=\s*[\"'][^\"']{3,}[\"']", "Hardcoded secret or password"),
        (r"sk_(?:live|test)_[A-Za-z0-9_\-]{6,}", "Possible exposed API key"),
    ]:
        for m in re.finditer(pattern, code):
            ln = line_no(code, m)
            add_issue(issues, issue("High", "Security", title, ln, line_text(code, ln), "Use environment variables or a secret manager. Rotate any key that was committed.", "API_KEY = os.getenv('API_KEY')"))

    for m in re.finditer(r"print\s*\([^\n]*\)", code):
        ln = line_no(code, m)
        sensitive = bool(re.search(r"password|token|secret|username|user|login", m.group(0), re.I))
        add_issue(issues, issue("Medium" if sensitive else "Low", "Security" if sensitive else "Maintainability", "Sensitive/debug data is printed" if sensitive else "Debug print left in code", ln, line_text(code, ln), "Use logging and avoid printing sensitive values.", "logger.info('login attempt received')"))

    if re.search(r"SELECT\s+.*[\"']\s*\+\s*\w+", code, re.I) or re.search(r"query\s*=\s*[\"']SELECT[\s\S]{0,160}\+\s*\w+", code, re.I):
        ln = line_no(code, re.search(r"query\s*=|SELECT", code, re.I))
        add_issue(issues, issue("High", "Security", "SQL query is built with string concatenation", ln, line_text(code, ln), "Use parameterized queries instead of concatenating user input.", "cursor.execute('SELECT * FROM users WHERE id = ?', (user_id,))"))

    if re.search(r"cursor\.execute\s*\(\s*query\s*\)", code):
        ln = line_no(code, "cursor.execute")
        add_issue(issues, issue("High", "Security", "SQL execution uses an unsafe query variable", ln, line_text(code, ln), "Pass query parameters separately to cursor.execute.", "cursor.execute('SELECT * FROM users WHERE id = ?', (user_id,))"))

    # Built-in open() without with. Safe Path.open() with context manager must not be flagged.
    for m in re.finditer(r"(?<!\.)\bopen\s*\(", code):
        before = code[max(0, m.start() - 40):m.start()]
        if not re.search(r"with\s+$", before):
            ln = line_no(code, m)
            add_issue(issues, issue("Medium", "Reliability", "File opened without context manager", ln, line_text(code, ln), "Use a with block so files close even when errors happen.", "with open(path, 'w', encoding='utf-8') as file:"))

    if re.search(r"[\"']uploads/[\"']\s*\+\s*filename", code) or re.search(r"path\s*=\s*[\"'][^\"']+[\"']\s*\+\s*filename", code):
        ln = line_no(code, "filename")
        add_issue(issues, issue("Medium", "Security", "Uploaded file name is not sanitized", ln, line_text(code, ln), "Use Path(filename).name to prevent path traversal.", "safe_name = Path(filename).name"))

    if re.search(r"user\s*\[\s*[\"']role[\"']\s*\]", code):
        ln = line_no(code, re.search(r"user\s*\[\s*[\"']role", code))
        add_issue(issues, issue("Medium", "Reliability", "Dictionary role access can crash", ln, line_text(code, ln), "Handle missing user and missing role with .get().", "role = (user or {}).get('role', 'customer')"))

    if re.search(r"price\s*[*/+\-]", code) and not re.search(r"isinstance\s*\(\s*price", code):
        ln = line_no(code, "price")
        add_issue(issues, issue("Medium", "Correctness", "Price calculation has no validation", ln, line_text(code, ln), "Validate price is numeric and non-negative.", "if not isinstance(price, (int, float)) or price < 0: raise ValueError('Invalid price')"))

    if re.search(r"\binput\s*\(", code):
        ln = line_no(code, re.search(r"\binput\s*\(", code))
        add_issue(issues, issue("Low", "Input validation", "Raw input is used without validation", ln, line_text(code, ln), "Validate and convert input before using it in database or business logic.", "user_id = int(user_id)"))

    if re.search(r"except\s*:\s*$", code, re.M):
        ln = line_no(code, re.search(r"except\s*:", code))
        add_issue(issues, issue("Low", "Reliability", "Bare except hides real errors", ln, line_text(code, ln), "Catch specific exceptions and log useful context.", "except ValueError as exc:"))

    if re.search(r"\b(eval|exec)\s*\(", code):
        ln = line_no(code, re.search(r"\b(eval|exec)\s*\(", code))
        add_issue(issues, issue("High", "Security", "Dynamic code execution detected", ln, line_text(code, ln), "Avoid eval/exec with user-controlled input.", "Use explicit parsing or a safe allowlist."))


def analyze_java(code: str, issues: list[dict[str, Any]], strengths: list[str]) -> None:
    classes = re.findall(r"class\s+(\w+)", code)
    if classes:
        strengths.append("Detected Java class(es): " + ", ".join(classes[:4]) + ".")

    for m in re.finditer(r"(?i)(password|secret|token|apiKey)\w*\s*=\s*\"[^\"]{3,}\"", code):
        ln = line_no(code, m)
        add_issue(issues, issue("High", "Security", "Hardcoded credential in Java code", ln, line_text(code, ln), "Move secrets to environment variables or a vault.", "String password = System.getenv(\"DB_PASSWORD\");"))

    if re.search(r"createStatement\s*\(", code) and re.search(r"SELECT[\s\S]{0,120}\+", code, re.I):
        ln = line_no(code, "createStatement")
        add_issue(issues, issue("High", "Security", "SQL query uses Statement with string concatenation", ln, line_text(code, ln), "Use PreparedStatement with bind parameters.", "PreparedStatement ps = conn.prepareStatement(\"SELECT name FROM users WHERE id = ?\");"))

    if re.search(r"System\.out\.println", code):
        ln = line_no(code, "System.out.println")
        add_issue(issues, issue("Low", "Maintainability", "Console printing left in Java service", ln, line_text(code, ln), "Use a logger and avoid printing sensitive SQL or user data.", "LOGGER.info(\"User lookup completed\");"))

    if re.search(r"throws\s+Exception", code):
        ln = line_no(code, "throws Exception")
        add_issue(issues, issue("Low", "Reliability", "Method throws generic Exception", ln, line_text(code, ln), "Throw or catch specific exceptions for clearer error handling.", "throws SQLException"))

    if "ResultSet" in code and not re.search(r"try\s*\([^)]*(ResultSet|PreparedStatement)", code, re.S):
        ln = line_no(code, "ResultSet")
        add_issue(issues, issue("Medium", "Reliability", "Database resources are not managed with try-with-resources", ln, line_text(code, ln), "Use try-with-resources for Statement and ResultSet.", "try (PreparedStatement ps = conn.prepareStatement(sql)) { ... }"))


def css_rules(code: str) -> list[tuple[str, str, int]]:
    rules: list[tuple[str, str, int]] = []
    for m in re.finditer(r"([^{}]+)\{([^{}]*)\}", code, re.S):
        selector = m.group(1).strip()
        body = m.group(2).strip()
        if not selector or not body or "@media" in selector:
            continue
        line = line_no(code, m)
        rules.append((selector, body, line))
    return rules


def analyze_css(code: str, issues: list[dict[str, Any]], strengths: list[str]) -> None:
    rules = css_rules(code)
    if rules:
        strengths.append(f"Detected {len(rules)} CSS rule block(s).")
    selector_lines: dict[str, list[int]] = {}
    media_match = re.search(r"@media", code, re.I)
    first_media_line = line_no(code, media_match) if media_match else 10**9

    for selector, body, line in rules:
        # Duplicating a selector inside a media query is normal. Only flag duplicates in the same base stylesheet area.
        if line < first_media_line:
            selector_lines.setdefault(selector, []).append(line)

        for m in re.finditer(r"font-size\s*:\s*(\d+)px", body, re.I):
            size = int(m.group(1))
            if size < 14:
                add_issue(issues, issue("Medium", "Accessibility", "Text size is too small", line, f"{selector} uses font-size: {size}px", "Use at least 14-16px for normal text.", "font-size: 1rem;"))

        for m in re.finditer(r"width\s*:\s*(\d+)px", body, re.I):
            width = int(m.group(1))
            if width >= 700:
                add_issue(issues, issue("Medium", "Responsive design", "Fixed pixel width can break responsive layout", line, f"{selector} uses width: {width}px", "Use max-width, percentages, clamp(), or grid/flex layouts.", "width: min(100%, 72rem);"))

        if re.search(r"height\s*:\s*\d+px", body, re.I) and re.search(r"overflow\s*:\s*hidden", body, re.I):
            add_issue(issues, issue("Medium", "Responsive design", "Fixed height with overflow hidden can clip content", line, line_text(code, line), "Avoid hiding overflowing content in fixed-height containers.", "min-height: 100vh; overflow: auto;"))

        if re.search(r"position\s*:\s*absolute", body, re.I):
            add_issue(issues, issue("Medium", "Responsive design", "Absolute positioning can break layout", line, line_text(code, line), "Use flexbox/grid for main layout when possible.", "display: grid; gap: 1rem;"))

        if re.search(r"left\s*:\s*(?:[5-9]\d\d|\d{4,})px", body, re.I):
            add_issue(issues, issue("Medium", "Responsive design", "Large fixed left offset can push content off-screen", line, line_text(code, line), "Use responsive alignment instead of fixed offsets.", "margin-inline: auto;"))

        z = re.search(r"z-index\s*:\s*(\d+)", body, re.I)
        if z and int(z.group(1)) > 1000:
            add_issue(issues, issue("Low", "Maintainability", "Extremely high z-index makes layering hard to manage", line, f"{selector} uses z-index: {z.group(1)}", "Use a small z-index scale for modals and overlays.", "z-index: 40;"))

        if re.search(r"outline\s*:\s*(none|0)\b", body, re.I) and re.search(r"input|button|select|textarea|a", selector, re.I):
            add_issue(issues, issue("High", "Accessibility", "Interactive element removes visible focus style", line, line_text(code, line), "Keep a visible :focus-visible style for keyboard users.", "input:focus-visible { outline: 2px solid #2563eb; }"))

        if re.search(r"color\s*:\s*(#f5f5f5|#eeeeee|white|#fff|green)\b", body, re.I) and re.search(r"background(?:-color)?\s*:\s*(white|#fff|#ffffff|red)\b", body, re.I):
            add_issue(issues, issue("High", "Accessibility", "Low contrast color combination", line, line_text(code, line), "Use colors with WCAG-friendly contrast.", "background: #ffffff; color: #111827;"))

    for selector, lines in selector_lines.items():
        if len(lines) > 1:
            add_issue(issues, issue("Low", "Maintainability", "Duplicate selector is declared multiple times", lines[1], selector, "Merge repeated selectors to avoid cascade surprises.", f"{selector} {{ /* combined styles */ }}"))

    for m in re.finditer(r"!important", code, re.I):
        ln = line_no(code, m)
        add_issue(issues, issue("Low", "Maintainability", "!important used to force styling", ln, line_text(code, ln), "Refactor selector specificity instead of forcing priority.", ".button.primary { ... }"))

    for m in re.finditer(r"@media[^{]+\{([\s\S]+?)\}\s*\}", code, re.I):
        body = m.group(1)
        if re.search(r"width\s*:\s*(?:[7-9]\d\d|\d{4,})px", body, re.I) or re.search(r"left\s*:\s*(?:[5-9]\d\d|\d{4,})px", body, re.I):
            ln = line_no(code, m)
            add_issue(issues, issue("Medium", "Responsive design", "Mobile media query still uses desktop-sized values", ln, line_text(code, ln), "Use fluid widths and reset large offsets on small screens.", "@media (max-width: 600px) { .container { width: 100%; } }"))


def analyze_html(code: str, issues: list[dict[str, Any]], strengths: list[str]) -> None:
    if re.search(r"<html", code, re.I):
        strengths.append("Detected HTML document structure.")
    if re.search(r"<html(?![^>]*\blang=)", code, re.I):
        ln = line_no(code, re.search(r"<html", code, re.I))
        add_issue(issues, issue("Medium", "Accessibility", "HTML element is missing lang attribute", ln, line_text(code, ln), "Set the page language for screen readers and search engines.", "<html lang=\"en\">"))
    for m in re.finditer(r"<img\b(?![^>]*\balt=)", code, re.I):
        ln = line_no(code, m)
        add_issue(issues, issue("Medium", "Accessibility", "Image is missing alt text", ln, line_text(code, ln), "Add meaningful alt text or alt=\"\" for decorative images.", "<img src=\"avatar.png\" alt=\"User avatar\">"))
    for m in re.finditer(r"\son\w+\s*=", code, re.I):
        ln = line_no(code, m)
        add_issue(issues, issue("Medium", "Maintainability", "Inline event handler found", ln, line_text(code, ln), "Attach events in JavaScript instead of inline HTML.", "button.addEventListener('click', handleClick);"))
    if re.search(r"innerHTML", code, re.I):
        ln = line_no(code, "innerHTML")
        add_issue(issues, issue("High", "Security", "innerHTML usage can cause XSS", ln, line_text(code, ln), "Use textContent or sanitize HTML before insertion.", "element.textContent = value;"))


def analyze_json(code: str, issues: list[dict[str, Any]], strengths: list[str]) -> None:
    try:
        json.loads(code)
        strengths.append("JSON parses successfully.")
    except json.JSONDecodeError as exc:
        add_issue(issues, issue("High", "Syntax", "Invalid JSON syntax", exc.lineno, line_text(code, exc.lineno), "Fix JSON syntax: quote keys/strings, remove trailing commas, and close brackets.", "{\"name\": \"ReviewCodeAI\"}"))


def analyze_text(code: str, issues: list[dict[str, Any]], strengths: list[str]) -> None:
    if not code.strip():
        add_issue(issues, issue("High", "Input", "No code was provided", 1, "", "Paste or upload source code before reviewing.", "function example() { return true; }"))
    else:
        strengths.append("Text content was received, but no specific programming language was detected.")


def analyze_code(language: str, code: str, meta: dict[str, Any]) -> dict[str, Any]:
    issues: list[dict[str, Any]] = []
    strengths: list[str] = []
    lang = language.lower()

    if lang in {"javascript", "typescript", "react", "react-typescript"}:
        analyze_javascript(code, issues, strengths)
    elif lang == "python":
        analyze_python(code, issues, strengths)
    elif lang == "java":
        analyze_java(code, issues, strengths)
    elif lang == "css":
        analyze_css(code, issues, strengths)
    elif lang == "html":
        analyze_html(code, issues, strengths)
    elif lang == "json":
        analyze_json(code, issues, strengths)
    else:
        analyze_text(code, issues, strengths)

    score = calculate_score(issues, code)
    high = count(issues, "High")
    medium = count(issues, "Medium")
    low = count(issues, "Low")
    if score == 100:
        status = "Clean"
    elif score >= 85:
        status = "Strong"
    elif score >= 70:
        status = "Needs review"
    elif score >= 45:
        status = "Risky"
    else:
        status = "High risk"

    if issues:
        priority = []
        if high:
            priority.append(f"{high} high")
        if medium:
            priority.append(f"{medium} medium")
        if low:
            priority.append(f"{low} low")
        summary = f"Reviewed as {lang}. Found {len(issues)} specific issue(s): {', '.join(priority)}. The findings are based on patterns found in the submitted code."
    else:
        summary = f"Reviewed as {lang}. No blocking issue was found by the deterministic analyzer for this exact code."

    if meta.get("language_mismatch"):
        summary += " " + meta.get("language_note", "")

    if not strengths:
        strengths = [f"Detected {lang} code and produced a language-specific review."]

    next_steps: list[str]
    if issues:
        next_steps = [
            "Fix high-severity items first, then medium reliability/correctness items.",
            f"Download the fixed draft as {meta.get('recommended_file_name')} and run it with your own project tests.",
            "Re-review the fixed file and verify the score improves based on the same language.",
        ]
    else:
        next_steps = [
            "Add unit tests for the main success and failure paths.",
            "Run the language-specific linter/test command before pushing.",
            "Keep the generated file extension aligned with the detected technology.",
        ]

    return {
        "language": lang,
        "extension": meta.get("extension", EXT_BY_LANG.get(lang, ".txt")),
        "language_source": meta.get("language_source"),
        "language_mismatch": meta.get("language_mismatch", False),
        "language_note": meta.get("language_note", ""),
        "recommended_file_name": meta.get("recommended_file_name"),
        "content_language": meta.get("content_language"),
        "file_language": meta.get("file_language"),
        "selected_language": meta.get("selected_language"),
        "summary": summary,
        "status": status,
        "score": score,
        "issues": sorted(issues, key=lambda x: {"High": 0, "Medium": 1, "Low": 2}.get(x["severity"], 3)),
        "strengths": strengths,
        "next_steps": next_steps,
        "metrics": {"issue_count": len(issues), "high": high, "medium": medium, "low": low, "lines": len(code.splitlines())},
    }
