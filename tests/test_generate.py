import pathlib
import sys
import tempfile
import unittest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent / "scripts"))
from generate import (  # noqa: E402
    ClassRegistry, RexError, TypeMapper, build_actions, build_methods, collect_anchors, doc, field_name,
    hand_written_names, needs_args, pick_app, write_atomic,
)


def mapper(anchors=None, is_input=False):
    return TypeMapper(ClassRegistry(), anchors, is_input)


class ScalarAndUnionTest(unittest.TestCase):
    def test_scalars(self):
        self.assertEqual(mapper().lua_type({"type": "string"}, "C"), ("string", False))
        self.assertEqual(mapper().lua_type({"type": "integer"}, "C"), ("integer", False))

    def test_nullable_type_list(self):
        self.assertEqual(mapper().lua_type({"type": ["null", "string"]}, "C"), ("string", True))

    def test_enum(self):
        self.assertEqual(mapper().lua_type({"enum": ["a", 1, True, {"x": 1}]}, "C"), ('"a"|1|true', False))
        self.assertEqual(mapper().lua_type({"enum": ["a", None]}, "C"), ('"a"', True))

    def test_enum_of_only_objects_falls_back_to_type(self):
        self.assertEqual(mapper().lua_type({"type": "string", "enum": [{"x": 1}]}, "C"), ("string", False))

    def test_array_of_union(self):
        schema = {"type": "array", "items": {"enum": ["a", "b"]}}
        self.assertEqual(mapper().lua_type(schema, "C"), ('("a"|"b")[]', False))

    def test_one_of(self):
        schema = {"oneOf": [{"type": "string"}, {"type": ["integer", "null"]}]}
        self.assertEqual(mapper().lua_type(schema, "C"), ("string|integer", True))
        self.assertEqual(mapper().lua_type({"anyOf": [{"type": "null"}, {"type": "number"}]}, "C"), ("number", True))

    def test_missing_type(self):
        self.assertEqual(mapper().lua_type({}, "C"), ("any", False))
        self.assertEqual(mapper().lua_type(None, "C"), ("any", False))


class ObjectTest(unittest.TestCase):
    def test_nested_object_defines_class(self):
        registry = ClassRegistry()
        schema = {
            "type": "object",
            "required": ["a"],
            "properties": {
                "a": {"type": "array", "items": {"type": "object", "properties": {"x": {"type": "integer"}}}},
                "end": {"type": "string", "description": "| a pipe"},
            },
        }
        self.assertEqual(TypeMapper(registry).lua_type(schema, "Root"), ("Root", False))
        out = registry.render()
        self.assertIn("---@class Root_a_item\n---@field x integer?", out)
        self.assertIn("---@field a Root_a_item[]\n", out)
        self.assertIn('---@field ["end"] string? # | a pipe', out)

    def test_object_without_properties(self):
        self.assertEqual(mapper().lua_type({"type": "object"}, "C"), ("table", False))
        schema = {"type": "object", "additionalProperties": {"type": "integer"}}
        self.assertEqual(mapper().lua_type(schema, "C"), ("table<string, integer>", False))

    def test_layout_is_opaque_only_in_inputs(self):
        schema = {"type": ["object", "null"], "properties": {"x": {"type": "string"}}}
        self.assertEqual(mapper(is_input=True).lua_type(schema, "C", "layout"), ("RexLayout", True))
        self.assertEqual(mapper().lua_type(schema, "C", "layout"), ("C", True))

    def test_duplicate_class_name_is_an_error(self):
        registry = ClassRegistry()
        registry.reserve("A")
        with self.assertRaises(RexError):
            registry.reserve("A")


class AnchorTest(unittest.TestCase):
    NODE = {
        "$anchor": "tree-node",
        "type": ["object", "null"],
        "properties": {"children": {"type": "array", "items": {"$ref": "#tree-node"}}},
    }

    def test_recursive_anchor_is_one_class(self):
        registry = ClassRegistry()
        root = {"type": "object", "properties": {"a": self.NODE, "b": {"$ref": "#tree-node"}}}
        TypeMapper(registry, collect_anchors(root)).define("Root", root)
        out = registry.render()
        self.assertEqual(out.count("---@class RexTreeNode\n"), 1)
        self.assertIn("---@field children RexTreeNode[]?", out)
        self.assertIn("---@field a RexTreeNode?", out)
        self.assertIn("---@field b RexTreeNode?", out)

    def test_unknown_ref_is_any(self):
        self.assertEqual(mapper().lua_type({"$ref": "#/$defs/x"}, "C"), ("any", False))

    def test_conflicting_anchor_is_an_error(self):
        registry = ClassRegistry()
        TypeMapper(registry).lua_type(self.NODE, "C")
        other = dict(self.NODE, description="different")
        with self.assertRaises(RexError):
            TypeMapper(registry).lua_type(other, "D")


class TextTest(unittest.TestCase):
    def test_field_names(self):
        self.assertEqual(field_name("ok_name"), "ok_name")
        self.assertEqual(field_name("end"), '["end"]')
        self.assertEqual(field_name("foo-bar"), '["foo-bar"]')

    def test_doc(self):
        self.assertEqual(doc("| starts with a pipe\n  and wraps"), " # | starts with a pipe and wraps")
        self.assertEqual(doc(None), "")


class PickAppTest(unittest.TestCase):
    def client(self, client_id, label, kind="app", state="connected"):
        return {"client_id": client_id, "connection_state": state, "info": {"kind": kind, "label": label}}

    def test_picks_the_only_connected_app(self):
        clients = [self.client("client:1", None, kind="cli"), self.client("client:2", "Mac"),
                   self.client("client:3", "Old", state="disconnected")]
        self.assertEqual(pick_app(clients, None)["client_id"], "client:2")

    def test_ambiguous_and_missing(self):
        clients = [self.client("client:1", "A"), self.client("client:2", "B")]
        with self.assertRaises(RexError):
            pick_app(clients, None)
        self.assertEqual(pick_app(clients, "B")["client_id"], "client:2")
        self.assertEqual(pick_app(clients, "client:1")["client_id"], "client:1")
        with self.assertRaises(RexError):
            pick_app(clients, "C")



class RequiredFieldTest(unittest.TestCase):
    SCHEMA = {"type": "object", "required": ["id"], "properties": {"id": {"type": ["string", "null"]}}}

    def test_required_nullable_input_is_required(self):
        registry = ClassRegistry()
        TypeMapper(registry, is_input=True).define("In", self.SCHEMA)
        self.assertIn("---@field id string\n", registry.render() + "\n")

    def test_required_nullable_output_is_optional(self):
        registry = ClassRegistry()
        TypeMapper(registry).define("Out", self.SCHEMA)
        self.assertIn("---@field id string?", registry.render())

    def test_needs_args(self):
        self.assertTrue(needs_args(self.SCHEMA))
        self.assertFalse(needs_args({"required": ["session_id"]}, ignore=("session_id",)))
        self.assertFalse(needs_args(None))


class ConstAndReservedTest(unittest.TestCase):
    def test_const(self):
        schema = {"anyOf": [{"type": ["string", "null"]}, {"const": False}]}
        self.assertEqual(mapper().lua_type(schema, "C"), ("string|false", True))

    def test_reserved_names_cannot_be_generated(self):
        with self.assertRaises(RexError):
            TypeMapper(ClassRegistry({"RexLayout"})).lua_type({"$anchor": "layout", "properties": {"a": {}}}, "C")

    def test_hand_written_names_are_found(self):
        self.assertTrue({"Rex", "RexLayout", "RexUiIcon"} <= hand_written_names())

    def test_anchor_gets_separate_input_class(self):
        registry = ClassRegistry()
        node = {"$anchor": "node", "properties": {"layout": {"type": "object"}}}
        self.assertEqual(TypeMapper(registry).lua_type(node, "C")[0], "RexNode")
        self.assertEqual(TypeMapper(registry, is_input=True).lua_type(node, "C")[0], "RexNodeIn")
        self.assertIn("---@class RexNodeIn\n---@field layout RexLayout?", registry.render())


class BuildTest(unittest.TestCase):
    METHOD = {"name": "session.thing", "input_schema": {"type": "object", "required": ["session_id"],
                                                        "properties": {"session_id": {"type": "string"}}}}
    EXTRA = [{"name": n} for n in ("session.attach", "session.detach", "session.help")]

    def test_session_method_takes_optional_args_when_only_session_id_is_required(self):
        text, _, n_session = build_methods([self.METHOD, *self.EXTRA], ["session.thing"], {}, "v")
        self.assertEqual(n_session, 4)
        self.assertIn("---@field thing fun(args: RexSessionIn_session_thing?)", text)
        self.assertIn("---@class RexSessionIn_session_thing: RexIn_session_thing\n---@field session_id string?", text)

    def test_missing_session_method_is_an_error(self):
        with self.assertRaises(RexError):
            build_methods([self.METHOD], ["session.thing"], {}, "v")

    def test_actions_overloads(self):
        actions = [{"name": "pane.zoom"},
                   {"name": "pane.split", "args": {"type": "object", "required": ["direction"],
                                                   "properties": {"direction": {"enum": ["right", "down"]}}}}]
        text, count = build_actions(actions, "v")
        self.assertEqual(count, 2)
        self.assertIn('---@overload fun(key: string, action: "pane.split", args: RexArgs_pane_split)', text)
        self.assertIn('---@overload fun(key: string, action: "pane.zoom")', text)
        self.assertIn('---@field direction "right"|"down"', text)


class WriteAtomicTest(unittest.TestCase):
    def test_writes_readable_file(self):
        with tempfile.TemporaryDirectory() as d:
            path = pathlib.Path(d) / "out.lua"
            write_atomic(path, "x")
            write_atomic(path, "y")
            self.assertEqual(path.read_text(), "y")
            self.assertEqual(path.stat().st_mode & 0o777, 0o644)
            self.assertEqual(sorted(p.name for p in pathlib.Path(d).iterdir()), ["out.lua"])


if __name__ == "__main__":
    unittest.main()
