# rex-luals

Type definitions for the Lua config API of [Rex](https://www.superlogical.com/rex), so lua-language-server can complete and check your `~/.config/rex/init.lua`.

With these installed, the editor knows the `rex` global and every function on it. It completes action names and their arguments inside `rex.bind` and `rex.client.queue`, server methods inside `rex.call`, and the arguments and results of each `rex.session.*` call, down to nested fields such as `view.windows[1].layers[1].layout.split`. It also flags mistakes: `rex.bind("x", "pane.split", { direction = "sideways" })`, a misspelled `rex.sesion`, a `rex.session.new_split()` missing its required arguments, or a result used without a nil check. Custom action names from your own `rex.action` calls are still accepted.

This is a community project. It is not made or endorsed by Superlogical.

## Install

### Neovim with lazydev.nvim

```lua
{ "donofriov/rex-luals", lazy = true },
{
  "folke/lazydev.nvim",
  ft = "lua",
  opts = {
    library = {
      { path = "rex-luals/library", words = { "rex%." } },
    },
  },
},
```

lazydev sets the runtime to LuaJIT and adds the Neovim runtime, so `vim.*` also completes in the Rex config. Use a `.luarc.json` instead if you want the checker to treat it as plain Lua 5.1.

### Any editor, with a `.luarc.json`

Clone the repo and add a `.luarc.json` next to your `init.lua`:

```json
{
  "runtime.version": "Lua 5.1",
  "workspace.library": ["/path/to/rex-luals/library"]
}
```

Rex runs Lua 5.1, so setting the runtime version keeps the checker from suggesting newer syntax.

## What's in the library

`library/rex.lua` covers the functions Rex adds to the `rex` table: key bindings, actions, layouts, `rex.exec`, timers, JSON, logging, settings, hosts and prompts. It is written by hand against the [Rex Lua API reference](https://www.superlogical.com/rex/docs/reference/lua).

Names that exist only in `rex do` scripts, such as `rex.sleep`, `rex.after` and `rex.session_id`, are typed as possibly nil, because they are nil in `init.lua`.

`library/methods.lua` and `library/actions.lua` are generated from a running Rex. Server methods come from `rex api list`, the `rex.session` functions from `session.help`, terminal options from `rex block types`, and app actions from `rex -C CLIENT actions`. The header of each file records the Rex server and app versions it was generated against. Actions come from the app, so a newer or older Rex app may have a few more or fewer.

## Regenerating

With Rex.app open, run this from a Rex terminal:

```sh
python3 scripts/generate.py
```

The generator needs Python 3 and the `rex` CLI on your `PATH`, and never starts a Rex server. If several Rex apps are connected, pick one with `--client LABEL` from `rex client ls`. It writes both files only after everything it reads has succeeded.

Then run the checks CI runs, with `lua-language-server` and `jq` on your `PATH`:

```sh
lua-language-server --check "$PWD/library" --checklevel=Hint && lua-language-server --check "$PWD/examples" --checklevel=Hint
tests/check-negative.sh
python3 -m unittest discover -s tests -p 'test_*.py'
```

`tests/negative/init.lua` holds deliberate mistakes, each marked with the diagnostic it must produce, so CI fails if the definitions stop catching them or start flagging correct code.

## License

MIT
