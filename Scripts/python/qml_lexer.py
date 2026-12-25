"""Shared string/comment/template/regex-aware QML and JavaScript lexer."""
from collections import namedtuple
import re

REGEX_PRECEDERS = set("(,=:[!&|?{};+-*%<>~^")
REGEX_KEYWORDS = {"return", "typeof", "case", "else", "in", "of", "instanceof",
                  "void", "delete", "throw", "new", "do", "yield", "await"}
CONTROL_HEADERS = {"if", "while", "for", "with", "switch", "catch"}
IDENT_START = re.compile(r"[A-Za-z_$]")
IDENT = re.compile(r"[A-Za-z_$][A-Za-z0-9_$]*")
NUMBER = re.compile(r"[0-9][A-Za-z0-9_.]*|\.[0-9][A-Za-z0-9_]*")

# One import: kind is "module" (target is its URI) or "path" (target is the quoted
# text without its quotes). alias is None without "as".
Import = namedtuple("Import", "kind target alias")
NAME = r"(?:[^\W\d]|\$)[\w$]*"  # Letters of any script, as in QML.
IMPORT_DECLARATION = re.compile(
    rf"""(?:^|;)[^\S\n]*\.?import(?:
        \s+(?P<uri>{NAME}(?:\s*\.\s*{NAME})*)(?:\s+[0-9]+(?:\.[0-9]+)?)?
        |\s*(?P<path>"+)(?:\s+[0-9]+(?:\.[0-9]+)?)?
    )(?:\s+as\s+(?P<alias>{NAME}))?[^\S\n]*(?=;|\n|\Z)""", re.M | re.X)


class Token:
    __slots__ = ("text", "start", "end", "prev_char", "prev_token", "next_char", "spread")

    def __init__(self, text, start, end, prev_char, prev_token):
        self.spread = False
        self.text = text
        self.start = start
        self.end = end
        self.prev_char = prev_char
        self.prev_token = prev_token
        self.next_char = ""


def lex(src, *, javascript=True):
    """Return (identifier tokens in code, non-code spans [(kind, start, end)])."""
    tokens = []
    spans = []
    n = len(src)
    i = 0
    prev_char = ""      # last significant code character
    prev_prev = ""      # code character before prev_char
    prev_token = None   # last identifier token, if it is the last code item
    pending_next = []   # tokens waiting for their next significant code char
    after_header = False  # a control statement needs its body, not a divisor
    # Each ${...} code context has its own brace depth and paren stack.
    stack = [["code", 0, []]]

    def code_char(c):
        nonlocal prev_char, prev_prev, prev_token, pending_next, after_header
        prev_prev = prev_char if prev_char else ""
        prev_char = c
        prev_token = None
        after_header = False
        for t in pending_next:
            t.next_char = c
        pending_next = []

    while i < n:
        top = stack[-1]
        if top[0] == "template":
            start = i
            while i < n:
                c = src[i]
                if c == "\\":
                    i += 2
                    continue
                if c == "`":
                    break
                if c == "$" and i + 1 < n and src[i + 1] == "{":
                    break
                i += 1
            if i > start:
                spans.append(("template-text", start, min(i, n)))
            if i >= n:
                break
            if src[i] == "`":
                stack.pop()
                i += 1
                code_char("`")
            else:  # ${
                i += 2
                stack.append(["code", 0, []])
                code_char("{")
            continue

        c = src[i]
        if c in " \t\r\n":
            i += 1
            continue
        if javascript and c == "/" and i + 1 < n and src[i + 1] == "/":
            end = src.find("\n", i)
            end = n if end < 0 else end
            spans.append(("comment", i, end))
            i = end
            continue
        if javascript and c == "/" and i + 1 < n and src[i + 1] == "*":
            end = src.find("*/", i + 2)
            end = n if end < 0 else end + 2
            spans.append(("comment", i, end))
            i = end
            continue
        if c in "'\"":
            start = i
            i += 1
            while i < n and src[i] != c:
                i += 2 if src[i] == "\\" else 1
            i = min(i + 1, n)
            spans.append(("string", start, i))
            code_char(c)
            continue
        if javascript and c == "`":
            i += 1
            stack.append(["template"])
            continue
        if javascript and c == "/":
            postfix = prev_char in "+-" and prev_prev == prev_char  # i++ / 2
            is_regex = (after_header or prev_char == "" or (prev_char in REGEX_PRECEDERS and not postfix)
                        or (prev_token is not None and prev_token.text in REGEX_KEYWORDS))
            if is_regex:
                start = i
                i += 1
                in_class = False
                while i < n:
                    ch = src[i]
                    if ch == "\\":
                        i += 2
                        continue
                    if ch == "\n":
                        break
                    if in_class:
                        if ch == "]":
                            in_class = False
                    elif ch == "[":
                        in_class = True
                    elif ch == "/":
                        i += 1
                        break
                    i += 1
                while i < n and (src[i].isalnum() or src[i] == "_"):
                    i += 1  # flags
                spans.append(("regex", start, i))
                code_char("/")
                continue
            i += 1
            code_char("/")
            continue
        if IDENT_START.match(c):
            m = IDENT.match(src, i)
            tok = Token(m.group(), i, m.end(), prev_char, prev_token)
            tok.spread = prev_char == "." and src[:i].rstrip().endswith("...")
            for t in pending_next:
                t.next_char = m.group()[0]
            pending_next = [tok]
            tokens.append(tok)
            prev_prev = ""
            prev_char = m.group()[-1]
            prev_token = tok
            after_header = False
            i = m.end()
            continue
        m = NUMBER.match(src, i)
        if m and (c.isdigit() or (c == "." and i + 1 < n and src[i + 1].isdigit())):
            i = m.end()
            code_char("0")
            continue
        closes_header = False
        if c == "(":
            owner = prev_token
            if owner and owner.text == "await" and owner.prev_token and owner.prev_token.text == "for":
                owner = owner.prev_token
            top[2].append(bool(owner and owner.prev_char != "." and owner.text in CONTROL_HEADERS))
        elif c == ")" and top[2]:
            closes_header = top[2].pop()
        elif c == "{":
            top[1] += 1
        elif c == "}":
            if top[1] == 0 and len(stack) > 1:
                stack.pop()  # end of ${...}; back to template text
                i += 1
                continue
            top[1] -= 1
        i += 1
        code_char(c)
        after_header = closes_header
    return tokens, spans


def import_declarations(src, spans=None):
    """The imports of a QML document or JavaScript file, in source order.

    The single reader for the lint tools, so that an equivalent spelling (version,
    alias, semicolon, trailing comment, several on a line) can't hide a file from
    one of them. Imports come before the first brace; import text in a comment,
    string, regex or template is not one, and neither is a malformed declaration.
    Pass the spans of an earlier lex() of the same source to avoid lexing it again.
    """
    code = list(src)
    for kind, start, end in lex(src)[1] if spans is None else spans:
        # A string stays recognizable as one; other text can't complete an import.
        fill = {"comment": " ", "string": '"'}.get(kind, "#")
        code[start:end] = ["\n" if char == "\n" else fill for char in src[start:end]]
    before, brace, _rest = "".join(code).partition("{")
    header = before + brace  # The brace keeps an unfinished import from ending at the cut.
    declarations = []
    for match in IMPORT_DECLARATION.finditer(header):
        if match["uri"]:
            declarations.append(Import("module", re.sub(r"\s+", "", match["uri"]), match["alias"]))
        else:
            declarations.append(Import("path", src[match.start("path") + 1:match.end("path") - 1], match["alias"]))
    return declarations
