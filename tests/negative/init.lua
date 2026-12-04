-- Each `-- expect: CODE` line must report that diagnostic, and no other line may report one (tests/check-negative.sh).
rex.bind("a", "pane.split", { direction = "sideways" }) -- expect: assign-type-mismatch
rex.bind("b", "pane.split", { direction = "down" })
rex.bind("c", "my_custom_action")
rex.sesion.view{} -- expect: undefined-field
rex.session.new_split() -- expect: missing-parameter
local r = rex.session.view{}
print(r.revision) -- expect: need-check-nil
rex.ui.pick{ title = "x", items = { { id = "a", icon = "rocket" } } } -- expect: assign-type-mismatch
local view = rex.session.view{}
if view and view.windows then
  print(view.windows[1].nope) -- expect: undefined-field
  local layout = view.windows[1].layers and view.windows[1].layers[1].layout
  if layout and layout.split then
    local before = layout.split.before
    print(before.rect) -- expect: need-check-nil
  end
end
rex.session.new_split{ direction = "vertical" } -- expect: missing-fields
rex.session.focus_block{} -- expect: missing-fields
rex.session.focus_block{ block_id = "block:1" }
rex.client.queue("session.select", { session_id = "s" })
rex.set("resume.trust.claude.dir", rex.match.under("~/src"))
rex.exec{ "true" }
