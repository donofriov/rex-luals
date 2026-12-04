---@meta
---@diagnostic disable: missing-fields
-- Rex Lua API: the functions Rex adds to the global `rex` table.
-- Written by hand against the Rex Lua API reference. Server methods and app actions
-- are generated into methods.lua and actions.lua by scripts/generate.py.


---@class RexCtx
---@field session_id string?
---@field block_id string?
---@field client_id string?
---@field origin string?
---@field server string?

---@class RexBinding
---@field key string
---@field mode string?
---@field action string?
---@field fn function?
---@field args table?
---@field source string

---@class RexActionSpec
---@field name string Lowercase letters, digits and underscores
---@field title string Shown in the command palette
---@field run fun(ctx: RexCtx, args: table): any
---@field description string?
---@field category string? Palette group, defaults to "Actions"
---@field keywords string?
---@field args table? Argument types (`string`, `integer?`, ...) or a JSON Schema
---@field repeats boolean? Run again while the key is held

---@class RexExecOpts
---@field cwd string?
---@field env table<string, string|false>?
---@field clear_env boolean?
---@field stdin string|boolean?
---@field timeout number?
---@field stdout boolean|fun(chunk: string)?
---@field stderr boolean|fun(chunk: string)?
---@field text boolean?
---@field detach boolean?

---@class RexExecResult
---@field code integer
---@field signal string?
---@field stdout string
---@field stderr string
---@field timed_out boolean
---@field ok boolean

---@class RexExecHandle
---@field pid integer
local RexExecHandle = {}
---@param seconds number?
---@return RexExecResult?, string?
function RexExecHandle:wait(seconds) end
---@param data string
---@return boolean?, string?
function RexExecHandle:write(data) end
function RexExecHandle:close_stdin() end
---@param signal string|integer?
function RexExecHandle:kill(signal) end
---@return boolean
function RexExecHandle:running() end

---@class RexTimer
local RexTimer = {}
function RexTimer:cancel() end
---@return boolean
function RexTimer:active() end

---@class RexBlockSpec
---@field flavor string e.g. "com.superlogical.terminal.shell"
---@field options RexTerminalOptions|table?
---@field label string?

---@class RexLayout

---@class RexUiItem
---@field id string
---@field title string?
---@field subtitle string?
---@field icon RexUiIcon?
---@field detail string?
---@field selected boolean?

---@alias RexUiIcon "document"|"folder"|"branch"|"terminal"|"code"|"server"|"database"|"package"|"globe"|"link"|"person"|"tag"|"clock"|"star"|"gear"|"plus"

---Why a prompt has no answer. `detail` is set only for "failed".
---@alias RexUiReason "cancelled"|"timeout"|"no_client"|"unsupported"|"busy"|"failed"

---@class RexUiSpec
---@field title string
---@field placeholder string?
---@field value string?
---@field confirm string?
---@field timeout number?
---@field items (string|RexUiItem)[]?
---@field multiple boolean?
---@field allow_other boolean? `pick` returns `{ text = "..." }` for typed text

---@class RexServer
---@field session RexServerSessionApi
---@field block RexServerBlockApi
---@field call fun(method: RexMethod|string, args: table?): table?, string?

---@class RexServerBlockApi
---@field call fun(creator: string, method: string, args: table?): table?, string? Call a block method; pass `block_id`, nothing is filled in

---@class RexBlockApi
---@field call fun(creator: string, method: string, args: table?): table?, string? Call a block method; block_id defaults to the current block

---@class Rex
rex = {}

---@type RexBind
rex.bind = nil

---Remove bindings for a key, optionally only those targeting `target`; or a whole mode; or one binding.
---@param key string|RexBinding|{ mode: string }
---@param target (RexAction|string|function)?
---@return integer
function rex.unbind(key, target) end

---@param name string
---@param options { exclusive: boolean? }?
function rex.mode(name, options) end

---@param filter { key: string?, mode: string?, action: string? }?
---@return RexBinding[]
function rex.bindings(filter) end

---@return { name: string, exclusive: boolean, source: string }[]
function rex.modes() end

---@param spec RexActionSpec
function rex.action(spec) end

---Run an action defined with `rex.action` and return its result, or nil and an error message.
---In a `rex do` script, a name the script doesn't define runs the server's config action of that name.
---@param name string
---@param args table?
---@return any, string?
function rex.invoke(name, args) end

rex.client = {}
---@type RexQueue
rex.client.queue = nil

---@type RexSessionApi
rex.session = {}

---@type RexBlockApi
rex.block = {}

---Call any server method by its full name.
---@param method RexMethod|string
---@param args table?
---@return table?, string?
function rex.call(method, args) end

rex.layout = {}
---@param spec RexBlockSpec
---@return RexLayout
function rex.layout.block(spec) end
---Side by side. `ratio` is the share given to `a`.
---@param ratio number
---@param a RexLayout
---@param b RexLayout
---@return RexLayout
function rex.layout.horizontal(ratio, a, b) end
---One above the other. `ratio` is the share given to `a`.
---@param ratio number
---@param a RexLayout
---@param b RexLayout
---@return RexLayout
function rex.layout.vertical(ratio, a, b) end

---Scripts (`rex do`) only.
---@param event string
---@param fn fun(ctx: RexCtx, ev: table)
function rex.on(event, fn) end
-- Script-only names are nil in init.lua, so a config that shares code with a script must check them first.

---Scripts only. Blocks until `event`; returns `ev, ctx`, or nil and "timeout".
---@type (fun(event: string, filter: (table|fun(ev: table, ctx: RexCtx): boolean|number)?, timeout: number?): table?, RexCtx|string?)?
rex.wait = nil
---Scripts only.
---@type (fun(seconds: number))?
rex.sleep = nil
---Scripts only.
---@type (fun(code: integer?))?
rex.stop = nil
---Scripts only.
---@type (fun(seconds: number, fn: fun(ctx: RexCtx)): RexTimer)?
rex.after = nil
---Scripts only.
---@type (fun(seconds: number, fn: fun(ctx: RexCtx)): RexTimer)?
rex.every = nil

---@param spec { label: string, endpoints: string[]?, endpoint: string?, id: string?, icon: string? }
function rex.host(spec) end
---@return string[]
function rex.servers() end
---@param label string
---@return RexServer
function rex.server(label) end

---@param key string Dotted setting name, e.g. "resume.trust.claude.dir"
---@param value boolean|number|string|table
function rex.set(key, value) end

---@class RexMatcher

---@class RexMatcherFactory: RexMatcher
---@overload fun(opts: { prefix: string? }?): RexMatcher

rex.match = {}
---@type RexMatcherFactory
rex.match.uuid = nil
---@type RexMatcherFactory
rex.match.id = nil
---@type RexMatcherFactory
rex.match.name = nil
---@type RexMatcher
rex.match.any = nil
---@param dir string Absolute, or starting with `~`
---@return RexMatcher
function rex.match.under(dir) end

---@class RexExec
---@overload fun(argv: string[], opts: RexExecOpts?): RexExecResult?, string?
---@field start fun(argv: string[], opts: RexExecOpts?): RexExecHandle?, string?

---Run a command and wait. `rex.exec.start` runs it without waiting.
---@type RexExec
rex.exec = {}

rex.json = {}
---@param value any
---@param opts { indent: boolean? }?
---@return string?, string?
function rex.json.encode(value, opts) end
---@param text string
---@return any, string?
function rex.json.decode(text) end

---@param level "debug"|"info"|"warn"|"error"
---@param message string
---@overload fun(message: string)
function rex.log(level, message) end

rex.ui = {}
---@param spec RexUiSpec
---@return string? text, RexUiReason? reason, string? detail
function rex.ui.input(spec) end
---The chosen item's `id`; a list of ids with `multiple`; `{ text = "..." }` for typed text with `allow_other`.
---Typed as `any` because LuaLS cannot narrow the return type by the spec's flags.
---@param spec RexUiSpec
---@return any choice, RexUiReason? reason, string? detail
function rex.ui.pick(spec) end

---Scripts only.
---@type table<string, string>?
rex.args = nil
---Scripts only.
---@type string?
rex.session_id = nil
---Scripts only.
---@type string?
rex.block_id = nil
