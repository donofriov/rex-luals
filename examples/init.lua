-- Open with this folder as the workspace to see completions and diagnostics from ../library.
rex.bind("ctrl+space>-", "pane.split", { direction = "down" })
rex.bind("ctrl+space>z", "pane.zoom")

local function shell(cwd)
  return rex.layout.block{ flavor = "com.superlogical.terminal.shell", options = { cwd = cwd } }
end

rex.action{
  name = "tab_editor_and_shell",
  title = "New Tab: Editor and Shell",
  run = function()
    local r, err = rex.session.new_window{
      layout = rex.layout.vertical(0.8, shell(os.getenv("HOME")), shell(os.getenv("HOME"))),
    }
    if not r then error(err) end
  end,
}
rex.bind("ctrl+space>e", "tab_editor_and_shell")

-- From the Rex custom UI reference: pick a directory, then open a tab there.
rex.action{
  name = "open_project",
  title = "Open Project",
  run = function()
    local dir = rex.ui.pick{
      title = "Open Project",
      items = {
        { id = "~/src/app", title = "app", subtitle = "~/src/app", icon = "folder" },
        { id = "~/src/site", title = "site", subtitle = "~/src/site", icon = "folder" },
      },
    }
    if dir == nil then return end
    rex.session.new_window{ layout = rex.layout.block{ flavor = "com.superlogical.terminal.shell", options = { cwd = dir } } }
  end,
}
