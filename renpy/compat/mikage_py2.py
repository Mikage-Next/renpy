# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright 2026 Mashiro (itsCheney) and Mikage contributors
#
# Part of the Mikage fork of Ren'Py (branch mikage). Helps games written for
# Ren'Py 6 and 7, which ran their Python on Python 2, run on Ren'Py 8:
#
# * more Python 2 syntax fixes for renpy.compat.fixes: `except E, e:`,
#   `exec "code" in ns`, and ur"..." strings;
# * the same fixes for the game's own .py modules, which Ren'Py's importer
#   otherwise compiles as plain Python 3;
# * renpy.open_file / renpy.file give text lines (not bytes) when iterated or
#   read line by line in games made with Ren'Py before 8.0, as Python 2's str
#   allowed;
# * Python 2 names for standard library modules (cPickle, StringIO, ...).

from __future__ import annotations

import ast
import importlib
import importlib.abc
import importlib.util
import io
import sys
import token
import tokenize
from collections.abc import Iterator

import renpy

################################################################################
# Token fixes, called from renpy.compat.fixes.


def fix_ur_strings(tokens: Iterator[tokenize.TokenInfo]):
    """
    Python 2's ur"..." literal tokenizes on Python 3 as the name `ur` directly
    followed by a string. Joins them into one raw string.
    """

    pending: tokenize.TokenInfo | None = None

    for t in tokens:
        if pending is not None:
            if t.type == token.STRING and t.start == pending.end:
                yield tokenize.TokenInfo(token.STRING, "r" + t.string, pending.start, t.end, t.line)
                pending = None
                continue

            yield pending
            pending = None

        if t.type == token.NAME and t.string.lower() == "ur":
            pending = t
            continue

        yield t

    if pending is not None:
        yield pending


def _body_end(line: list[tokenize.TokenInfo]) -> int:
    """
    Returns the index just past the last token of the line's code, before a
    trailing comment and the NEWLINE.
    """

    end = len(line)

    while end and line[end - 1].type in (token.NEWLINE, token.NL, token.COMMENT, token.ENDMARKER):
        end -= 1

    return end


def fix_except(line: list[tokenize.TokenInfo]):
    """
    Turns `except E, e:` into `except E as e:`.
    """

    if len(line) < 5 or line[0].type != token.NAME or line[0].string != "except":
        return line

    end = _body_end(line)

    # ... , NAME :
    if end < 5 or line[end - 1].exact_type != token.COLON:
        return line

    if line[end - 2].type != token.NAME or line[end - 3].exact_type != token.COMMA:
        return line

    depth = 0

    for t in line[1 : end - 3]:
        if t.exact_type in (token.LPAR, token.LSQB, token.LBRACE):
            depth += 1
        elif t.exact_type in (token.RPAR, token.RSQB, token.RBRACE):
            depth -= 1

    if depth != 0:
        return line

    comma = line[end - 3]
    newline = list(line)
    newline[end - 3] = tokenize.TokenInfo(token.NAME, " as", comma.start, comma.end, comma.line)
    return newline


def fix_exec(line: list[tokenize.TokenInfo]):
    """
    Turns the Python 2 statement `exec code [in globals[, locals]]` into a call
    to exec().
    """

    if len(line) < 2 or line[0].type != token.NAME or line[0].string != "exec":
        return line

    end = _body_end(line)

    if end < 2 or line[1].exact_type == token.LPAR:
        return line

    old = line[0]
    newline = [old, tokenize.TokenInfo(token.OP, "(", old.end, old.end, old.line)]

    depth = 0

    for t in line[1:end]:
        if t.exact_type in (token.LPAR, token.LSQB, token.LBRACE):
            depth += 1
        elif t.exact_type in (token.RPAR, token.RSQB, token.RBRACE):
            depth -= 1

        if depth == 0 and t.type == token.NAME and t.string == "in":
            t = tokenize.TokenInfo(token.OP, ",", t.start, t.end, t.line)

        newline.append(t)

    last = line[end - 1]
    newline.append(tokenize.TokenInfo(token.OP, ")", last.end, last.end, last.line))
    newline.extend(line[end:])

    return newline


################################################################################
# The game's own .py modules.


def compile_module(source: bytes, filename: str):
    """
    Compiles a game module that failed to compile as Python 3, after applying
    renpy.compat.fixes to it. Raises SyntaxError if that doesn't help either.
    """

    import renpy.compat.fixes

    text = importlib.util.decode_source(source)
    fixed = renpy.compat.fixes.fix_tokens(text)
    tree = compile(fixed, filename, "exec", ast.PyCF_ONLY_AST, dont_inherit=True)

    try:
        return compile(tree, filename, "exec", dont_inherit=True)
    except SyntaxError:
        tree = ast.fix_missing_locations(renpy.compat.fixes.fix_ast(tree))
        return compile(tree, filename, "exec", dont_inherit=True)


################################################################################
# Files.


def python2_game() -> bool:
    """
    True if the game was made with a Ren'Py older than 8.0, whose Python was
    Python 2.
    """

    version = renpy.config.script_version or renpy.config.early_script_version

    try:
        return bool(version) and tuple(version) < (8, 0, 0)
    except TypeError:
        return False


class Py2Str(str):
    """
    A line read from a game file. Python 2 code often decoded lines it read,
    so decode() and encode() are kept working.
    """

    __slots__ = ()

    def decode(self, encoding="utf-8", errors="strict"):
        return str(self)


def _keep_py2str(name):
    method = getattr(str, name)

    def wrapper(self, *args, **kwargs):
        rv = method(self, *args, **kwargs)

        if type(rv) is str:
            return Py2Str(rv)
        elif isinstance(rv, (list, tuple)):
            return type(rv)(Py2Str(i) if type(i) is str else i for i in rv)

        return rv

    wrapper.__name__ = name
    return wrapper


# So that line.strip().split(",")[0].decode("utf-8") keeps working.
for _name in (
    "__getitem__", "strip", "lstrip", "rstrip", "split", "rsplit", "splitlines", "partition",
    "rpartition", "replace", "lower", "upper", "title", "capitalize", "expandtabs",
):
    setattr(Py2Str, _name, _keep_py2str(_name))

del _name


def _text(line: bytes) -> Py2Str:
    return Py2Str(line.decode("utf-8", "surrogateescape"))


class Py2LineReader(io.BufferedReader):
    """
    A binary game file whose lines are text, as Python 2 code expects when it
    iterates over a file. read() still returns bytes, so copying a file
    (open(..., "wb").write(renpy.file(...).read())) keeps working.
    """

    def readline(self, size=-1):  # type: ignore
        return _text(super().readline(size))

    def readlines(self, hint=-1):  # type: ignore
        return [_text(i) for i in super().readlines(hint)]

    def __next__(self):
        line = super().readline()

        if not line:
            raise StopIteration

        return _text(line)


################################################################################
# Standard library modules renamed in Python 3.

MODULE_ALIASES: dict[str, str] = {
    "__builtin__": "builtins",
    "cPickle": "pickle",
    "cStringIO": "io",
    "StringIO": "io",
    "ConfigParser": "configparser",
    "Queue": "queue",
    "copy_reg": "copyreg",
    "thread": "_thread",
    "urlparse": "urllib.parse",
    "urllib2": "urllib.request",
    "httplib": "http.client",
    "htmlentitydefs": "html.entities",
    "HTMLParser": "html.parser",
    "cookielib": "http.cookiejar",
    "repr": "reprlib",
    "commands": "subprocess",
}


class _AliasLoader(importlib.abc.Loader):
    def __init__(self, target: str):
        self.target = target

    def create_module(self, spec):
        return importlib.import_module(self.target)

    def exec_module(self, module):
        pass


class ModuleAliasFinder(importlib.abc.MetaPathFinder):
    """
    Last on sys.meta_path, so a real module of the same name always wins.
    """

    def find_spec(self, fullname, path, target=None):
        if path is not None:
            return None

        alias = MODULE_ALIASES.get(fullname)

        if alias is None:
            return None

        return importlib.util.spec_from_loader(fullname, _AliasLoader(alias))


def install_module_aliases() -> None:
    if not any(isinstance(i, ModuleAliasFinder) for i in sys.meta_path):
        sys.meta_path.append(ModuleAliasFinder())


install_module_aliases()
