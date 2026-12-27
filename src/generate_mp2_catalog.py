#!/usr/bin/env python3
"""Generate data/mp2_object_catalog.json from the fheroes2 object catalog.

The MP2 and fh2m formats reference the same Heroes II sprites but index
them differently: MP2 stores (ICN file, image index) per object piece,
while fh2m stores (group, catalog position). fheroes2's
src/fheroes2/maps/map_object_info.cpp is the authoritative equivalence
table between the two: each catalog object lists its parts as
(ICN type, image index, tile offset, object type, layer).

This tool interprets the populate*() functions of that file (a scoped
subset of C++) and emits the catalog as JSON:

    python3 src/generate_mp2_catalog.py /path/to/fheroes2 [output.json] [source-ref]

The output maps, for every group, the ordered object list (the position
is the fh2m object index) with each object's parts, plus the enum tables
needed to decode MP2 object references.

IMPORTANT - pin the fheroes2 source to a map-format v13 saving ref (for
example bd10864e7715e8dc0d11a88f60e0290b7ab340b2, the parent of the
2026-12-22 "Snowy variants" commit 89bd46b8). This repo reads and writes
fh2m format version 13 (see h2decoder.CURRENT_SUPPORTED_VERSION), and
fheroes2 releases after 2026-12-22 save version 14 with two extra
ADVENTURE_POWER_UPS entries inserted at index 13 (fheroes2 shifts v13
indexes on load via convertFromV13ToV14). A catalog generated from
current master therefore resolves MP2 objects to indexes that match
neither this repo's fh2m output nor maps saved by v13-era fheroes2.
Pass the pinned ref as the optional third argument so the JSON records
it in its "source" field.
"""

import json
import re
import sys


# ---------------------------------------------------------------------------
# C++ expression evaluation
# ---------------------------------------------------------------------------

class EnumTables:
    """Parsed enum constants, addressed as Namespace::Member."""

    def __init__(self):
        self.values = {}  # (namespace, member) -> int

    def define(self, namespace, member, value):
        self.values[(namespace, member)] = value

    def lookup(self, namespace, member):
        key = (namespace, member)
        if key not in self.values:
            raise KeyError('unknown enum constant {}::{}'.format(namespace, member))
        return self.values[key]


def strip_comments(text):
    text = re.sub(r'/\*.*?\*/', ' ', text, flags=re.S)
    text = re.sub(r'//[^\n]*', '', text)
    return text


def split_top_level(text, sep=','):
    """Split on sep at paren/brace/bracket depth 0."""
    parts = []
    depth = 0
    start = 0
    for i, ch in enumerate(text):
        if ch in '([{':
            depth += 1
        elif ch in ')]}':
            depth -= 1
        elif ch == sep and depth == 0:
            parts.append(text[start:i])
            start = i + 1
    parts.append(text[start:])
    return [p.strip() for p in parts]


def transform_ternary(expr):
    """Convert C++ ternary (c ? a : b) to Python (a if c else b)."""
    # recurse into parenthesized groups first so nested ternaries are handled
    out = []
    i = 0
    while i < len(expr):
        if expr[i] == '(':
            depth = 1
            j = i + 1
            while j < len(expr) and depth:
                if expr[j] == '(':
                    depth += 1
                elif expr[j] == ')':
                    depth -= 1
                j += 1
            out.append('(' + transform_ternary(expr[i + 1:j - 1]) + ')')
            i = j
        else:
            out.append(expr[i])
            i += 1
    expr = ''.join(out)
    depth = 0
    qpos = -1
    for i, ch in enumerate(expr):
        if ch in '([{':
            depth += 1
        elif ch in ')]}':
            depth -= 1
        elif ch == '?' and depth == 0:
            qpos = i
            break
    if qpos < 0:
        return expr
    cond = expr[:qpos]
    rest = expr[qpos + 1:]
    depth = 0
    colon = -1
    for i, ch in enumerate(rest):
        if ch in '([{':
            depth += 1
        elif ch in ')]}':
            depth -= 1
        elif ch == ':' and depth == 0:
            colon = i
            break
    if colon < 0:
        raise ValueError('unbalanced ternary: ' + expr)
    a = rest[:colon]
    b = rest[colon + 1:]
    return '({} if {} else {})'.format(
        transform_ternary(a), transform_ternary(cond), transform_ternary(b))


def make_evaluator(enums, extra_functions=None):
    """Return eval_expr(expr, bindings) evaluating a C++ integer expression."""
    functions = dict(extra_functions or {})

    def eval_expr(expr, bindings):
        expr = expr.strip()
        # static_cast<Type>(x) -> (x)
        while True:
            m = re.search(r'static_cast\s*<[^>]*>\s*\(', expr)
            if not m:
                break
            depth = 1
            i = m.end()
            while i < len(expr) and depth:
                if expr[i] == '(':
                    depth += 1
                elif expr[i] == ')':
                    depth -= 1
                i += 1
            inner = expr[m.end():i - 1]
            expr = expr[:m.start()] + '(' + inner + ')' + expr[i:]
        # Artifact( x ).Level() -> ART_LEVEL(x)
        expr = re.sub(r'Artifact\s*\(\s*([^()]+?)\s*\)\.Level\s*\(\s*\)',
                      r'ART_LEVEL(\1)', expr)
        # enum constants Namespace::Member -> value
        def enum_repl(m):
            return str(enums.lookup(m.group(1), m.group(2)))
        expr = re.sub(r'\b([A-Za-z_][A-Za-z0-9_]*)::([A-Za-z_][A-Za-z0-9_]*)', enum_repl, expr)
        # numeric suffixes
        expr = re.sub(r'(\d+)[Uu][Ll]?\b', r'\1', expr)
        expr = re.sub(r'(\d+)[Ll]\b', r'\1', expr)
        # operators
        expr = expr.replace('&&', ' and ').replace('||', ' or ')
        expr = re.sub(r'!(?!=)', ' not ', expr)
        expr = re.sub(r'\btrue\b', 'True', expr)
        expr = re.sub(r'\bfalse\b', 'False', expr)
        # integer division
        expr = re.sub(r'(?<![/])/(?![/])', '//', expr)
        expr = transform_ternary(expr)
        env = dict(bindings)
        env.update(functions)
        return eval(expr, {'__builtins__': {}}, env)

    return eval_expr


# ---------------------------------------------------------------------------
# Enum parsing
# ---------------------------------------------------------------------------

def _extract_brace_body(text, brace_end_pos):
    """Given the position just after an opening '{', return the body text."""
    depth = 1
    i = brace_end_pos
    while i < len(text) and depth:
        if text[i] == '{':
            depth += 1
        elif text[i] == '}':
            depth -= 1
        i += 1
    return text[brace_end_pos:i - 1]


def find_enum_body(text, name):
    """Return the body of 'enum ... name ... { ... }'."""
    m = re.search(r'enum[^;{]*\b' + re.escape(name) + r'\b[^;{]*\{', text)
    if not m:
        raise ValueError('enum {} not found'.format(name))
    return _extract_brace_body(text, m.end())


def find_anonymous_enum_body(text, anchor_member):
    """Find an enum (named or anonymous) whose body contains anchor_member."""
    for m in re.finditer(r'enum[^;{]*\{', text):
        body = _extract_brace_body(text, m.end())
        if re.search(r'\b' + re.escape(anchor_member) + r'\b', body):
            return body
    raise ValueError('enum containing {} not found'.format(anchor_member))


def parse_enum_members(body, namespace, enums, eval_expr, start_value=0):
    """Parse enum body text; defines members sequentially in enums."""
    value = start_value
    for member in split_top_level(body):
        member = member.strip()
        if not member:
            continue
        m = re.match(r'([A-Za-z_][A-Za-z0-9_]*)\s*(?:=\s*(.*))?$', member, re.S)
        if not m:
            continue
        name, expr = m.group(1), m.group(2)
        if expr is not None:
            bindings = {n: v for (ns, n), v in enums.values.items() if ns == namespace}
            value = eval_expr(expr, bindings)
        enums.define(namespace, name, value)
        value += 1


def load_enums(fh2_path):
    """Parse all enum tables needed by the catalog from the fheroes2 tree."""
    enums = EnumTables()
    eval_expr = make_evaluator(enums)

    mp2_h = strip_comments(open(fh2_path + '/src/fheroes2/maps/mp2.h').read())
    parse_enum_members(find_enum_body(mp2_h, 'MapObjectType'), 'MP2', enums, eval_expr)
    parse_enum_members(find_enum_body(mp2_h, 'ObjectIcnType'), 'MP2', enums, eval_expr)

    moi_h = strip_comments(open(fh2_path + '/src/fheroes2/maps/map_object_info.h').read())
    parse_enum_members(find_enum_body(moi_h, 'ObjectGroup'), 'Maps', enums, eval_expr)

    mt_h = strip_comments(open(fh2_path + '/src/fheroes2/maps/maps_tiles.h').read())
    parse_enum_members(find_enum_body(mt_h, 'ObjectLayerType'), 'Maps', enums, eval_expr)

    art_h = strip_comments(open(fh2_path + '/src/fheroes2/resource/artifact.h').read())
    parse_enum_members(find_enum_body(art_h, 'ArtLevel'), 'Artifact', enums, eval_expr)
    parse_enum_members(find_anonymous_enum_body(art_h, 'ARCANE_NECKLACE'), 'Artifact', enums, eval_expr)

    mon_h = strip_comments(open(fh2_path + '/src/fheroes2/monster/monster.h').read())
    parse_enum_members(find_anonymous_enum_body(mon_h, 'PEASANT'), 'Monster', enums, eval_expr)

    res_h = strip_comments(open(fh2_path + '/src/fheroes2/resource/resource.h').read())
    parse_enum_members(find_anonymous_enum_body(res_h, 'WOOD'), 'Resource', enums, eval_expr)

    return enums


def load_artifact_levels(fh2_path, enums):
    """Parse Artifact::Level() and isUltimate() switches from artifact.cpp.

    Returns art_level(artifact_id) -> ArtLevel value. Complex returns
    (the loyalty-block case) map to -1, which never equals
    ART_TYPE_RESURRECTION, which is all the catalog filter needs.
    """
    src = strip_comments(open(fh2_path + '/src/fheroes2/resource/artifact.cpp').read())

    def parse_switch(func_name):
        m = re.search(r'\b' + re.escape(func_name) + r'\s*\([^)]*\)\s*(?:const\s*)?\{', src)
        if not m:
            raise ValueError(func_name + ' not found')
        body = _extract_brace_body(src, m.end())
        result = {}
        pending = []
        # walk case labels, defaults and returns in order
        pattern = re.compile(
            r'case\s+([A-Za-z_][A-Za-z0-9_]*)\s*:'
            r'|(default)\s*:'
            r'|(return\s+([^;]+);)')
        for cm in pattern.finditer(body):
            if cm.group(1):
                pending.append(cm.group(1))
            elif cm.group(2):
                pending.append('__default__')
            else:
                ret_expr = cm.group(4).strip()
                if re.match(r'^[A-Za-z_][A-Za-z0-9_]*$', ret_expr):
                    ret = ret_expr
                else:
                    ret = '__complex__'
                for p in pending:
                    result[p] = ret
                pending = []
        return result

    level_cases = parse_switch('Level')
    ultimate_cases = parse_switch('isUltimate')

    id_by_name = {n: v for (ns, n), v in enums.values.items() if ns == 'Artifact'}
    name_by_id = {v: n for n, v in id_by_name.items()}

    def art_level(artifact_id):
        name = name_by_id.get(artifact_id)
        if name is not None and ultimate_cases.get(name) == 'true':
            return enums.lookup('Artifact', 'ART_ULTIMATE')
        ret = level_cases.get(name, 'ART_NONE')
        if ret in ('__complex__', '__default__'):
            return -1 if ret == '__complex__' else enums.lookup('Artifact', 'ART_NONE')
        return enums.lookup('Artifact', ret)

    return art_level


# ---------------------------------------------------------------------------
# Tokenizer
# ---------------------------------------------------------------------------

TOKEN_RE = re.compile(r'''
    (?P<ws>\s+)
  | (?P<comment>//[^\n]*|/\*.*?\*/)
  | (?P<string>"[^"]*")
  | (?P<number>0[xX][0-9a-fA-F]+[UuLl]*|\d+[UuLl]*)
  | (?P<ident>[A-Za-z_][A-Za-z0-9_]*)
  | (?P<op><<=|>>=|==|!=|<=|>=|&&|\|\||\+\+|--|\+=|-=|\*=|/=|<<|>>|->|::)
  | (?P<punct>[{}()\[\];,:.?+\-*/%<>=!&|~])
''', re.X | re.S)


def join_tokens(tokens):
    """Reconstruct C++ text from tokens: space only between two word tokens."""
    out = []
    prev_word = False
    for t in tokens:
        is_word = bool(re.match(r'^[A-Za-z0-9_"]', t))
        if out and prev_word and is_word:
            out.append(' ')
        out.append(t)
        prev_word = is_word
    return ''.join(out)


def tokenize(text):
    tokens = []
    pos = 0
    while pos < len(text):
        m = TOKEN_RE.match(text, pos)
        if not m:
            raise ValueError('tokenize error at: ' + text[pos:pos + 40])
        pos = m.end()
        kind = m.lastgroup
        if kind in ('ws', 'comment'):
            continue
        tokens.append(m.group())
    return tokens


# ---------------------------------------------------------------------------
# Mini interpreter for the populate*() functions
# ---------------------------------------------------------------------------

class ObjectInfo:
    def __init__(self, object_type):
        self.object_type = object_type
        self.ground = []   # Parts
        self.top = []      # Parts
        self.metadata = [0, 0]

    def copy(self):
        o = ObjectInfo(self.object_type)
        o.ground = [p.copy() for p in self.ground]
        o.top = [p.copy() for p in self.top]
        o.metadata = list(self.metadata)
        return o


class Part:
    def __init__(self, icn_type, icn_index, dx, dy, object_type, layer, top):
        self.icn_type = icn_type
        self.icn_index = icn_index
        self.dx = dx
        self.dy = dy
        self.object_type = object_type
        self.layer = layer
        self.top = top
        self.animation_frames = 0
        self.icn_name = None

    def copy(self):
        p = Part(self.icn_type, self.icn_index, self.dx, self.dy,
                 self.object_type, self.layer, self.top)
        p.animation_frames = self.animation_frames
        p.icn_name = self.icn_name
        return p


class BreakSignal(Exception):
    pass


class ContinueSignal(Exception):
    pass


class Interpreter:
    def __init__(self, enums, eval_expr, object_types, icn_types, layers):
        self.enums = enums
        self.eval_expr = eval_expr
        self.object_types = object_types      # name -> value (MP2::OBJ_*)
        self.icn_types = icn_types            # short name -> value
        self.layers = layers                  # name -> value
        self.objects = None                   # current group vector
        self.env = {}                         # variable bindings
        self.lambdas = {}                     # name -> (params, body_tokens)
        self.current_object = None
        self.warnings = []

    # -- expression helpers -------------------------------------------------

    def ev(self, expr_text):
        bindings = dict(self.env)
        for (ns, name), value in self.enums.values.items():
            bindings.setdefault(name, value)
        return self.eval_expr(expr_text, bindings)

    def ev_icn(self, expr_text):
        """Evaluate an ObjectIcnType expression; return (value, short name)."""
        expr_text = expr_text.strip()
        m = re.match(r'^MP2::OBJ_ICN_TYPE_([A-Z0-9_]+)$', expr_text)
        if m:
            name = m.group(1)
            return self.icn_types[name], name
        value = self.ev(expr_text)
        return value, self.icn_name(value)

    def icn_name(self, value):
        for name, v in self.icn_types.items():
            if v == value:
                return name
        return 'UNKNOWN_%d' % value

    def obj_name(self, value):
        for name, v in self.object_types.items():
            if v == value:
                return name
        return 'OBJ_%d' % value

    def layer_name(self, value):
        for name, v in self.layers.items():
            if v == value:
                return name
        return 'LAYER_%d' % value

    # -- token stream helpers ------------------------------------------------

    def read_stmt_text(self, tokens, pos):
        """Read a simple statement up to its top-level ';'."""
        depth = 0
        start = pos
        while pos < len(tokens):
            t = tokens[pos]
            if t in '([{':
                depth += 1
            elif t in ')]}':
                if depth == 0:
                    break
                depth -= 1
            elif t == ';' and depth == 0:
                return join_tokens(tokens[start:pos]), pos + 1
            pos += 1
        raise ValueError('unterminated statement: ' + join_tokens(tokens[start:start + 20]))

    def find_matching(self, tokens, pos, open_ch='{', close_ch='}'):
        depth = 0
        while pos < len(tokens):
            t = tokens[pos]
            if t == open_ch:
                depth += 1
            elif t == close_ch:
                depth -= 1
                if depth == 0:
                    return pos
            pos += 1
        raise ValueError('unbalanced ' + open_ch)

    def split_args(self, tokens, pos):
        """At '(', return (arg_texts, next_pos_after_close)."""
        assert tokens[pos] == '('
        end = self.find_matching(tokens, pos, '(', ')')
        inner = tokens[pos + 1:end]
        args = []
        depth = 0
        start = 0
        for i, t in enumerate(inner):
            if t in '([{':
                depth += 1
            elif t in ')]}':
                depth -= 1
            elif t == ',' and depth == 0:
                args.append(join_tokens(inner[start:i]))
                start = i + 1
        args.append(join_tokens(inner[start:]))
        return [a.strip() for a in args if a.strip()], end + 1

    # -- statement execution -------------------------------------------------

    def exec_block(self, tokens, pos):
        assert tokens[pos] == '{'
        pos += 1
        while pos < len(tokens) and tokens[pos] != '}':
            pos = self.exec_stmt(tokens, pos)
        return pos + 1

    def exec_stmt(self, tokens, pos):
        t = tokens[pos]
        if t == '{':
            return self.exec_block(tokens, pos)
        if t == 'for':
            return self.exec_for(tokens, pos)
        if t == 'if':
            return self.exec_if(tokens, pos)
        if t == 'switch':
            return self.exec_switch(tokens, pos)
        if t == 'assert':
            pos += 1
            _, pos = self.split_args(tokens, pos)
            if pos < len(tokens) and tokens[pos] == ';':
                pos += 1
            return pos
        if t in ('break', 'continue'):
            pos += 1
            if pos < len(tokens) and tokens[pos] == ';':
                pos += 1
            raise BreakSignal() if t == 'break' else ContinueSignal()
        if t == 'return':
            _, pos = self.read_stmt_text(tokens, pos)
            return pos
        if t == 'auto' and pos + 2 < len(tokens) and tokens[pos + 2] == '=':
            return self.exec_lambda_def(tokens, pos)
        text, pos = self.read_stmt_text(tokens, pos)
        self.exec_simple(text)
        return pos

    def exec_lambda_def(self, tokens, pos):
        # auto NAME = [ ... ] ( PARAMS ) { BODY } ;
        name = tokens[pos + 1]
        pos += 3
        assert tokens[pos] == '['
        pos = self.find_matching(tokens, pos, '[', ']') + 1
        params, pos = self.split_args(tokens, pos)
        param_names = [p.split()[-1] for p in params]
        assert tokens[pos] == '{'
        end = self.find_matching(tokens, pos)
        body = tokens[pos:end + 1]
        self.lambdas[name] = (param_names, body)
        pos = end + 1
        if pos < len(tokens) and tokens[pos] == ';':
            pos += 1
        return pos

    def exec_for(self, tokens, pos):
        pos += 1
        assert tokens[pos] == '('
        end = self.find_matching(tokens, pos, '(', ')')
        header = tokens[pos + 1:end]
        pos = end + 1
        depth = 0
        colon = -1
        semi = -1
        for i, t in enumerate(header):
            if t in '([{':
                depth += 1
            elif t in ')]}':
                depth -= 1
            elif t == ':' and depth == 0 and header[i - 1] != ':' and (i + 1 >= len(header) or header[i + 1] != ':'):
                colon = i
            elif t == ';' and depth == 0 and semi < 0:
                semi = i
        if colon >= 0 and semi < 0:
            decl = join_tokens(header[:colon])
            range_expr = join_tokens(header[colon + 1:])
            return self.exec_for_range(decl, range_expr, tokens, pos)
        parts = []
        depth = 0
        start = 0
        for i, t in enumerate(header):
            if t in '([{':
                depth += 1
            elif t in ')]}':
                depth -= 1
            elif t == ';' and depth == 0:
                parts.append(join_tokens(header[start:i]))
                start = i + 1
        parts.append(join_tokens(header[start:]))
        init, cond, incr = parts[0], parts[1], parts[2]
        if init:
            self.exec_simple(init)
        body_pos = pos
        end_pos = self.skip_stmt(tokens, pos)
        while True:
            if cond and not self.ev(cond):
                break
            try:
                self.exec_stmt(tokens, body_pos)
            except ContinueSignal:
                pass
            except BreakSignal:
                break
            if incr:
                self.exec_simple(incr)
        return end_pos

    def exec_for_range(self, decl, range_expr, tokens, pos):
        values = self.eval_range(range_expr)
        m = re.match(r'^(?:const\s+)?(?:auto|MP2::ObjectIcnType|MP2::MapObjectType|uint32_t|int32_t|uint8_t|int|size_t)\s*&?\s*(.+)$',
                     decl.strip())
        target = m.group(1).strip()
        if target.startswith('['):
            names = [n.strip() for n in target.strip('[]').split(',')]
        else:
            names = [target.split()[-1]]
        saved = {n: self.env.get(n) for n in names}
        body_pos = pos
        end_pos = self.skip_stmt(tokens, pos)
        for value in values:
            if len(names) == 1:
                self.env[names[0]] = value
            else:
                for n, v in zip(names, value):
                    self.env[n] = v
            try:
                self.exec_stmt(tokens, body_pos)
            except ContinueSignal:
                continue
            except BreakSignal:
                break
        for n, v in saved.items():
            if v is None:
                self.env.pop(n, None)
            else:
                self.env[n] = v
        return end_pos

    def eval_range(self, range_expr):
        range_expr = range_expr.strip()
        if range_expr.startswith('{'):
            inner = range_expr.strip('{}')
            values = []
            for item in split_top_level(inner):
                item = item.strip()
                m = re.match(r'^std::make_pair\s*\((.*)\)$', item, re.S)
                if m:
                    pair = split_top_level(m.group(1))
                    values.append(tuple(self.ev(p) for p in pair))
                else:
                    values.append(self.ev(item))
            return values
        raise ValueError('unsupported range: ' + range_expr)

    def exec_if(self, tokens, pos):
        pos += 1
        assert tokens[pos] == '('
        cond_args, pos = self.split_args(tokens, pos)
        cond_text = cond_args[0]
        if self.ev(cond_text):
            pos = self.exec_stmt(tokens, pos)
            if pos < len(tokens) and tokens[pos] == 'else':
                pos += 1
                pos = self.skip_stmt(tokens, pos)
            return pos
        pos = self.skip_stmt(tokens, pos)
        if pos < len(tokens) and tokens[pos] == 'else':
            pos += 1
            pos = self.exec_stmt(tokens, pos)
        return pos

    def skip_stmt(self, tokens, pos):
        t = tokens[pos]
        if t == '{':
            return self.find_matching(tokens, pos) + 1
        if t == 'if':
            pos += 1
            while tokens[pos] != '(':
                pos += 1
            pos = self.find_matching(tokens, pos, '(', ')') + 1
            pos = self.skip_stmt(tokens, pos)
            if pos < len(tokens) and tokens[pos] == 'else':
                pos = self.skip_stmt(tokens, pos + 1)
            return pos
        if t in ('for', 'switch'):
            pos += 1
            while tokens[pos] != '(':
                pos += 1
            pos = self.find_matching(tokens, pos, '(', ')') + 1
            return self.skip_stmt(tokens, pos)
        _, pos = self.read_stmt_text(tokens, pos)
        return pos

    def exec_switch(self, tokens, pos):
        pos += 1
        assert tokens[pos] == '('
        cond_args, pos = self.split_args(tokens, pos)
        value = self.ev(cond_args[0])
        assert tokens[pos] == '{'
        end = self.find_matching(tokens, pos)
        body = tokens[pos + 1:end]
        cases = []
        i = 0
        while i < len(body):
            if body[i] == 'case':
                j = i + 1
                depth = 0
                while body[j] != ':' or depth:
                    if body[j] in '([{':
                        depth += 1
                    elif body[j] in ')]}':
                        depth -= 1
                    j += 1
                cases.append((self.ev(join_tokens(body[i + 1:j])), j + 1))
                i = j + 1
            elif body[i] == 'default':
                j = i + 1
                while body[j] != ':':
                    j += 1
                cases.append((None, j + 1))
                i = j + 1
            else:
                i += 1
        start = None
        default = None
        for label, stmt_pos in cases:
            if label == value:
                start = stmt_pos
                break
            if label is None:
                default = stmt_pos
        if start is None:
            start = default
        if start is not None:
            try:
                sub = body[start:]
                p = 0
                while p < len(sub):
                    p = self.exec_stmt(sub, p)
            except BreakSignal:
                pass
        return end + 1

    # -- simple statements ----------------------------------------------------

    def exec_simple(self, text):
        text = text.strip()
        if not text:
            return
        if text.endswith(';'):
            text = text[:-1].strip()

        m = re.match(r'^objects\.resize\(\s*(.+?)\s*,\s*Maps::ObjectInfo\s*\{\s*(.+?)\s*\}\s*\)$', text, re.S)
        if m:
            count = self.ev(m.group(1))
            obj_type = self.ev(m.group(2))
            self.objects.extend(ObjectInfo(obj_type) for _ in range(count))
            return

        m = re.match(r'^(objects\[[^\]]+\]|object)\.(groundLevelParts|topLevelParts)\.emplace_back\((.*)\)$', text, re.S)
        if m:
            obj = self.resolve_object(m.group(1))
            self.exec_emplace_back(obj, m.group(2) == 'topLevelParts', m.group(3))
            return

        m = re.match(r'^object\.(groundLevelParts|topLevelParts)\.back\(\)\.animationFrames\s*=\s*(.+)$', text, re.S)
        if m:
            parts = self.current_object.top if m.group(1) == 'topLevelParts' else self.current_object.ground
            parts[-1].animation_frames = self.ev(m.group(2))
            return

        m = re.match(r'^object\.(groundLevelParts|topLevelParts)\.pop_back\(\)$', text)
        if m:
            parts = self.current_object.top if m.group(1) == 'topLevelParts' else self.current_object.ground
            parts.pop()
            return

        m = re.match(r'^objects\.emplace_back\(\s*std::move\(\s*object\s*\)\s*\)$', text)
        if m:
            self.objects.append(self.current_object)
            self.current_object = None
            return

        m = re.match(r'^objects\.emplace_back\(\s*object\s*\)$', text)
        if m:
            self.objects.append(self.current_object.copy())
            return

        m = re.match(r'^objects\.emplace_back\(\s*Maps::ObjectInfo\s*\{\s*(.+?)\s*\}\s*\)$', text, re.S)
        if m:
            self.objects.append(ObjectInfo(self.ev(m.group(1))))
            return

        m = re.match(r'^objects\[(.+?)\]\s*=\s*objects\[(.+?)\]$', text, re.S)
        if m:
            a = self.ev(m.group(1))
            b = self.ev(m.group(2))
            while len(self.objects) <= max(a, b):
                self.objects.append(ObjectInfo(0))
            self.objects[a] = self.objects[b].copy()
            return

        m = re.match(r'^(objects\[[^\]]+\]|object)\.metadata\[(\d+)\]\s*=\s*(.+)$', text, re.S)
        if m:
            obj = self.resolve_object(m.group(1))
            obj.metadata[int(m.group(2))] = self.ev(m.group(3))
            return

        m = re.match(r'^Maps::ObjectInfo\s+(\w+)\s*\{\s*(.+?)\s*\}$', text, re.S)
        if m:
            self.current_object = ObjectInfo(self.ev(m.group(2)))
            self.env[m.group(1)] = self.current_object
            return

        m = re.match(r'^(\w+)\s*\((.*)\)$', text, re.S)
        if m and m.group(1) in self.lambdas:
            self.exec_lambda_call(m.group(1), m.group(2))
            return

        m = re.match(r'^\+\+(\w+)$', text)
        if m:
            self.env[m.group(1)] = self.env.get(m.group(1), 0) + 1
            return
        m = re.match(r'^(\w+)\+\+$', text)
        if m:
            self.env[m.group(1)] = self.env.get(m.group(1), 0) + 1
            return
        m = re.match(r'^(\w+)\s*\+=\s*(.+)$', text, re.S)
        if m:
            self.env[m.group(1)] = self.env.get(m.group(1), 0) + self.ev(m.group(2))
            return
        m = re.match(r'^(\w+)\s*-=\s*(.+)$', text, re.S)
        if m:
            self.env[m.group(1)] = self.env.get(m.group(1), 0) - self.ev(m.group(2))
            return

        # paren-init declaration: const TYPE name( EXPR )
        m = re.match(r'^(?:const\s+)?([A-Za-z_][A-Za-z0-9_:]*)\s+(\w+)\s*\((.+)\)$', text, re.S)
        if m and m.group(1) in ('uint32_t', 'int32_t', 'uint8_t', 'int', 'size_t', 'bool',
                                'MP2::ObjectIcnType', 'MP2::MapObjectType'):
            self.env[m.group(2)] = self.ev(m.group(3))
            return

        # declaration: [const] TYPE name = EXPR
        m = re.match(r'^(?:const\s+)?([A-Za-z_][A-Za-z0-9_:]*)\s+(\w+)\s*=\s*(.+)$', text, re.S)
        if m and m.group(1) in ('uint32_t', 'int32_t', 'uint8_t', 'int', 'size_t', 'auto',
                                'bool', 'MP2::ObjectIcnType', 'MP2::MapObjectType'):
            if m.group(1) == 'bool':
                self.env[m.group(2)] = bool(self.ev(m.group(3)))
            else:
                self.env[m.group(2)] = self.ev(m.group(3))
            return

        # plain assignment to a known variable
        m = re.match(r'^(\w+)\s*=\s*(.+)$', text, re.S)
        if m and m.group(1) in self.env:
            self.env[m.group(1)] = self.ev(m.group(2))
            return

        self.warnings.append('unhandled statement: ' + text[:120])

    def ev_point(self, expr):
        m = re.match(r'^fheroes2::Point\s*\{\s*(.+?)\s*,\s*(.+?)\s*\}$', expr.strip(), re.S)
        if not m:
            raise ValueError('bad point: ' + expr)
        return (self.ev(m.group(1)), self.ev(m.group(2)))

    def resolve_object(self, target):
        if target == 'object':
            return self.current_object
        m = re.match(r'^objects\[(.+?)\]$', target, re.S)
        idx = self.ev(m.group(1))
        while len(self.objects) <= idx:
            self.objects.append(ObjectInfo(0))
        return self.objects[idx]

    def exec_emplace_back(self, obj, is_top, args_text):
        args = split_top_level(args_text)
        icn_value, icn_name = self.ev_icn(args[0])
        icn_index = self.ev(args[1])
        dx, dy = self.ev_point(args[2])
        object_type = self.ev(args[3])
        if is_top:
            layer = self.layers['OBJECT_LAYER']
        else:
            layer = self.ev(args[4]) if len(args) > 4 else self.layers['OBJECT_LAYER']
        part = Part(icn_value, icn_index, dx, dy, object_type, layer, is_top)
        part.icn_name = icn_name
        if is_top:
            obj.top.append(part)
        else:
            obj.ground.append(part)

    def exec_lambda_call(self, name, args_text):
        param_names, body = self.lambdas[name]
        args = split_top_level(args_text)
        saved = {}
        for pname, atext in zip(param_names, args):
            saved[pname] = self.env.get(pname)
            self.env[pname] = self.ev(atext)
        try:
            self.exec_block(body, 0)
        finally:
            for pname, v in saved.items():
                if v is None:
                    self.env.pop(pname, None)
                else:
                    self.env[pname] = v

    # -- driver ----------------------------------------------------------------

    def run_function(self, tokens, objects):
        self.objects = objects
        self.env = {'objects': objects}
        self.current_object = None
        self.exec_block(tokens, 0)


def find_function(tokens, name):
    """Find 'void name(...)' and return the token index of its body '{'."""
    for i, t in enumerate(tokens):
        if t == name and i > 0 and tokens[i - 1] == 'void':
            j = i + 1
            while tokens[j] != '{':
                j += 1
            return j
    raise ValueError('function ' + name + ' not found')


def main():
    if len(sys.argv) < 2:
        print(__doc__)
        sys.exit(1)
    fh2_path = sys.argv[1].rstrip('/')
    out_path = sys.argv[2] if len(sys.argv) > 2 else 'data/mp2_object_catalog.json'

    enums = load_enums(fh2_path)
    art_level = load_artifact_levels(fh2_path, enums)
    eval_expr = make_evaluator(enums, {'ART_LEVEL': art_level})

    object_types = {name: v for (ns, name), v in enums.values.items()
                    if ns == 'MP2' and name.startswith('OBJ') and not name.startswith('OBJ_ICN_TYPE')}
    icn_types = {name.replace('OBJ_ICN_TYPE_', ''): v for (ns, name), v in enums.values.items()
                 if ns == 'MP2' and name.startswith('OBJ_ICN_TYPE_')}
    layers = {name: v for (ns, name), v in enums.values.items()
              if ns == 'Maps' and name.endswith('LAYER')}
    group_names = ['NONE', 'ROADS', 'STREAMS', 'LANDSCAPE_MOUNTAINS', 'LANDSCAPE_ROCKS',
                   'LANDSCAPE_TREES', 'LANDSCAPE_WATER', 'LANDSCAPE_MISCELLANEOUS',
                   'LANDSCAPE_TOWN_BASEMENTS', 'LANDSCAPE_FLAGS', 'ADVENTURE_ARTIFACTS',
                   'ADVENTURE_DWELLINGS', 'ADVENTURE_MINES', 'ADVENTURE_POWER_UPS',
                   'ADVENTURE_TREASURES', 'ADVENTURE_WATER', 'ADVENTURE_MISCELLANEOUS',
                   'KINGDOM_HEROES', 'KINGDOM_TOWNS', 'MONSTERS', 'MAP_EXTRAS', 'GROUP_COUNT']
    groups = {name: enums.lookup('Maps', name) for name in group_names}

    src = strip_comments(open(fh2_path + '/src/fheroes2/maps/map_object_info.cpp').read())
    src = re.sub(r'^[ \t]*#[^\n]*$', '', src, flags=re.M)  # preprocessor lines
    tokens = tokenize(src)

    interp = Interpreter(enums, eval_expr, object_types, icn_types, layers)

    pop_calls = re.findall(
        r'(populate\w+)\(\s*objectData\[static_cast<size_t>\(\s*Maps::ObjectGroup::(\w+)\s*\)\]\s*\)',
        src)
    catalog = {}
    for func_name, group_name in pop_calls:
        body_pos = find_function(tokens, func_name)
        body_tokens = tokens[body_pos:interp.find_matching(tokens, body_pos) + 1]
        objects = []
        interp.run_function(body_tokens, objects)
        catalog[group_name] = objects
        print('{:32s} {:4d} objects'.format(group_name, len(objects)))

    if interp.warnings:
        print('\nWARNINGS ({}):'.format(len(interp.warnings)))
        for w in interp.warnings[:20]:
            print('  ' + w)

    def part_to_json(p):
        return {
            'icn': p.icn_name,
            'index': p.icn_index,
            'dx': p.dx,
            'dy': p.dy,
            'objectType': interp.obj_name(p.object_type),
            'layer': interp.layer_name(p.layer),
            'anim': p.animation_frames,
            'top': p.top,
        }

    out = {
        'source': 'fheroes2 src/fheroes2/maps/map_object_info.cpp'
                  + (' @ ' + sys.argv[3] if len(sys.argv) > 3 else ''),
        'icnTypes': [name for name, _ in sorted(icn_types.items(), key=lambda kv: kv[1])],
        'layers': [name for name, _ in sorted(layers.items(), key=lambda kv: kv[1])],
        'groups': [name for name, _ in sorted(groups.items(), key=lambda kv: kv[1])],
        'objectTypes': {name: v for name, v in sorted(object_types.items(), key=lambda kv: kv[1])},
        'catalog': {},
    }
    for group_name, objects in catalog.items():
        out['catalog'][group_name] = [
            {
                'objectType': interp.obj_name(o.object_type),
                'metadata': o.metadata,
                'parts': [part_to_json(p) for p in o.ground] + [part_to_json(p) for p in o.top],
            }
            for o in objects
        ]

    with open(out_path, 'w') as f:
        json.dump(out, f, indent=1)
    print('\nwritten to ' + out_path)

    # self-checks mirroring fheroes2's WITH_DEBUG asserts
    errors = 0
    for group_name, objects in catalog.items():
        for i, o in enumerate(objects):
            if not o.ground:
                print('ERROR: {}[{}] has no ground parts'.format(group_name, i))
                errors += 1
            elif o.ground[0].object_type != o.object_type:
                print('ERROR: {}[{}] main part type {} != object type {}'.format(
                    group_name, i, interp.obj_name(o.ground[0].object_type),
                    interp.obj_name(o.object_type)))
                errors += 1
    print('self-check errors: {}'.format(errors))
    sys.exit(1 if errors or interp.warnings else 0)


if __name__ == '__main__':
    main()
