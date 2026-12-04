#!/usr/bin/env python3
"""Generate the version-specific Rex definitions from a running Rex server and app.

Writes library/methods.lua (server methods, rex.session and terminal options) and
library/actions.lua (app actions). library/rex.lua is maintained by hand.
"""
import argparse
import json
import os
import pathlib
import re
import subprocess
import sys
import tempfile

LIBRARY = pathlib.Path(__file__).resolve().parent.parent / "library"
HAND_WRITTEN = LIBRARY / "rex.lua"

LUA_KEYWORDS = frozenset({
    "and", "break", "do", "else", "elseif", "end", "false", "for", "function", "if", "in",
    "local", "nil", "not", "or", "repeat", "return", "then", "true", "until", "while",
})
SCALAR_TYPES = {"string": "string", "boolean": "boolean", "integer": "integer", "number": "number"}
# The Lua reference lists these on rex.session, but session.help does not report them.
EXTRA_SESSION_METHODS = ("session.attach", "session.detach", "session.help")
TERMINAL_FLAVOR = "com.superlogical.terminal.shell"


class RexError(Exception):
    pass


# Text helpers


def one_line(text):
    return re.sub(r"\s+", " ", text or "").strip()


def doc(text):
    """A trailing description, separated with `#` so it can never be read as part of a type."""
    text = one_line(text)
    return f" # {text}" if text else ""


def ident(name):
    return re.sub(r"[^A-Za-z0-9]", "_", name)


def field_name(name):
    if re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", name) and name not in LUA_KEYWORDS:
        return name
    return f"[{json.dumps(name)}]"


def literal(value):
    if isinstance(value, bool):
        return "true" if value else "false"
    return json.dumps(value)


def anchor_class(anchor):
    return "Rex" + "".join(part.capitalize() for part in re.split(r"[^A-Za-z0-9]+", anchor) if part)


def union(types):
    return "|".join(dict.fromkeys(types)) or "any"


def is_null(schema):
    return isinstance(schema, dict) and schema.get("type") == "null"


def collect_anchors(schema, found=None):
    """Map each `$anchor` inside a schema to the subschema that declares it."""
    found = {} if found is None else found
    if isinstance(schema, dict):
        if "$anchor" in schema:
            found.setdefault(schema["$anchor"], schema)
        for value in schema.values():
            collect_anchors(value, found)
    elif isinstance(schema, list):
        for value in schema:
            collect_anchors(value, found)
    return found


# LuaCATS output


class ClassRegistry:
    """Collects `---@class` blocks and guarantees every class name is defined once."""

    def __init__(self, reserved=()):
        self.blocks = []
        self.names = set(reserved)
        self.anchors = {}  # (anchor, is_input) -> (schema, lua type)

    def reserve(self, name):
        if name in self.names:
            raise RexError(f"two schemas map to the same class name {name}")
        self.names.add(name)

    def add(self, lines):
        self.blocks.append("\n".join(lines))

    def render(self):
        return "\n\n".join(self.blocks)


class TypeMapper:
    """Maps the JSON Schemas Rex reports to LuaCATS types, defining a class for each object."""

    def __init__(self, registry, anchors=None, is_input=False):
        self.registry = registry
        self.anchors = anchors or {}
        self.is_input = is_input

    def lua_type(self, schema, class_name, prop=""):
        """Return (type, nullable). `class_name` names any class defined for an object schema."""
        if not isinstance(schema, dict):
            return "any", False
        if self.is_input and prop == "layout":
            return "RexLayout", self._nullable(schema)
        if "$ref" in schema:
            return self._ref(schema["$ref"])
        if "$anchor" in schema:
            return self._anchor(schema["$anchor"], schema), self._nullable(schema)
        for key in ("oneOf", "anyOf"):
            if key in schema:
                return self._union(schema[key], class_name)
        if "const" in schema and isinstance(schema["const"], (str, int, float, bool)):
            return literal(schema["const"]), False
        if "enum" in schema:
            values = [v for v in schema["enum"] if isinstance(v, (str, int, float, bool))]
            if values:
                return union(literal(v) for v in values), None in schema["enum"] or self._nullable(schema)
        types = schema.get("type", [])
        types = types if isinstance(types, list) else [types]
        mapped = [self._single(t, schema, class_name) for t in types if t != "null"]
        return union(mapped), "null" in types

    def define(self, name, schema, intro=""):
        """Define class `name` with one field per property of an object schema.

        An input field is optional only when it is not required: Lua cannot send an explicit null,
        so a required key must be present. An output field is optional when it may also be null.
        """
        self.registry.reserve(name)
        schema = schema if isinstance(schema, dict) else {}
        required = set(schema.get("required") or [])
        lines = [f"---{intro}"] if intro else []
        lines.append(f"---@class {name}")
        for prop, sub in (schema.get("properties") or {}).items():
            typ, nullable = self.lua_type(sub, f"{name}_{ident(prop)}", prop)
            optional = "?" if prop not in required or (nullable and not self.is_input) else ""
            desc = sub.get("description") if isinstance(sub, dict) else ""
            lines.append(f"---@field {field_name(prop)} {typ}{optional}{doc(desc)}")
        self.registry.add(lines)

    def _nullable(self, schema):
        types = schema.get("type")
        return isinstance(types, list) and "null" in types

    def _single(self, json_type, schema, class_name):
        if json_type in SCALAR_TYPES:
            return SCALAR_TYPES[json_type]
        if json_type == "array":
            item, _ = self.lua_type(schema.get("items"), f"{class_name}_item")
            return f"({item})[]" if "|" in item else f"{item}[]"
        if json_type == "object":
            return self._object(schema, class_name)
        return "any"

    def _object(self, schema, class_name):
        if schema.get("properties"):
            self.define(class_name, schema)
            return class_name
        extra = schema.get("additionalProperties")
        if isinstance(extra, dict):
            value, _ = self.lua_type(extra, f"{class_name}_value")
            return f"table<string, {value}>"
        return "table"

    def _union(self, branches, class_name):
        parts, nullable = [], False
        for i, branch in enumerate(branches):
            if is_null(branch):
                nullable = True
                continue
            typ, branch_nullable = self.lua_type(branch, f"{class_name}_{i + 1}")
            parts.append(typ)
            nullable = nullable or branch_nullable
        return union(parts), nullable

    def _ref(self, ref):
        """Resolve a `#anchor` reference. Other reference forms are not used by Rex and map to `any`."""
        anchor = ref[1:] if ref.startswith("#") and "/" not in ref else None
        if anchor not in self.anchors:
            return "any", False
        target = self.anchors[anchor]
        return self._anchor(anchor, target), self._nullable(target)

    def _anchor(self, anchor, schema):
        """One shared class per anchor, so recursive and repeated schemas resolve to the same type."""
        key = (anchor, self.is_input)
        if key in self.registry.anchors:
            known, typ = self.registry.anchors[key]
            if known != schema:
                raise RexError(f"anchor {anchor!r} has different schemas in different methods")
            return typ
        # Inputs and outputs map `layout` differently, so each direction gets its own class.
        name = anchor_class(anchor) + ("In" if self.is_input else "")
        body = {k: v for k, v in schema.items() if k != "$anchor"}
        # Registered before mapping the body, so a $ref back to this anchor resolves instead of recursing.
        self.registry.anchors[key] = (schema, name if body.get("properties") else "any")
        if body.get("properties"):
            self.define(name, body)
            return name
        typ = self.lua_type(body, name)[0]
        self.registry.anchors[key] = (schema, typ)
        return typ


# Rex CLI


def run_rex(*args):
    command = ["rex", "--autostart=false", *args]
    try:
        result = subprocess.run(command, check=True, capture_output=True, text=True)
    except FileNotFoundError:
        raise RexError("the rex CLI is not on PATH") from None
    except subprocess.CalledProcessError as e:
        raise RexError(f"`{' '.join(command)}` failed: {(e.stderr or e.stdout).strip()}") from None
    try:
        return json.loads(result.stdout)
    except json.JSONDecodeError:
        raise RexError(f"`{' '.join(command)}` did not print JSON") from None


def rex_json(*args):
    return run_rex(*args, "--json")


def rex_call(method, block=None):
    target = ["-s", block] if block else []
    return run_rex("api", "call", *target, method, "{}")


def pick_app(clients, wanted):
    apps = [
        c for c in clients
        if (c.get("info") or {}).get("kind") == "app" and c.get("connection_state") == "connected"
    ]
    if wanted:
        apps = [
            c for c in apps
            if wanted in ((c["info"].get("label") or ""), c["client_id"]) or c["client_id"].startswith(wanted)
        ]
        if not apps:
            raise RexError(f"no connected Rex app matches --client {wanted}")
    if not apps:
        raise RexError("no Rex app is connected: open Rex.app")
    if len(apps) > 1:
        raise RexError("several Rex apps are connected: pick one with --client (see `rex client ls`)")
    return apps[0]


# Generated files


def header(source, version):
    return (
        "---@meta\n"
        f"-- Generated by scripts/generate.py from {source} ({version}). Do not edit by hand.\n"
    )


def hand_written_names():
    """Class and alias names in library/rex.lua, which generated classes must not reuse."""
    return set(re.findall(r"^---@(?:class|alias)\s+([A-Za-z_][A-Za-z0-9_]*)", HAND_WRITTEN.read_text(), re.M))


def needs_args(schema, ignore=()):
    return bool(set((schema or {}).get("required") or []) - set(ignore))


def build_methods(methods, session_names, terminal_options, version, reserved=()):
    registry = ClassRegistry(reserved)
    names = sorted(m["name"] for m in methods)
    by_name = {m["name"]: m for m in methods}
    wanted = sorted(set(session_names) | set(EXTRA_SESSION_METHODS))
    missing = [n for n in wanted if n not in by_name]
    if missing:
        raise RexError(f"session methods missing from `rex api list`: {', '.join(missing)}")
    session_methods = [by_name[n] for n in wanted]

    alias = ["---@alias RexMethod"]
    alias += [f'---| "{n}"{doc(by_name[n].get("description"))}' for n in names]
    registry.add(alias)

    for name in names:
        method, base = by_name[name], ident(name)
        TypeMapper(registry, collect_anchors(method.get("input_schema")), is_input=True).define(
            f"RexIn_{base}", method.get("input_schema"))
        TypeMapper(registry, collect_anchors(method.get("output_schema"))).define(
            f"RexOut_{base}", method.get("output_schema"))

    for method in session_methods:
        base = ident(method["name"])
        schema = method.get("input_schema") or {}
        lines = [f"---@class RexSessionIn_{base}: RexIn_{base}"]
        if "session_id" in (schema.get("properties") or {}):
            lines.append("---@field session_id string? # Defaults to the current session")
        registry.reserve(f"RexSessionIn_{base}")
        registry.add(lines)

    def session_api(class_name, intro, input_prefix, ignore):
        lines = [f"---{intro}", f"---@class {class_name}"]
        for method in session_methods:
            base = ident(method["name"])
            optional = "" if needs_args(method.get("input_schema"), ignore) else "?"
            lines.append(
                f"---@field {method['name'].split('.', 1)[1]} "
                f"fun(args: {input_prefix}{base}{optional}): RexOut_{base}?, string?{doc(method.get('description'))}"
            )
        registry.reserve(class_name)
        registry.add(lines)

    session_api("RexSessionApi", "Session methods. `session_id` defaults to the current session; other IDs do not.",
                "RexSessionIn_", ("session_id",))
    session_api("RexServerSessionApi", "Session methods on another server. Nothing is filled in, so pass `session_id`.",
                "RexIn_", ())

    TypeMapper(registry, is_input=True).define(
        "RexTerminalOptions", terminal_options, intro=f"Options for a `{TERMINAL_FLAVOR}` block.")

    text = header("`rex api list`, `session.help` and `rex block types`", version) + "\n" + registry.render() + "\n"
    return text, len(methods), len(session_methods)


def build_actions(actions, version, reserved=()):
    registry = ClassRegistry(reserved)
    actions = sorted(actions, key=lambda a: a["name"])
    mapper = TypeMapper(registry, is_input=True)

    alias = ["---@alias RexAction"]
    alias += [f'---| "{a["name"]}"{doc(a.get("description") or a.get("title"))}' for a in actions]
    registry.add(alias)

    arg_classes = {}
    for action in actions:
        schema = action.get("args") or {}
        if schema.get("properties"):
            arg_classes[action["name"]] = f"RexArgs_{ident(action['name'])}"
            mapper.define(arg_classes[action["name"]], schema)

    def overloads(class_name, intro, head, fallback):
        lines = [f"---{intro}", f"---@class {class_name}"]
        for action in actions:
            name = action["name"]
            if name in arg_classes:
                optional = "" if needs_args(action.get("args")) else "?"
                lines.append(f'---@overload fun({head}action: "{name}", args: {arg_classes[name]}{optional})')
            else:
                lines.append(f'---@overload fun({head}action: "{name}")')
        # Any other name is a custom action defined with rex.action, so it must still type-check.
        lines.append(f"---@overload fun({head}{fallback})")
        registry.reserve(class_name)
        registry.add(lines)

    overloads("RexBind", "Bind a key, a sequence (`a>b`) or `mode/key` to an action or a Lua function.",
              "key: string, ", "action: string|fun(ctx: RexCtx, ev: table): boolean?, args: table?")
    overloads("RexQueue", "Ask the client to perform one of its own actions after the current action returns.",
              "", "action: string, args: table?")

    return header("`rex -C CLIENT actions`", version) + "\n" + registry.render() + "\n", len(actions)


def write_atomic(path, text):
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.")
    try:
        with os.fdopen(fd, "w") as f:
            f.write(text)
        os.chmod(tmp, 0o644)
        os.replace(tmp, path)
    except BaseException:
        pathlib.Path(tmp).unlink(missing_ok=True)
        raise


def generate(client):
    server = rex_call("server.version")
    if "rex_version" not in server or "api_revision" not in server:
        raise RexError("server.version returned no rex_version or api_revision")
    app = pick_app(rex_json("client", "ls").get("clients") or [], client)
    info = app["info"]
    version = (
        f"Rex server {server['rex_version']} (API revision {server['api_revision']}), "
        f"{info.get('name', 'Rex')} {info.get('version', '?')} ({info.get('platform', '?')})"
    )

    methods = rex_json("api", "list").get("methods") or []
    session_help = rex_call("session.help", os.environ.get("REX_BLOCK"))
    session_names = [m["name"] for m in session_help.get("methods") or [] if m.get("name", "").startswith("session.")]
    flavors = [f for c in rex_json("block", "types").get("creators") or [] for f in c.get("flavors") or []]
    terminal = next((f for f in flavors if f.get("flavor") == TERMINAL_FLAVOR), None)
    if terminal is None:
        raise RexError(f"the server reports no {TERMINAL_FLAVOR} block flavor")
    actions = [a for a in rex_json("-C", app["client_id"], "actions").get("actions") or [] if a.get("kind") == "client"]
    if not methods or not session_names or not actions:
        raise RexError("Rex reported no methods, session methods or actions")

    reserved = hand_written_names()
    methods_text, n_methods, n_session = build_methods(
        methods, session_names, terminal.get("options_schema"), version, reserved)
    actions_text, n_actions = build_actions(actions, version, reserved)
    write_atomic(LIBRARY / "methods.lua", methods_text)
    write_atomic(LIBRARY / "actions.lua", actions_text)
    return f"{version}: {n_methods} methods ({n_session} on rex.session), {n_actions} actions"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--client", help="Rex app to read actions from: its label, client ID or an ID prefix")
    opts = parser.parse_args()
    try:
        print(generate(opts.client))
    except RexError as e:
        sys.exit(f"generate.py: {e}")


if __name__ == "__main__":
    main()
