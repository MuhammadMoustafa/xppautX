# xppautX protocol

A key typed on the page is resolved there, through the keymap, and sent as the registry command it
completes; a client that has no keymap of its own sends the command (`hello.keymap` has the keys). There is no
`key` command, no menu and no one-letter shortcut layer in the core: every operation is a registry command, and
`hello.commands` is the one list of them. Every command ends with exactly one `done`, and every event has a
dotted name, `resource.event` ("Events (server to client)"). The format version of the protocol and of every
file of ours is one number, 4 (format_version.h; "Our files: all or nothing").

`xppautX --check model.ode` (or `.odex`) is a separate one-shot command,
not a server event stream: it prints the one JSON report documented in
[Checking a .ode](odex.md#checking-a-ode) (W75, #123). In normal model
opening, conversion findings use the existing log route (stderr, relayed
to the page's `session.log` event), with their place, severity and id in the text. No event fields
are added.

`xppautX --server file.ode [xppaut options]` loads the model the way `xppaut`
does and then talks line-delimited JSON: one object per line, UTF-8, on
stdin (commands, `"cmd"`) and stdout (events, `"ev"`). stderr carries the
core's own log output. The implementation is `core/ui_json.cpp` and the
`core/json_*.cpp` files it is split into (`core/ui_json_internal.h`);
`tools/servercheck.py` is a working client, the browser page (`web2/`,
served by `xppautX` itself) a full one. This is protocol 4 (W118: what core
and page both know comes in `hello` and the events, below; the page checks
the number and shows a mismatch as an error, since core and page ship
together).

The core is single-threaded. A command runs to completion, then the server
sends `session.state` and its one `done`. While a command runs the server can stop and
**ask** the client something (a choice, a prompt, a mouse click); it waits for
the matching `answer`, answers `session.get_state`, `data.page`, `session.quit` with `save` false and the player's controls at
once, and keeps any other command for after the one that asked. See
"Commands during a command" for what reaches a running computation, and
"Action kinds" for which commands those are.

## Typed command registry (W353, stage 1)

The core registry owns `help`, window and annotation management, equilibria, nullclines and direction fields. Every graph and
autoX view has a unique, case-sensitive name. The first graph is `main`: pinned first, it never closes. Defaults are `main`,
`graph_1`, ... and `diagram_1`, ...; user names, including spaces, are
shown and referenced exactly as written. Names are nonempty, have no
leading or trailing space or control character, and take at most 1024
UTF-8 bytes. A closed name may be reused. An unknown name is an error.

`hello.commands` includes the registry's argument types and required flags (and, for each argument, its `description` where the row has one: the help under its
field in a form; and `option`, the key of the option row that sets it), each command's `action` (the text of its form's footer button, named for what it does: the
row's own, else "Apply" for an option and the label for the rest, never Run or OK),
choice values, kind, category, menu and XPPAUT reference paths, descriptions,
result fields and events. Each registry row has `completion: "done"`.
`help` returns the complete registry in `result.commands`; `help window.rename`
returns that command. JSON and server text use the same core validator:

```text
window.new --name "phase plane" --id "create phase plane"
window.rename --window "phase plane" --name "Phase plane"
window.select --window "Phase plane"
window.set_redraw_mode --mode manual
window.set_simultaneous_plot --enabled true
window.hide --window "Phase plane"
window.show --window "Phase plane"
window.list
window.close --window "Phase plane"
```

Text and window names, including the client `id`, are always double-quoted
with JSON string escapes. Choices are bare words and booleans are `true`
or `false`. Positional arguments are refused except `help NAME`.
JSON remains the only form for bound calls and recordings. A client `id`
has one type: text, at most 1024 bytes; numbers, booleans and null are errors.
Prompt-answer ids remain the existing integers on non-registry commands.
Requests take at most 16384 bytes. Unknown, repeated, missing or invalid
arguments are errors with the original command/recording place; nothing
runs. Optional `window` is the session's selected window. Optional `name`
on create chooses the next graph default; help's omitted filter lists all
commands. Window creation copies the active graph. The main graph cannot
be destroyed. autoX views are also selected, renamed and destroyed through the
registry; autoX's existing new-view operation assigns the next diagram name.

Registry commands emit their declared data in exactly one terminal event:
`{"ev":"done","id":"create phase plane","status":"ok","result":{"window":"phase plane"}}`.
An error has `status: "error"` and the shared `error`, `file`, `line`, `col`,
`source`, `field` fields, without a second message event. A stopped request
has `status: "stopped"`. Invalid or unreadable ids are not echoed. A line that
names no registry command (the protocol's own `set`, `file` and `answer`, or no command at all) ends with a `done`
too: `status` `ok` with `{}`, or `error` with the line's place.

`window.hide` and `window.show` keep a window and everything in it (a graph's curves, zoom, texts, arrows, markers; a diagram view's axes and
zoom); the main graph is always shown, so `window.hide` on it is refused. `window.move` puts a graph or an autoX view at a place
among the windows of its kind, the order of the page's tabs, counted from 0 (`window.move --window "graph_2" --position 1`);
`window.move_earlier` and `window.move_later` move the selected window (they take no argument, so a key can run them:
Ctrl+Shift+PageUp and Ctrl+Shift+PageDown, as VS Code moves an editor; the page's Move left and Move right select the tab and send them), one place within its own strip, past the tab of its kind and group beside it (in a split view the other group's tabs are not
passed); at either end of the strip, or on the main graph, the window stays where it is, as in VS Code. The main graph is 0 and stays: `window.move` of it, or of a graph to 0, is an error, and so is a place past the last, an unknown window, or a data table, animation or array plot; a graph and an
autoX view do not trade places. All or nothing: an error, with its place, changes nothing. The order is the core's: `plots`'
`windows`, `window.list` and the diagram's `views` follow it, and a session file keeps it (its `windows` list and autoX's `views`
in order) and restores it. `window.list` gives every open window as `{name, kind, shown}` (a graph or an autoX view also `group`: `first` or
`second`) and the split, `{direction, share, shown}`, and the same two are the `window.list` event. They hold for every kind: graphs and
autoX views, and the data table, animation and array plot, whose names are
fixed, `data`, `animation` and `array_plot_1`, and reserved (no graph or
view takes them, and `window.rename` and `window.select` refuse them).
The split view (W720): the main area holds the graphs and autoX views in one group or two, side by side or one above the other. The first
group holds the main graph, always; `window.split --window "graph_2" --direction right` (or `down`) puts a graph or an autoX view in the
second group, makes the split go that way (on an existing split too: it changes the direction) and selects the window, and
`window.join --window "graph_2"` puts it back in the first group; the split ends with the last window of the second group, as it does when
that window is closed. Within a group the tabs keep the order above. The main graph cannot be split ("The main graph stays in the first
group"), nor can a data table, animation or array plot, and joining a window already in the first group is an error. `window.set_split_share
--share 0.3` sets the first group's share of the area, from 0.2 to 0.8 (neither group goes below a fifth), while there is a split. All or
nothing, as above. The state is `split` in `window.list` (the result and the event): `direction` (`none`, `right` or `down`), `share` (0.5 when a
split starts), `shown`, each group's shown window (the selected window is its group's; the other group shows what it showed), and `selected`, the
selected window (the focused group's shown one); each
graph's and autoX view's `group` is in `windows`. A session file keeps the groups (a `group` of each window and view, `first` or `second`) and
the `split`, `split_share`, `shown_first` and `shown_second` (each group's shown window, or "" for none) of its windows; a recording keeps the commands. During a run both groups' shown graphs get the rows as they are
stored (`plot.series` appends), not only the active one.

`window.close` deletes a window and what it holds (it no longer doubles as
autoX's hide): the main graph and the data table cannot be destroyed;
destroying an autoX view keeps the diagram, which a new view shows again;
destroying a graph that holds texts, arrows, markers or frozen curves
asks first (a `choice` ask, answered by the page, a `--server` client or the
terminal), or takes `confirm` `true` instead. A question about the diagram
(a grab, a zoom box, a scroll) shows its hidden views. A session file keeps
the hidden graphs, views and the data table; the animation and the array
plot are not part of a session file.

The old Makewindow menu and keys and the `click` command are removed.
`window.new`, `window.rename`, `window.select`, `window.hide`,
`window.show`, `window.close`, `window.list`, `window.move`, `window.move_earlier`, `window.move_later`, `window.close_extra`, `window.send_to_bottom`, `window.set_redraw_mode` and
`window.set_simultaneous_plot` are their sole command forms. Legacy resource
commands that target a graph (`window.set_display`, annotation operations, and set
operations) take `window` as a name; numeric `win` input is refused.
Small plot events and prompts retain their event/field spellings (`win`),
with name values. autoX diagram `view`, autoxview `active`, and autoX's axes
`view` are names too; `diagram` `views` supplies ordered `names`. Internal
slot numbers and point labels remain implementation details and data (a frozen curve's `slot` is the one the protocol gives, in `marks`).

### Argument types (W530)

Every registry argument has one type, validated once in the core before the
command runs (a failure names the argument and why, and nothing runs); a
handler receives the typed values, never the line. `hello` and `help` give
each argument's `type`, `required`, `max_length` and `choices`, and, where
the type has them: `min` / `max` (a constant) or `min_of` / `max_of` (the
name of a session quantity, such as a run's end time, read when the command
is checked), `names` (`parameter`, `variable`, `either`, `any`), `element`
and `max_items` (a list or map). A command with groups has `groups`: a list
of `{"rule", "arguments"}` objects.

| Type | JSON value | Checked |
|---|---|---|
| `integer` | a whole number | at most 15 digits, within `min` / `max` |
| `real` | a number | finite (no NaN, no infinity, nothing beyond double range), within `min` / `max` |
| `boolean` | `true` or `false` | |
| `choice` | text | one of `choices` |
| `text` | text | at most `max_length` bytes |
| `expression` | text | compiled against the open model; refused with the compiler's message |
| `name` | text | a name the model defines, of the kind `names`, in any case |
| `file` | text | a base name in the model's folder (the `/files` rules: no separators, no leading dot, no links) |
| `path` | text | not empty; accepted only from `--server`'s own input, refused from the page, HTTP, a recording and `--silent` |
| `color` | text | a CSS color name, `"#rrggbb"`, `"#rrggbbaa"` or `"foreground"` |
| `list` | array of single values | each an `element`, at most `max_items` |
| `map` | object of single values | each key a `name` of kind `names` (any case, once), each value an `element`, at most `max_items` |
| `window`, `new_name` | text | an open window; a name a window may take |

Lists and maps hold single values: no list or map inside another. A
recording's shape check cannot know the model or the session, so it skips
what needs them (a window, a name, an expression, a session-quantity bound);
the command checks them again when it plays.

A refused command changes nothing: all arguments and the values they lead to are checked before options, values, windows or files change (W534, #599). A refusal before computation adds no recording step and keeps its pending note; a computation that has begun reports and records its own stop.

Argument groups, declared by a command: `exactly_one` of the named arguments,
`at_most_one`, or `together` (all or none). A grouped argument is optional by
itself.

In server text each type is written as its value is in JSON, with no commas:
numbers, `true` and `false` and choices are bare words; every kind of text
(and a map's keys) is double-quoted; a list is its items between `[` and `]`
and a map is `"key" value` pairs between `{` and `}`, items separated by blanks
(the command names here only illustrate the forms):

```text
autox.run --label 3 --threads 2 --ratio 0.5 --dry true
initial_conditions.set --values {"x" 1.5 "y" -2} --note "start"
plot.add --curves ["x" "y"] --color "#ff0000" --formula "x + y"
```

The following section is generated from `hello.commands` by
`uv run --locked python tools/servercheck.py --only registry --update-registry-docs`.
The ordinary servercheck verifies it without writing.

Equilibria, nullclines and direction fields use the registry below (W522, #586). Their old key/menu
routes and `equilibrium`/`direction_field.field` write forms are unknown. `equilibrium.guess` takes the two plotted
variable names and their data coordinates, with an optional named graph. Search bounds are a map
of variable names to exactly two finite real numbers, lower then upper; missing variables keep
the current search bounds. Optional options keep the session's current values.
`nullcline.export` writes the current pair as segment rows (`nullcline`, `x1`, `y1`, `x2`, `y2`),
in the requested data format, or the filename extension's format. It creates no frozen side files.
With `equilibrium.export` and `shoot: true`, stored manifolds are also written as
`<file-stem>-eigenN-stable.dat` or `<file-stem>-eigenN-unstable.dat`, without filename prompts. Each branch starts at the export's own clock and is written whole, whatever `store_from` says; the session's time is left as it was (W533).
The three analysis exports take the `replace` field of "Saving data" like every command: `1` replaces an
existing output, `-1` declines it, and left out (or `0`) asks the common overwrite question. They return a placed error
if the output could not be written.

<!-- registry:start -->
| Command | Arguments | Kind / category | Menu | Result | Events | Description |
|---|---|---|---|---|---|---|
| `keymap.get` | none | `c` / panels | Get keymap | `bindings`: `map[text, list[text]]`, `pinned`: `list[text]`, `steps`: `map[text, list[text]]` | `keymap.changed`, `done` | The user's keymap: the keys of the commands they changed, and the pins (their names in order, and their steps by name). |
| `keymap.set` | `bindings`: optional map [of list[text], at most 256], `pinned`: optional list [of text, at most 256], `steps`: optional map [of list[text], at most 256] | `c` / panels | Set keymap | `saved`: `boolean` | `keymap.changed`, `session.state`, `done` | Replace the bindings or the pins given (what is left out stays): `pinned` the pins' names in order, `steps` each pin's steps by name, a name only `steps` has added at the end; the keymap is checked whole, then written. |
| `keymap.check_step` | `step`: required text (max 16384 bytes) | `c` / panels | Check a pin's step | `run`: `map` | `done` | Check a command value as a pin's step (the one reader of command_def.h's read_value) and answer the command that runs it; nothing is written. |
| `keymap.reset` | none | `c` / panels | Reset keymap | `reset`: `boolean` | `keymap.changed`, `session.state`, `done` | Remove the user's keymap: every command has its default keys. |
| `session.open_model` | `file`: optional path (max 1024 bytes), `example`: optional text (max 1024 bytes), `recent`: optional integer [at least 0]; at most one of `file`, `example`, `recent` | `d` / files | File/Open model | `model`: `text`, `variables`: `list[name]`, `parameters`: `list[name]` | `hello`, `session.state`, `done` | Open a model: a model file, a bundled example by its name, or one of the recent models. Asks first whether to save this session. |
| `session.reload_model` | none | `d` / files | File/Reload model | `reloaded`: `boolean` | `hello`, `session.state`, `done` | Load the model's file again; the parameters, initial data, numerics and autoX options keep their values by name. |
| `session.open` | `file`: required file (max 1024 bytes) | `d` / files | File/Open session | `file`: `file`, `loaded`: `boolean` | `hello`, `session.state`, `done` | Open a session file (.snapx): its model, then everything as it was saved. |
| `session.save` | `data`: optional boolean | `d` / files | File/Save session | `file`: `file`, `saved`: `boolean` | `session.saved`, `session.state`, `done` | Save the session to the file it was last saved to or opened from; data false leaves the data table out. |
| `session.save_as` | `file`: required file (max 1024 bytes), `data`: optional boolean | `d` / files | File/Save session as | `file`: `file`, `saved`: `boolean` | `session.saved`, `session.state`, `done` | Save the session to a file of the model's folder (.snapx added). |
| `session.save_copy` | `file`: required file (max 1024 bytes), `data`: optional boolean | `d` / files | File/Save a copy | `file`: `file`, `copied`: `boolean` | `done` | Save a copy of the session, leaving the file it is saved to as it was. |
| `session.export_info` | `file`: required file (max 1024 bytes) | `d` / files | File/Export/Simulation information | `file`: `file`, `written`: `boolean` | `done` | Write the equations, numerics, initial conditions and parameters to a file. |
| `model.export` | `language`: required choice (python, python_numpy, python_numba), `file`: optional file (max 1024 bytes) | `d` / files | File/Export/Model as | `file`: `file` | `done` | Write the model, with the values it has now (parameters, initial data, the integration options), as a program in a language that runs with no xppautX and writes the rows of a run to a CSV file beside itself (python: the standard library; python_numpy: numpy arrays, an array line of the model one slice; python_numba: python's statements compiled by numba); left out, file is asked for (the result's file is empty when that question was cancelled). A model the language cannot say (tables, delays, events, Markov variables, networks, ...) is refused, naming what and its line. |
| `session.file_exists` | `file`: required file (max 1024 bytes) | `v` / files | File exists | `file`: `file`, `exists`: `boolean` | `done` | Whether a file is there now: a base name of the model's folder, or a full path in the folder a file dialog granted; the page asks before it writes several files. |
| `session.import_xppaut_state` | `file`: required file (max 1024 bytes) | `s` / files | File/Sets/Import XPPAUT session state | `file`: `file`, `applied`: `boolean`, `changes`: `list[text]` | `session.state`, `done` | Apply a whole set file XPPAUT wrote (its parameters, initial conditions, numerics, delays, boundary conditions, active graph and run position), all or nothing; the result names what it changed. Nothing is written beside it. |
| `session.quit` | `save`: optional boolean, `download`: optional boolean | `c` / files | File/Quit | `file`: `file`, `quitting`: `boolean` | `done` | Quit: save true saves the session (and a recording in progress) first, false quits at once, and left out asks. download (a browser page) makes the saved session a download the page fetches, and the quit then waits for the page's own quit. |
| `session.get_source` | none | `v` / files | Windows/Model source | `source`: `text`, `equations`: `list[text]` | `session.source`, `session.equations`, `done` | The model's source, its active comments and its equations. |
| `session.get_state` | none | `v` / files | Get session state | `state`: `the state event's members` | `session.state`, `done` | The session's state: sliders, parameters, initial conditions, the view, the saved session and the recording. |
| `initial_conditions.set` | `values`: required map [of variable, of real, at most 256] | `s` / run | Run/Initial conditions/Set | `applied`: `map[name, real]` | `session.state`, `done` | Set the initial values of some states; the others keep theirs. |
| `initial_conditions.set_by_formula` | `variable`: required text (max 1024 bytes), `formula`: required text (max 16384 bytes) | `s` / run | Run/Initial conditions/Set by formula | `variable`: `text`, `formula`: `text` | `session.state`, `done` | Set a state's initial value to a formula, or an array range u[1..5] to a formula reading [j] as the element's number. |
| `initial_conditions.set_by_array_formula` | `name`: required name (max 1024 bytes) [of variable], `size`: required integer [at least 1], `formula`: required expression (max 16384 bytes) | `s` / run | Run/Initial conditions/Set by array formula | `name`: `name`, `size`: `integer` | `session.state`, `done` | Set size states from a state on to a formula of t, the element's offset from the first. |
| `initial_conditions.import` | `file`: required file (max 1024 bytes) | `s` / run | Run/Initial conditions/Import | `file`: `file`, `applied`: `map[name, real]` | `session.state`, `done` | Read the initial values from a file of the model's folder, one number per differential equation. |
| `initial_conditions.set_from_data_row` | `row`: required integer [at least 0] | `s` / run | Run/Initial conditions/Set from data row | `row`: `integer`, `values`: `map[name, real]` | `session.state`, `done` | Make a row of the stored data (the first is 0) the initial values. |
| `run.from_point` | `coordinates`: required map [of variable, of real, at most 256], `window`: optional window (max 1024 bytes) | `x` / run | Run/Initial conditions/Run from a point | `applied`: `map[name, real]` | `job.computing`, `job.progress`, `plot.series`, `job.stopped`, `session.state`, `done` | Run from a point of a graph: the two states it plots take the coordinates, the others their initial values. |
| `run.from_every_point` | `x`: required list [of real, at most 256], `y`: required list [of real, at most 256], `window`: optional window (max 1024 bytes) | `x` / run | Run/Initial conditions/Run from every point | `trajectories_run`: `integer` | `job.computing`, `job.progress`, `plot.series`, `job.stopped`, `session.state`, `done` | Run from each point of a graph in turn, x and y the coordinates of the two states it plots; the runs add up on the graph. |
| `recording.start` | none | `d` / panels | File/Recording/Start | `recording`: `boolean` | `session.state`, `done` | Start recording the session's steps, from the session as it is now. |
| `recording.stop` | `file`: optional file (max 1024 bytes) | `d` / panels | File/Recording/Stop | `file`: `file`, `steps_recorded`: `integer` | `session.state`, `done` | Stop recording and save the recording (.recx added); left out, the file is asked for. |
| `recording.open` | `file`: required path (max 1024 bytes), `play`: optional boolean | `d` / panels | File/Recording/Open | `file`: `file`, `total_steps`: `integer` | `recording.player`, `session.state`, `done` | Open a recording (.recx) in the player: its model is loaded and its steps are ready; play says whether it starts playing at once (left out: it does not). |
| `recording.play` | none | `c` / panels | Play | `playing`: `boolean` | `done` | Play the open recording from where it is. |
| `recording.pause` | none | `c` / panels | Pause | `paused`: `boolean` | `done` | Pause the playing recording. |
| `recording.step` | none | `c` / panels | Step | `step_index`: `integer` | `done` | Play the next step of the open recording. |
| `recording.seek` | `step`: required integer [at least 0], `play`: optional boolean | `d` / panels | Seek | `step`: `integer` | `recording.player`, `session.state`, `done` | Jump to a step: the steps before it run at once, then the recording plays when play is true (left out: when the step is not the first). |
| `recording.close` | none | `d` / panels | Close recording | `closed`: `boolean` | `session.state`, `done` | Leave the player; the model stays. |
| `recording.set_step_note` | `step`: required integer [at least 0], `note`: required text (max 4096 bytes) | `d` / panels | Set step note | `step`: `integer` | `recording.player`, `session.state`, `done` | Write a note into a step of the open recording's file. |
| `recording.add_note` | `note`: required text (max 4096 bytes) | `c` / panels | Add note | `note_added`: `boolean` | `done` | Put a note on the next recorded step. |
| `recording.set_speed` | `speed`: required real [at least 0.25, at most 8] | `c` / panels | Set speed | `speed`: `real` | `done` | Set the speed the recording's paces are divided by, within the player's speed limits. |
| `equilibrium.find` | none | `x` / analysis | Analysis/Equilibria/Find | `converged`: `boolean`, `equilibrium`: `map[name, real]`, `eigenvalues`: `list[map[string, real]]`, `stability`: `choice` | `equilibrium.found`, `plot.marks`, `plot.series`, `session.state`, `done` | Find an equilibrium from the current initial conditions. |
| `equilibrium.guess` | `coordinates`: required map [of variable, of real, at most 256], `window`: optional window (max 1024 bytes) | `x` / analysis | Analysis/Equilibria/From a guess | `converged`: `boolean`, `equilibrium`: `map[name, real]`, `eigenvalues`: `list[map[string, real]]`, `stability`: `choice` | `equilibrium.found`, `plot.marks`, `plot.series`, `session.state`, `done` | Find an equilibrium from a guess in plot coordinates. |
| `equilibrium.range` | `parameter`: required name (max 16384 bytes) [of parameter], `start`: required real, `end`: required real, `steps`: required integer [at least 1, at most 2147483646], `shoot`: optional boolean, `stability_column`: optional integer [at least 0, at most the session's columns], `movie`: optional boolean, `monte_carlo`: optional boolean | `x` / analysis | Analysis/Equilibria/Over a range | `points_found`: `integer` | `equilibrium.found`, `plot.marks`, `plot.series`, `session.state`, `done` | Find equilibria over a parameter range. |
| `equilibrium.search` | `append`: optional boolean, `guesses`: required integer [at least 1, at most 2147483647], `tolerance`: required real [at least 5e-324], `shoot`: optional boolean, `bounds`: required map [of variable, of list[real, 2], at most 256] | `x` / analysis | Analysis/Equilibria/Monte Carlo search | `found`: `integer`, `equilibria`: `list[map[name, real]]` | `equilibrium.found`, `plot.marks`, `plot.series`, `session.state`, `done` | Search for equilibria within variable bounds. |
| `initial_conditions.set_from_equilibrium` | none | `s` / analysis | Analysis/Equilibria/Set as initial conditions | `applied`: `map[name, real]` | `equilibrium.found`, `plot.marks`, `plot.series`, `session.state`, `done` | Import the last equilibrium as initial conditions. |
| `equilibrium.export` | `file`: required file (max 1024 bytes), `shoot`: optional boolean | `d` / analysis | Analysis/Equilibria/Export | `file`: `file`, `written`: `boolean` | `done` | Write the equilibrium and its eigenvalues. |
| `equilibrium.configure` | `newton.max_iterations`: optional integer [at least 1, at most 2147483647], `newton.tolerance`: optional real, `newton.jacobian_step`: optional real, `newton.search_limit`: optional real, `print_eigenvalues`: optional boolean, `draw_invariant_sets`: optional boolean, `draw_strong_sets`: optional boolean | `s` / analysis | Analysis/Equilibria/Options | `options`: `map[string, real]`, `print_eigenvalues`: `boolean`, `draw_invariant_sets`: `boolean`, `draw_strong_sets`: `boolean` | `equilibrium.found`, `plot.marks`, `plot.series`, `session.state`, `done` | Configure the equilibrium search: Newton's method and what a found point prints and draws. |
| `nullcline.compute` | none | `x` / analysis | Analysis/Nullclines/Compute | `curves_computed`: `integer` | `nullcline.curves`, `session.state`, `done` | Compute the phase plane's nullclines. |
| `nullcline.redraw` | none | `v` / analysis | Analysis/Nullclines/Redraw | `drawn`: `boolean` | `nullcline.curves`, `session.state`, `done` | Draw stored nullclines again. |
| `nullcline.set_redraw_mode` | `enabled`: required boolean | `v` / analysis | Analysis/Nullclines/Redraw mode | `auto_redraw`: `boolean` | `nullcline.curves`, `session.state`, `done` | Set automatic nullcline redrawing. |
| `nullcline.set_mesh` | `mesh`: required integer [at least 1, at most 4096] | `s` / analysis | Analysis/Nullclines/Mesh | `nullcline_mesh`: `integer` | `nullcline.curves`, `session.state`, `done` | Set the nullcline mesh. |
| `nullcline.export` | `file`: required file (max 1024 bytes), `format`: optional choice (dat, csv, csv.gz, npz) | `d` / analysis | Analysis/Nullclines/Export | `file`: `file`, `points_written`: `integer` | `done` | Write the current nullcline segments. |
| `nullcline.freeze` | none | `v` / analysis | Analysis/Nullclines/Freeze/Freeze nullclines | `frozen_curves_count`: `integer` | `nullcline.curves`, `session.state`, `done` | Freeze the current nullclines. |
| `nullcline.delete_frozen` | none | `v` / analysis | Analysis/Nullclines/Freeze/Delete | `cleared`: `boolean` | `nullcline.curves`, `session.state`, `done` | Clear frozen nullclines. |
| `nullcline.range_freeze` | `parameter`: required name (max 16384 bytes) [of parameter], `start`: required real, `end`: required real, `steps`: required integer [at least 1, at most 9999] | `x` / analysis | Analysis/Nullclines/Freeze/Freeze over a range | `steps_frozen`: `integer` | `nullcline.curves`, `session.state`, `done` | Freeze nullclines over a parameter range. |
| `nullcline.animate` | `delay_ms`: optional integer [at least 0, at most 2147483647] | `v` / analysis | Analysis/Nullclines/Freeze/Animate | `animated`: `boolean` | `done` | Replay frozen nullclines. |
| `annotation.delete_all` | `window`: optional window (max 1024 bytes) | `v` / plot | Plot/Delete all annotations | `cleared`: `boolean` | `plot.marks`, `session.state`, `done` | Delete every annotation of a graph. |
| `annotation.add_text` | `window`: optional window (max 1024 bytes), `text`: required text (max 1000 bytes), `x`: required real, `y`: required real, `text_size`: optional integer [at least 0, at most 4], `style`: optional choice (normal, bold, italic, bold_italic), `color`: optional color (max 1024 bytes) | `v` / plot | Add text | `id`: `integer` | `plot.marks`, `session.state`, `done` | Add a text at a point of a graph. |
| `annotation.add_arrow` | `window`: optional window (max 1024 bytes), `tip_x`: required real, `tip_y`: required real, `tail_x`: required real, `tail_y`: required real, `size`: optional real [at least 0], `color`: optional color (max 1024 bytes) | `v` / plot | Add arrow | `id`: `integer` | `plot.marks`, `session.state`, `done` | Add an arrow head at the tip of a line. |
| `annotation.add_pointer` | `window`: optional window (max 1024 bytes), `tip_x`: required real, `tip_y`: required real, `tail_x`: required real, `tail_y`: required real, `size`: optional real [at least 0], `color`: optional color (max 1024 bytes) | `v` / plot | Add pointer | `id`: `integer` | `plot.marks`, `session.state`, `done` | Add a pointer: a head and a shaft. |
| `annotation.add_marker` | `window`: optional window (max 1024 bytes), `shape`: required choice (box, diamond, triangle, plus, cross, circle), `x`: required real, `y`: required real, `size`: optional real [at least 0], `color`: optional color (max 1024 bytes) | `v` / plot | Add marker | `id`: `integer` | `plot.marks`, `session.state`, `done` | Add a marker at a point of a graph. |
| `annotation.edit` | `annotation_id`: required integer [at least 0, at most 2147483646], `text`: optional text (max 1000 bytes), `shape`: optional choice (box, diamond, triangle, plus, cross, circle), `size`: optional real [at least 0], `text_size`: optional integer [at least 0, at most 4], `style`: optional choice (normal, bold, italic, bold_italic), `color`: optional color (max 1024 bytes) | `v` / plot | Edit annotation | `id`: `integer`, `updated`: `boolean` | `plot.marks`, `session.state`, `done` | Change a text (its text, size, style, color) or an object (its size, color, a marker's shape). |
| `annotation.move` | `annotation_id`: required integer [at least 0, at most 2147483646], `new_x`: required real, `new_y`: required real | `v` / plot | Move annotation | `id`: `integer`, `moved`: `boolean` | `plot.marks`, `session.state`, `done` | Move an annotation so that its position (an object's start, its end following) is the point. |
| `annotation.delete` | `annotation_id`: required integer [at least 0, at most 2147483646] | `v` / plot | Delete annotation | `id`: `integer`, `deleted`: `boolean` | `plot.marks`, `session.state`, `done` | Delete an annotation. |
| `annotation.list` | `window`: optional window (max 1024 bytes) | `v` / plot | List annotations | `window`: `window`, `text`: `list of texts`, `arrows`: `list of arrows and pointers`, `markers`: `list of markers` | `plot.marks`, `session.state`, `done` | List the texts, arrows, pointers and markers of a graph. |
| `run.initial` | none | `x` / run | Run/Run from initial | `status`: `choice`, `steps`: `integer`, `time`: `real` | `job.computing`, `job.progress`, `plot.series`, `job.stopped`, `session.state`, `done` | Run from the initial values. |
| `run.last` | `reset_integrals`: optional boolean | `x` / run | Run/Run from last state | `status`: `choice`, `steps`: `integer`, `time`: `real` | `job.computing`, `job.progress`, `plot.series`, `job.stopped`, `session.state`, `done` | Make the last state the initial values and run from it. |
| `run.old` | none | `x` / run | Run/Run from stored initial values | `status`: `choice`, `steps`: `integer`, `time`: `real` | `job.computing`, `job.progress`, `plot.series`, `job.stopped`, `session.state`, `done` | Run from the initial values as they stand, without refreshing the DAE guesses first. |
| `run.continue` | `until`: optional real, `extra`: optional real; at most one of `until`, `extra` | `x` / run | Run/Continue | `status`: `choice`, `end_time`: `real` | `job.computing`, `job.progress`, `plot.series`, `job.stopped`, `session.state`, `done` | Extend the trajectory to an end time, by a duration, or by the run's total time. |
| `run.backward` | none | `x` / run | Run/Run backward | `status`: `choice`, `steps`: `integer`, `time`: `real` | `job.computing`, `job.progress`, `plot.series`, `job.stopped`, `session.state`, `done` | Run from the initial values backward in time. |
| `run.steady` | `decimals`: required integer [at least 0, at most 15], `hold`: required real, `maximum`: required real | `x` / run | Run/Run to steady state | `status`: `choice`, `decimals`: `integer`, `time`: `real` | `job.computing`, `job.progress`, `plot.series`, `job.stopped`, `session.state`, `done` | Run from the initial values until every state stops changing at the chosen decimals. |
| `run.stop` | none | `c` / run | Run/Stop | `stopped_at`: `real` | `job.stopped`, `done` | Stop the running command where it is; the stopped command ends with the status stopped. |
| `run.configure` | `total_time`: optional real, `start_time`: optional real, `store_from`: optional real, `dt`: optional real, `method`: optional text (max 1024 bytes), `store_every`: optional integer [at least 1], `state_limit`: optional real, `stop_at_limit`: optional boolean, `delay`: optional real, `relative_tolerance`: optional real, `absolute_tolerance`: optional real, `min_step`: optional real, `max_step`: optional real, `eul_tol`: optional real, `eul_iter`: optional integer [at least 1], `vmaxpts`: optional integer [at least 1, at most 10000000], `bandlo`: optional integer [at least 0, at most 100000], `bandup`: optional integer [at least 0, at most 100000], `delay_real_guess`: optional real, `delay_imaginary_guess`: optional real, `delay_grid`: optional integer [at least 1] | `s` / run | Run/Options | `options`: `map[name, value]` | `run.numerics`, `session.state`, `done` | Set the integration's numerics (run length, step, method, tolerances, bounds, delay); the options are checked together. |
| `initial_conditions.set_dae_guess` | `guesses`: optional map [of any, of expression, at most 256] | `s` / run | Run/Initial conditions/Set DAE guess | `guesses`: `map[name, real]` | `session.state`, `done` | Set the initial guesses of the algebraic variables; none given keeps them. |
| `run.shoot` | `manifold_index`: required integer [at least 1] | `x` / run | Run/Initial conditions/Shoot | `status`: `choice`, `steps`: `integer`, `time`: `real` | `job.computing`, `job.progress`, `plot.series`, `job.stopped`, `session.state`, `done` | Run from a manifold the equilibria's shooting found. |
| `run.range` | `variable`: optional name (max 1024 bytes) [of either], `start`: optional real, `end`: optional real, `steps`: optional integer [at least 1, at most 2147483646], `reset_storage`: optional boolean, `use_old_ic`: optional boolean, `cycle_color`: optional boolean, `movie`: optional boolean, `write_each_run_to_file`: optional boolean | `x` / run | Run/Over a range/One parameter | `runs_completed`: `integer`, `total_steps`: `integer` | `job.computing`, `job.progress`, `plot.series`, `job.stopped`, `session.state`, `done` | Run once for each value of a parameter or variable between two values. |
| `run.double_range` | `variable1`: optional name (max 1024 bytes) [of either], `start1`: optional real, `end1`: optional real, `variable2`: optional name (max 1024 bytes) [of either], `start2`: optional real, `end2`: optional real, `steps1`: optional integer [at least 1, at most 2147483646], `steps2`: optional integer [at least 1, at most 2147483646], `vary`: optional choice (together, independently), `reset_storage`: optional boolean, `use_old_ic`: optional boolean, `cycle_color`: optional boolean, `movie`: optional boolean, `write_each_run_to_file`: optional boolean | `x` / run | Run/Over a range/Two parameters | `grid_points`: `integer`, `total_steps`: `integer` | `job.computing`, `job.progress`, `plot.series`, `job.stopped`, `session.state`, `done` | Run once for each pair of values of two parameters or variables. |
| `run.shift` | `reset_integrals`: optional boolean | `x` / run | Run/Over a range/Shift run | `status`: `choice`, `steps`: `integer`, `time`: `real` | `job.computing`, `job.progress`, `plot.series`, `job.stopped`, `session.state`, `done` | Run from the last state with the clock going on from where it stopped. |
| `direction_field.compute` | `grid`: required integer [at least 2, at most 4096], `scaled`: optional boolean | `x` / analysis | Analysis/Direction field/Compute | `grid`: `integer`, `vectors_drawn`: `integer` | `direction_field.field`, `nullcline.curves`, `session.state`, `done` | Compute the phase plane's direction field. |
| `direction_field.flow` | `grid`: required integer [at least 2, at most 4096] | `x` / analysis | Analysis/Direction field/Flow | `grid`: `integer`, `trajectories_run`: `integer` | `direction_field.field`, `nullcline.curves`, `session.state`, `done` | Integrate trajectories on the phase plane grid. |
| `direction_field.colorize` | `grid`: required integer [at least 2, at most 4096] | `x` / analysis | Analysis/Direction field/Colorize | `grid`: `integer`, `cells_colored`: `integer` | `direction_field.field`, `nullcline.curves`, `session.state`, `done` | Color the phase plane grid. |
| `direction_field.clear` | none | `v` / analysis | Analysis/Direction field/Clear | `cleared`: `boolean` | `direction_field.field`, `nullcline.curves`, `session.state`, `done` | Clear the direction field. |
| `direction_field.export` | `file`: required file (max 1024 bytes) | `d` / analysis | Analysis/Direction field/Export | `file`: `file`, `written`: `boolean` | `done` | Write direction field arrows. |
| `plot.export` | `window`: optional window (max 1024 bytes), `format`: required choice (pdf, svg), `file`: required file (max 1024 bytes) | `d` / plot | File/Export/Graph as | `file`: `file`, `bytes_written`: `integer` | `session.state`, `done` | Write the graph as a picture (pdf or svg) into a file of the model's folder, as the panel shows it. |
| `plot.set_variables` | `window`: optional window (max 1024 bytes), `how`: required choice (time_series, phase_plane, array_plot), `names`: required list [of variable, of name, at most 256] | `v` / plot | Plot/Set variables | `how`: `choice`, `names`: `list of name` | `plot.shown`, `session.state`, `done` | Plot states of the model: time_series (each against time), phase_plane (two or three, the first on the x axis) or array_plot (from the first of two to the later). |
| `plot.add_data_markers` | `window`: optional window (max 1024 bytes), `shape`: optional choice (box, diamond, triangle, plus, cross, circle), `color`: optional color (max 1024 bytes), `size`: optional real [at least 0], `count`: optional integer [at least 1], `first_row`: optional integer [at least 0], `stride`: optional integer [at least 1] | `v` / plot | Plot/Add data markers | `count`: `integer` | `plot.marks`, `session.state`, `done` | Put count markers on the graph's first curve, every stride-th row from first_row; what is left out is the last Add markers' option. |
| `plot.variable_vs_time` | `window`: optional window (max 1024 bytes), `variable`: required name (max 1024 bytes) [of column] | `v` / plot | Plot/Variable vs time | `x`: `name`, `y`: `name` | `plot.shown`, `session.state`, `done` | Plot a data column against time in the graph, its view fitted to the data. |
| `plot.set_colormap` | `colormap`: required choice (jet, periodic, hot, cool, blue_red, gray, cubehelix, viridis, plasma, inferno, magma, cividis, coolwarm, rdbu, seismic, twilight, hsv, turbo, greys, blues, reds, greens, oranges, purples) | `s` / plot | Plot/Color map | `colormap`: `choice` | `plot.shown`, `session.state`, `done` | Set the session's color scale, which the array plot, the direction field and the pictures use. |
| `plot.set_2d` | `window`: optional window (max 1024 bytes), `x`: optional name (max 1024 bytes) [of column], `y`: optional name (max 1024 bytes) [of column], `x_min`: optional real, `x_max`: optional real, `y_min`: optional real, `y_max`: optional real, `x_label`: optional text (max 1024 bytes), `y_label`: optional text (max 1024 bytes) | `v` / plot | Plot/Axes/Set 2D plot | `axes`: `choice`, `x`: `name`, `y`: `name` | `plot.shown`, `session.state`, `done` | Make the graph a 2D plot of two data columns with these limits and labels; what is left out stays. |
| `plot.set_3d` | `window`: optional window (max 1024 bytes), `x`: optional name (max 1024 bytes) [of column], `y`: optional name (max 1024 bytes) [of column], `z`: optional name (max 1024 bytes) [of column], `x_min`: optional real, `x_max`: optional real, `y_min`: optional real, `y_max`: optional real, `z_min`: optional real, `z_max`: optional real, `x_label`: optional text (max 1024 bytes), `y_label`: optional text (max 1024 bytes), `z_label`: optional text (max 1024 bytes), `window_x_min`: optional real, `window_x_max`: optional real, `window_y_min`: optional real, `window_y_max`: optional real | `v` / plot | Plot/Axes/Set 3D plot | `axes`: `choice`, `x`: `name`, `y`: `name`, `z`: `name` | `plot.shown`, `session.state`, `done` | Make the graph a 3D plot of three data columns with these limits, labels and window on the screen; what is left out stays. |
| `plot.set_3d_view` | `window`: optional window (max 1024 bytes), `perspective`: optional boolean, `z_plane`: optional real, `z_view`: optional real, `theta`: optional real, `phi`: optional real, `movie`: optional boolean, `vary`: optional choice (theta, phi), `start_angle`: optional real, `increment`: optional real, `increments`: optional integer [at least 1] | `v` / plot | Plot/Axes/Set 3D view | `view_updated`: `boolean` | `plot.shown`, `session.state`, `done` | Set a 3D graph's perspective, planes and angles; movie true films the rotation as the angle named by vary goes from start_angle in increments steps of increment. |
| `plot.set_axes_origin` | `window`: optional window (max 1024 bytes), `x_origin`: optional real, `y_origin`: optional real, `z_origin`: optional real, `x_origin_shown`: optional boolean, `y_origin_shown`: optional boolean, `z_origin_shown`: optional boolean | `v` / plot | Plot/Axes/Options | `origin_updated`: `boolean` | `plot.shown`, `session.state`, `done` | Set where the graph's axes cross, whether each axis is drawn there, and the font size of the axes' text; what is left out stays. |
| `plot.set_shifted_axes` | `window`: optional window (max 1024 bytes), `x_shift`: optional integer [at least 0], `y_shift`: optional integer [at least 0], `z_shift`: optional integer [at least 0] | `s` / analysis | Plot/Axes/Ruelle plot | `x_shift`: `integer`, `y_shift`: `integer`, `z_shift`: `integer` | `plot.shown`, `session.state`, `done` | Plot each axis of the graph that many rows behind (a Ruelle-Takens plot of delayed values); what is left out stays. |
| `plot.add_curve` | `window`: optional window (max 1024 bytes), `x`: required name (max 1024 bytes) [of column], `y`: required name (max 1024 bytes) [of column], `z`: optional name (max 1024 bytes) [of column], `color`: optional color (max 1024 bytes), `draw`: optional choice (line, points, both), `dash`: optional choice (solid, dashed, dotted, dash_dot), `width`: optional real, `marker`: optional choice (circle, square, triangle, diamond, cross, plus, star), `marker_size`: optional real [at least 0] | `v` / plot | Plot/Curves/Add | `curve_index`: `integer` | `plot.shown`, `plot.series`, `session.state`, `done` | Add a curve to a graph: the data columns it plots (x, y and, in 3D, z) and its color and line style; what is left out is the first curve's. |
| `plot.edit_curve` | `window`: optional window (max 1024 bytes), `curve_index`: required integer [at least 0], `x`: optional name (max 1024 bytes) [of column], `y`: optional name (max 1024 bytes) [of column], `z`: optional name (max 1024 bytes) [of column], `color`: optional color (max 1024 bytes), `draw`: optional choice (line, points, both), `dash`: optional choice (solid, dashed, dotted, dash_dot), `width`: optional real, `marker`: optional choice (circle, square, triangle, diamond, cross, plus, star), `marker_size`: optional real [at least 0] | `v` / plot | Plot/Curves/Edit | `curve_index`: `integer`, `updated`: `boolean` | `plot.shown`, `session.state`, `done` | Change a curve of a graph: its data columns, color and line style; what is left out stays. |
| `plot.delete_curve` | `window`: optional window (max 1024 bytes), `curve_index`: optional integer [at least 0] | `v` / plot | Plot/Curves/Delete last | `remaining_curves`: `integer` | `plot.shown`, `session.state`, `done` | Delete a curve of a graph (the last one when curve_index is left out); the first curve is the graph's own and stays. |
| `plot.delete_all_curves` | `window`: optional window (max 1024 bytes) | `v` / plot | Plot/Curves/Delete all | `cleared`: `boolean` | `plot.shown`, `session.state`, `done` | Delete every curve of a graph but the first. |
| `plot.freeze_curve` | `window`: optional window (max 1024 bytes), `name`: optional text (max 9 bytes), `key`: optional text (max 19 bytes), `color`: optional color (max 1024 bytes), `draw`: optional choice (line, points, both), `dash`: optional choice (solid, dashed, dotted, dash_dot), `width`: optional real, `marker`: optional choice (circle, square, triangle, diamond, cross, plus, star), `marker_size`: optional real [at least 0] | `v` / plot | Plot/Freeze/Freeze curve | `slot`: `integer`, `name`: `text` | `plot.shown`, `plot.series`, `session.state`, `done` | Freeze the graph's first curve as it is now into a frozen curve of its own, with a legend key, a name, a color and a line style. |
| `plot.edit_frozen` | `window`: optional window (max 1024 bytes), `slot`: required integer [at least 0], `name`: optional text (max 9 bytes), `key`: optional text (max 19 bytes), `color`: optional color (max 1024 bytes), `draw`: optional choice (line, points, both), `dash`: optional choice (solid, dashed, dotted, dash_dot), `width`: optional real, `marker`: optional choice (circle, square, triangle, diamond, cross, plus, star), `marker_size`: optional real [at least 0] | `v` / plot | Plot/Freeze/Edit | `slot`: `integer`, `updated`: `boolean` | `plot.shown`, `session.state`, `done` | Change one of the graph's frozen curves: its legend key, name, color and line style; what is left out stays. |
| `plot.delete_frozen` | `window`: optional window (max 1024 bytes), `slot`: required integer [at least 0] | `v` / plot | Plot/Freeze/Delete | `slot`: `integer`, `deleted`: `boolean` | `plot.shown`, `session.state`, `done` | Delete one of the graph's frozen curves, by its slot (freeze_curve and the marks event give it). |
| `plot.delete_all_frozen` | `window`: optional window (max 1024 bytes) | `v` / plot | Plot/Freeze/Delete all | `cleared`: `boolean` | `plot.shown`, `session.state`, `done` | Delete every frozen curve of a graph. |
| `plot.set_frozen_legend` | `window`: optional window (max 1024 bytes), `visible`: required boolean, `x`: optional real, `y`: optional real; all or none of `x`, `y` | `v` / plot | Plot/Freeze/Key | `legend_visible`: `boolean` | `plot.shown`, `session.state`, `done` | Show or hide the frozen curves' legend; x and y, the plot coordinates of its first line, move it. |
| `plot.set_autox_freeze` | `enabled`: required boolean | `s` / plot | Plot/Freeze/Freeze after every run | `autox_freeze`: `boolean` | `session.state`, `done` | Freeze the first curve of a graph after every run. |
| `plot.load_bifurcation` | `window`: optional window (max 1024 bytes), `file`: required file (max 1024 bytes) | `d` / plot | Plot/Freeze/Load bifurcation diagram | `file`: `file`, `curves_imported`: `integer` | `plot.shown`, `plot.series`, `session.state`, `done` | Show an autoX Write pts file of the model's folder (six columns, checked whole first) in the graph as curves by kind. |
| `plot.delete_bifurcation` | `window`: optional window (max 1024 bytes) | `v` / plot | Plot/Freeze/Delete bifurcation diagram | `cleared`: `boolean` | `plot.shown`, `session.state`, `done` | Remove the imported bifurcation diagram from the graph. |
| `poincare_map.set` | `type`: required choice (none, section, max_min, period), `variable`: optional name (max 1024 bytes) [of column], `section`: optional real, `direction`: optional choice (negative, both, positive), `stop_on_section`: optional boolean | `s` / analysis | Run/Poincare map | `poincare_configured`: `boolean` | `session.state`, `done` | Set the Poincare map the runs store: none, the crossings of a section, the maxima and minima of a variable, or its period. |
| `histogram.compute` | `column`: optional name (max 1024 bytes) [of column], `bins`: optional integer [at least 2, at most 4096], `low`: optional real, `high`: optional real, `condition`: optional text (max 1024 bytes) | `x` / analysis | Analysis/Statistics/Histogram | `bins`: `integer`, `total_samples`: `integer` | `job.computing`, `data.updated`, `plot.shown`, `plot.series`, `session.state`, `done` | Make the histogram of a column of the stored data, counting the rows where the condition holds. |
| `histogram.compute_2d` | `column1`: optional name (max 1024 bytes) [of column], `column2`: optional name (max 1024 bytes) [of column], `bins1`: optional integer [at least 2, at most 4096], `bins2`: optional integer [at least 2, at most 4096], `low1`: optional real, `high1`: optional real, `low2`: optional real, `high2`: optional real | `x` / analysis | Analysis/Statistics/2D histogram | `bins_x`: `integer`, `bins_y`: `integer` | `data.updated`, `plot.shown`, `plot.series`, `session.state`, `done` | Make the two-dimensional histogram of two columns of the stored data. |
| `histogram.show_last` | none | `d` / analysis | Analysis/Statistics/Show last histogram | `reloaded`: `boolean` | `data.updated`, `plot.shown`, `plot.series`, `session.state`, `done` | Show the last histogram in the data table again. |
| `statistics.compute` | `column`: optional name (max 1024 bytes) [of column] | `x` / analysis | Analysis/Statistics/Column statistics | `mean`: `real`, `variance`: `real`, `std_dev`: `real` | `done` | The mean, variance and standard deviation of a column of the stored data. |
| `fit.parameters` | `variables`: required list [of variable, of name, at most 256], `parameters`: required list [of either, of name, at most 256], `tolerance`: optional real [at least 2.2250738585072014e-308], `points`: optional integer [at least 2, at most 2147483647], `columns`: optional integer [at least 2, at most 2147483647], `data_columns`: optional list [at least 2, at most 2147483647, of integer, at most 256], `epsilon`: optional real [at least 2.2250738585072014e-308], `max_iterations`: optional integer [at least 1, at most 2147483647], `file`: optional file (max 1024 bytes) | `x` / analysis | Analysis/Statistics/Fit data | `converged`: `boolean`, `parameters`: `map[name, real]` | `session.state`, `done` | Fit parameters and initial values so that variables of the model follow columns of a data file of the model's folder (Levenberg-Marquardt). |
| `lyapunov_exponent.compute` | `range_over_parameters`: optional boolean, `variable`: optional name (max 1024 bytes) [of either], `start`: optional real, `end`: optional real, `steps`: optional integer [at least 1, at most 2147483646], `reset_storage`: optional boolean, `use_old_ic`: optional boolean, `cycle_color`: optional boolean, `movie`: optional boolean, `write_each_run_to_file`: optional boolean | `x` / analysis | Analysis/Statistics/Lyapunov exponent | `max_lyapunov_exponent`: `real`, `runs_completed`: `integer` | `data.updated`, `plot.shown`, `plot.series`, `session.state`, `done` | The maximal Liapunov exponent of the stored orbit, or with range_over_parameters one for each run of a sweep of the Range options. |
| `spectrum.fourier_series` | `column`: optional name (max 1024 bytes) [of column] | `x` / analysis | Analysis/Spectra/Fourier series | `harmonics`: `integer` | `data.updated`, `session.state`, `done` | Make the Fourier series of a column of the stored data. |
| `spectrum.power` | `column`: optional name (max 1024 bytes) [of column] | `x` / analysis | Analysis/Spectra/Power spectrum | `frequencies`: `integer` | `data.updated`, `plot.shown`, `plot.series`, `session.state`, `done` | Make the power spectrum of a column of the stored data: each harmonic's amplitude and phase. |
| `spectrum.density` | `type`: optional choice (spectral_density, cross_spectral_density, coherence), `column`: optional name (max 1024 bytes) [of column], `column2`: optional name (max 1024 bytes) [of column], `window_length`: optional integer [at least 2, at most 2147483647], `window`: optional choice (square, parzen, hamming, bartlett, hann) | `x` / analysis | Analysis/Spectra/Spectral density | `points`: `integer` | `data.updated`, `plot.shown`, `plot.series`, `session.state`, `done` | Make the power spectral density of a column, the cross spectrum of two or their coherence, averaged over windows of the stored data. |
| `spectrum.autocorrelation` | `column`: optional name (max 1024 bytes) [of column], `bins`: optional integer [at least 2, at most 4096], `low`: optional real, `high`: optional real | `x` / analysis | Analysis/Spectra/Autocorrelation | `lags_computed`: `integer` | `job.computing`, `data.updated`, `plot.shown`, `plot.series`, `session.state`, `done` | Make the histogram of the differences of a column of the stored data with itself. |
| `spectrum.cross_correlation` | `column1`: optional name (max 1024 bytes) [of column], `column2`: optional name (max 1024 bytes) [of column], `lags`: optional integer [at least 2, at most 4096], `method`: optional choice (direct, fft) | `x` / analysis | Analysis/Spectra/Cross-correlation | `lags_computed`: `integer` | `job.computing`, `data.updated`, `plot.shown`, `plot.series`, `session.state`, `done` | Make the correlation of two columns of the stored data at a number of lags either side of 0, directly or by the FFT. |
| `stochastic.compute` | `trials`: optional integer [at least 2, at most 2147483647] | `x` / analysis | Analysis/Stochastic/Compute runs | `trials_completed`: `integer` | `job.computing`, `job.progress`, `plot.series`, `job.stopped`, `session.state`, `done` | Run the model as many times as trials (the Range options' steps plus one), keeping the mean and variance of the runs. |
| `stochastic.show_run` | none | `d` / analysis | Analysis/Stochastic/Show last run data | `loaded`: `boolean` | `data.updated`, `session.state`, `done` | Show the data of the last run in the data table again. |
| `stochastic.show_mean` | none | `d` / analysis | Analysis/Stochastic/Show mean | `loaded`: `boolean` | `data.updated`, `session.state`, `done` | Show the mean of the stochastic runs in the data table. |
| `stochastic.show_variance` | none | `d` / analysis | Analysis/Stochastic/Show variance | `loaded`: `boolean` | `data.updated`, `session.state`, `done` | Show the variance of the stochastic runs in the data table. |
| `stochastic.set_seed` | `seed`: required integer [at least 0, at most 2147483647] | `d` / analysis | Analysis/Stochastic/Set seed | `seed`: `integer` | `session.state`, `done` | Seed the random numbers of the next run. |
| `adjoint.compute` | none | `x` / analysis | Analysis/Adjoint/Compute | `computed`: `boolean` | `done` | Compute the adjoint of the stored periodic orbit. |
| `adjoint.compute_h_function` | `couplings`: optional map [of variable, of expression, at most 256] | `x` / analysis | Analysis/Adjoint/Compute H function | `computed`: `boolean` | `done` | Make the interaction (H) function of the adjoint for the coupling of each differential equation; one left out keeps its coupling. |
| `adjoint.range` | `enabled`: optional boolean | `x` / analysis | Analysis/Adjoint/Over a range | `adjoint_range`: `boolean` | `session.state`, `done` | Have the next range run also compute the orbit, adjoint and H function at each step; the range itself is the one-parameter range run. |
| `adjoint.show` | none | `d` / analysis | Analysis/Adjoint/Show | `loaded`: `boolean` | `data.updated`, `session.state`, `done` | Show the adjoint in the data table. |
| `adjoint.show_orbit` | none | `d` / analysis | Analysis/Adjoint/Show orbit | `loaded`: `boolean` | `data.updated`, `session.state`, `done` | Show the orbit in the data table. |
| `adjoint.show_h_function` | none | `d` / analysis | Analysis/Adjoint/Show H function | `loaded`: `boolean` | `data.updated`, `session.state`, `done` | Show the interaction (H) function in the data table. |
| `adjoint.configure` | `max_iterates`: optional integer [at least 1, at most 2147483647], `tolerance`: optional real [at least 2.2250738585072014e-308] | `d` / analysis | Analysis/Adjoint/Options | `updated`: `boolean` | `session.state`, `done` | Set the adjoint's maximum iterations and error tolerance. |
| `plot.set_torus` | `mode`: required choice (all, none, choose), `variables`: optional list [of variable, of name, at most 256], `period`: optional real [at least 2.2250738585072014e-308] | `d` / plot | Analysis/Phase space torus | `torus_variables`: `list[name]` | `session.state`, `done` | Fold all, none or chosen variables of the phase space into a torus of the given period. |
| `plot.set_color_coding` | `mode`: required choice (none, velocity, variable), `variable`: optional name (max 1024 bytes) [of column], `low`: optional real, `high`: optional real, `window`: optional window (max 1024 bytes); all or none of `low`, `high` | `v` / plot | Plot/Color by value | `color_coding`: `choice` | `plot.shown`, `session.state`, `done` | Color a graph's orbit by its velocity or by a column, between given limits or those of the stored data. |
| `kinescope.capture` | none | `v` / plot | Capture frame | `frame_count`: `integer` | `kinescope.film`, `session.state`, `done` | Capture the plot window as the next frame of the kinescope. |
| `kinescope.play` | none | `v` / plot | Play kinescope | `frames_played`: `integer` | `kinescope.film`, `session.state`, `done` | Show the captured frames once. |
| `kinescope.reset` | none | `v` / plot | Reset kinescope | `cleared`: `boolean` | `kinescope.film`, `session.state`, `done` | Throw away every captured frame. |
| `kinescope.autoplay` | `cycles`: optional integer [at least 1, at most 2147483647], `frame_ms`: optional integer [at least 0, at most 2147483647] | `v` / plot | Autoplay kinescope | `cycles_completed`: `integer` | `kinescope.film`, `session.state`, `done` | Show the captured frames cycles times, frame_ms apart; what is left out is the last autoplay's option. |
| `kinescope.export` | `output`: required choice (animated_gif, frames), `file`: required file (max 1024 bytes) | `d` / plot | File/Export/Kinescope as | `file`: `file`, `bytes_written`: `integer`, `frames_saved`: `integer` | `session.state`, `done` | Write the captured frames into a file of the model's folder: output animated_gif for one animated GIF, frames for every frame as a GIF file, file for the first, then its numbered names. |
| `table.edit` | `name`: required name (max 1024 bytes) [of any], `formula`: optional expression (max 16384 bytes), `x_min`: optional real, `x_max`: optional real, `points`: optional integer [at least 2, at most 1000000], `auto_evaluate`: optional boolean, `file`: optional file (max 1024 bytes) | `d` / panels | Analysis/Tables/Edit | `table`: `name`, `points_evaluated`: `integer` | `session.state`, `done` | Change a table of a formula (its formula, points, range, and whether it is evaluated again when a parameter changes) or read a table of a file again from its file or another; what is left out stays. |
| `table.show` | `name`: required name (max 1024 bytes) [of any] | `v` / panels | Analysis/Tables/Show | `table`: `name`, `shown_in_data`: `boolean` | `data.updated`, `session.state`, `done` | Show a table's points in the data table. |
| `data.export` | `file`: optional file (max 1024 bytes), `format`: optional choice (dat, csv, csv.gz, npz), `target`: optional choice (table, output, plot_curves) | `d` / files | File/Export/Data as | `file`: `file`, `rows_written`: `integer` | `session.state`, `done` | Save the data table (the rows kept between First and Last), the model's output columns or what the plot shows as a data file in the model's folder; left out, format follows the file's extension and file and target are asked for (the result's file is empty when a question was cancelled). |
| `data.load` | `file`: optional file (max 1024 bytes), `format`: optional choice (dat, csv, csv.gz, npz) | `d` / files | Data/Load data | `file`: `file`, `rows_loaded`: `integer` | `data.updated`, `session.state`, `done` | Read a data file of the model's folder into the table (its columns fill T and the columns after it in order); with no file, ask for one (the result's file is empty when that question was cancelled). |
| `data.find` | `column`: required name (max 1024 bytes) [of column], `value`: required real | `v` / tools | Find | `row_found`: `integer` | `data.updated`, `session.state`, `done` | Select the row, from the selected one on, whose value in a column is nearest a number. |
| `data.replace_column` | `column`: required name (max 1024 bytes) [of column], `formula`: required text (max 16384 bytes) | `d` / tools | Replace | `column`: `name`, `replaced`: `boolean` | `data.updated`, `session.state`, `done` | Replace a column of the data by a formula of the columns, '&column' (its running integral), '@column' (its derivative), 'a:b' (from a to b) or 'a;b' (from a in steps of b). |
| `data.undo_replace` | none | `d` / tools | Undo replace | `undone`: `boolean` | `data.updated`, `session.state`, `done` | Put back the column the last replace overwrote. |
| `data.tabulate_column` | `variable`: required name (max 1024 bytes) [of column], `x_low`: required real, `x_high`: required real, `file`: required file (max 1024 bytes) | `d` / tools | Tabulate column | `file`: `file`, `rows_written`: `integer` | `session.state`, `done` | Write the rows kept between First and Last of a column as a lookup table over x_low to x_high into a file of the model's folder. |
| `data.set_slice_start` | `row`: required integer [at least 0, at most 2147483647] | `d` / tools | First row | `first_row`: `integer` | `data.updated`, `session.state`, `done` | Keep the data from a row on (the first is 0) for saving and tabulating, and select that row. |
| `data.set_slice_end` | `row`: required integer [at least 0, at most 2147483647] | `d` / tools | Last row | `last_row`: `integer` | `data.updated`, `session.state`, `done` | Keep the data up to and including a row for saving and tabulating, and select that row. |
| `data.restore_full_slice` | none | `d` / tools | All rows | `first_row`: `integer`, `last_row`: `integer` | `data.updated`, `session.state`, `done` | Keep all the data again, from the first row to the last, and replot it in the selected graph. |
| `data.add_column` | `name`: required text (max 1024 bytes), `formula`: required expression (max 16384 bytes) | `d` / tools | Add column | `column`: `name`, `added`: `boolean` | `data.updated`, `session.state`, `done` | Add a column computed from a formula of the others, now and after every run, as though it were another auxiliary quantity. |
| `data.delete_column` | `name`: required name (max 1024 bytes) [of column] | `d` / tools | Delete column | `deleted`: `boolean` | `data.updated`, `session.state`, `done` | Delete a column made by add_column (time and the model's columns stay; a plotted one is refused). |
| `data.transpose` | `first_column`: optional name (max 1024 bytes) [of column], `columns`: optional integer [at least 1, at most 2147483647], `column_skip`: optional integer [at least 1, at most 2147483647], `first_row`: optional integer [at least 0, at most 2147483647], `rows`: optional integer [at least 1, at most 2147483647], `row_skip`: optional integer [at least 1, at most 2147483647] | `d` / tools | Transpose data | `transposed_rows`: `integer`, `transposed_cols`: `integer` | `data.updated`, `session.state`, `done` | Show the stored data transposed in the table: columns columns from first_column in steps of column_skip, and rows rows from first_row in steps of row_skip, each column a row; left out, the last values. |
| `data.page` | `from_row`: required integer [at least 0, at most 2147483647], `count`: required integer [at least 0, at most 2000], `first_column`: optional integer [at least 1, at most 2147483647], `columns`: optional integer [at least 1, at most 500] | `v` / tools | Browser page | `first_row`: `integer`, `total_rows`: `integer`, `rows`: `list[list[real]]` | `data.updated`, `done` | Choose the block of the table the client shows: rows from_row on (at most the table's row limit), count rows (0 stops the block's events), the columns after T from first_column; answered at once, even during a computation. |
| `help` | `name`: optional text (max 1024 bytes) | `v` / tools | Command reference | `commands`: `list[command]`, `events`: `list[event]` | `session.state`, `done` | Describe registered commands, or the command named by name; `help events` describes every event and its fields. |
| `calculator.evaluate` | `expression`: required expression (max 16384 bytes) | `v` / tools | Analysis/Calculator | `expression`: `expression`, `value`: `real` | `done` | Work out a formula of the model's names and functions. |
| `values.open` | none | `v` / tools | Windows/Values |  | `done` | Show the parameters and initial conditions. |
| `data.open` | none | `v` / tools | Windows/Table |  | `done` | Open the stored data table. |
| `command_palette.open` | none | `v` / tools | Help/Search commands |  | `done` | Search every registered command by name, menu path and description. |
| `settings.open` | none | `v` / tools | File/Settings |  | `done` | Open the Settings window: the settings of the user's settings.json and of the model folder's .xppautx/settings.json, with where each value comes from, and the keymap. |
| `keymap.edit` | none | `v` / tools | Help/Keyboard shortcuts |  | `done` | Open the Settings window at its Keymap group: edit command keys and pins. |
| `manual.open` | none | `v` / tools | Help/Manual |  | `done` | Read the manual. |
| `about.open` | none | `v` / tools | Help/About xppautX |  | `done` | Show the version, commit and links of this program. |
| `export.several` | none | `v` / files | File/Export/Several… |  | `done` | Open a window listing every export: each format of each one a tick, one folder for the files, one command per file written. |
| `source.run_action` | `index`: required integer [at least 0] | `d` / panels | Run source action | `ran`: `boolean` | `session.state`, `done` | Run the action of an active comment of the model's source (a `{par=value,...}` block): comment `index` of the source's comment list. |
| `button.run` | `index`: required integer [at least 0] | `x` / panels | Run model button | `ran`: `boolean` | `session.state`, `done` | Press a button of the model: run the command it names, counted from 0 in the order the model gives them. |
| `window.set_bounds` | `window`: optional window (max 1024 bytes), `x_min`: optional real, `x_max`: optional real, `y_min`: optional real, `y_max`: optional real | `v` / plot | Plot/View/Set bounds | `x_min`: `real`, `x_max`: `real`, `y_min`: `real`, `y_max`: `real` | `plot.shown`, `session.state`, `done` | Set the view's bounds; a bound left out keeps the view's. |
| `window.reset_view` | `window`: optional window (max 1024 bytes) | `v` / plot | Plot/View/Reset | `x_min`: `real`, `x_max`: `real`, `y_min`: `real`, `y_max`: `real` | `plot.shown`, `session.state`, `done` | Give the view its default bounds. |
| `window.zoom_in` | `window`: optional window (max 1024 bytes), `x_min`: required real, `x_max`: required real, `y_min`: required real, `y_max`: required real; all or none of `x_min`, `x_max`, `y_min`, `y_max` | `v` / plot | Plot/View/Zoom in | `x_min`: `real`, `x_max`: `real`, `y_min`: `real`, `y_max`: `real` | `plot.shown`, `session.state`, `done` | Zoom in: the view becomes the box. |
| `window.zoom_out` | `window`: optional window (max 1024 bytes), `factor`: optional real [at least 1], `center_x`: optional real, `center_y`: optional real, `x_min`: optional real, `x_max`: optional real, `y_min`: optional real, `y_max`: optional real; exactly one of `factor`, `x_min`; all or none of `x_min`, `x_max`, `y_min`, `y_max`; all or none of `center_x`, `center_y` | `v` / plot | Plot/View/Zoom out | `x_min`: `real`, `x_max`: `real`, `y_min`: `real`, `y_max`: `real` | `plot.shown`, `session.state`, `done` | Zoom out: the view grows by factor about a center (the view's own), or fills the box. |
| `window.scroll` | `window`: optional window (max 1024 bytes), `dx`: required real, `dy`: required real | `v` / plot | Plot/View/Scroll | `new_center`: `list of 2 real` | `plot.shown`, `session.state`, `done` | Move the view by dx and dy, in plot coordinates. |
| `window.new` | `name`: optional new_name (max 1024 bytes) | `v` / plot | Windows/New graph | `window`: `window` | `window.created`, `window.selected`, `window.destroyed`, `session.state`, `done` | Create a graph copied from the active graph. |
| `window.redraw` | `window`: optional window (max 1024 bytes) | `v` / plot | Redraw plot | `window`: `window`, `redrawn`: `boolean` | `plot.shown`, `session.state`, `done` | Draw a graph again from the stored data (and its nullclines, texts and frozen curves), or send an autoX view's diagram again. |
| `window.clear` | `window`: optional window (max 1024 bytes) | `v` / plot | Clear plot | `window`: `window`, `cleared`: `boolean` | `plot.shown`, `session.state`, `done` | Clear a graph: its picture and earlier runs go until the next run. |
| `window.close_extra` | none | `v` / plot | Close extra graphs | `closed_count`: `integer` | `window.created`, `window.selected`, `window.destroyed`, `session.state`, `done` | Close every extra graph. |
| `window.send_to_bottom` | `window`: optional window (max 1024 bytes) | `v` / plot | Send to bottom | `window`: `window` | `session.state`, `done` | Send a graph to the bottom. |
| `window.set_redraw_mode` | `window`: optional window (max 1024 bytes), `mode`: required choice (auto, manual) | `v` / plot | Redraw mode | `redraw_mode`: `choice` | `session.state`, `done` | Choose automatic or manual graph redrawing. |
| `window.set_simultaneous_plot` | `enabled`: required boolean | `v` / plot | Simultaneous plot | `simultaneous_plot`: `boolean` | `session.state`, `done` | Draw on every open graph when enabled. |
| `window.fit` | `window`: optional window (max 1024 bytes) | `v` / plot | Fit to data | `x_min`: `real`, `x_max`: `real`, `y_min`: `real`, `y_max`: `real` | `plot.shown`, `session.state`, `done` | Fit the view to the data. |
| `window.set_display` | `window`: optional window (max 1024 bytes), `x_range`: optional list [of real, at most 2], `y_range`: optional list [of real, at most 2], `show_earlier_runs`: optional boolean, `keep_replaced_run`: optional boolean | `v` / plot | Set display | `x_range`: `list of 2 real, or []`, `y_range`: `list of 2 real, or []` | `plot.shown`, `session.state`, `done` | Set what the page shows of a graph: the x and y ranges ([] for the window's own), the earlier runs, keeping a replaced run. |
| `window.select` | `window`: required window (max 1024 bytes) | `v` / plot | Select window | `window`: `window` | `window.created`, `window.selected`, `window.destroyed`, `session.state`, `done` | Bring an open window to front and select it. |
| `window.rename` | `window`: required window (max 1024 bytes), `name`: required new_name (max 1024 bytes) | `v` / plot | Rename window | `window`: `window`, `new_name`: `text` | `window.renamed`, `window.created`, `window.selected`, `window.destroyed`, `session.state`, `done` | Rename an open graph or diagram view. |
| `window.move` | `window`: required window (max 1024 bytes), `position`: required integer [at least 0, at most 9007199254740991] | `v` / plot | Move window | `window`: `window`, `position`: `integer` | `session.state`, `done` | Move a graph or autoX view to a place among the windows of its kind, the tabs' order, counted from 0: the main graph is 0 and stays, so a graph moves to 1 or later; a graph and an autoX view do not trade places. |
| `window.move_earlier` | none | `v` / plot | Move window earlier | `window`: `window`, `position`: `integer` | `session.state`, `done` | Move the selected graph or autoX view, which a key acts on, one place earlier among the tabs of its own strip, its kind and group; at either end of the strip, or on the main graph, it stays where it is. |
| `window.move_later` | none | `v` / plot | Move window later | `window`: `window`, `position`: `integer` | `session.state`, `done` | Move the selected graph or autoX view one place later among the tabs of its own strip. |
| `window.split` | `window`: required window (max 1024 bytes), `direction`: required choice (right, down) | `v` / plot | Split window | `window`: `window`, `group`: `choice: first or second` | `window.selected`, `window.list`, `session.state`, `done` | Show a graph or autoX view in a second group beside (right) or below (down) the first, the split taking that direction, and select it. The main graph stays in the first group; the tabs keep their order within each group. |
| `window.join` | `window`: required window (max 1024 bytes) | `v` / plot | Join window | `window`: `window`, `group`: `choice: first or second` | `window.selected`, `window.list`, `session.state`, `done` | Move a graph or autoX view of the second group back to the first and select it; the split ends with the last window of the second group. |
| `window.set_split_share` | `share`: required real [at least 0.2, at most 0.8] | `v` / plot | Set split share | `share`: `real` | `session.state`, `done` | Set the first group's share of the main area, from 0.2 to 0.8, while there is a split (the splitter's). |
| `window.hide` | `window`: optional window (max 1024 bytes) | `v` / plot | Hide window | `window`: `window`, `shown`: `boolean` | `session.state`, `done` | Hide a window: it keeps everything it holds and comes back with the Show command. The main graph is always shown, so it cannot be hidden. |
| `window.show` | `window`: optional window (max 1024 bytes) | `v` / plot | Show window | `window`: `window`, `shown`: `boolean` | `session.state`, `done` | Show a hidden window exactly as it was. |
| `window.close` | `window`: optional window (max 1024 bytes), `confirm`: optional boolean | `v` / plot | Close window | `window`: `window`, `closed`: `boolean` | `window.created`, `window.selected`, `window.destroyed`, `session.state`, `done` | Destroy a window and what it holds (a graph that holds texts, arrows, markers or frozen curves needs confirm true, or the page's answer); the main graph and the data table stay; destroying an autoX view keeps the diagram. |
| `window.list` | none | `v` / plot | List windows | `windows`: `list of {name, kind, shown, group}`, `split`: `{direction: none, right or down, share, shown: {first, second}, selected}` | `session.state`, `done` | List every window with its name, kind and whether it is shown. |
| `autox.open` | none | `v` / analysis | autoX/Open | `open`: `boolean` | `window.created`, `window.selected`, `window.destroyed`, `autox.diagram`, `session.state`, `done` | Open the autoX window, the bifurcation package. |
| `autox.run` | `kind`: required choice (equilibrium, periodic, two_parameter, fixed_period, bvp, homoclinic, heteroclinic), `switch`: optional boolean, `label`: optional integer [at least 1], `type`: optional text (max 1024 bytes), `index`: optional integer [at least 1], `decimals`: optional integer [at least 0], `hold`: optional real [at least 0], `maximum`: optional real [at least 0], `replace_diagram`: optional boolean, `unstable_dimension`: optional integer [at least 0], `stable_dimension`: optional integer [at least 0], `left_equilibrium`: optional list [of real, at most 256], `right_equilibrium`: optional list [of real, at most 256], `mesh.intervals`: optional integer, `limits.steps`: optional integer, `output.every`: optional integer, `mesh.collocation_points`: optional integer, `step.initial`: optional real, `step.min`: optional real, `step.max`: optional real, `limits.parameter_min`: optional real, `limits.parameter_max`: optional real, `limits.norm_min`: optional real, `limits.norm_max`: optional real, `newton.parameter_tolerance`: optional real, `newton.state_tolerance`: optional real, `newton.special_point_tolerance`: optional real, `mesh.adapt_every`: optional integer, `max_branch_switches`: optional integer, `one_way_branch_switch`: optional boolean, `output.detail`: optional choice (none, little, normal, start_jacobian, extensive, debugging), `newton.max_location_iterations`: optional integer, `newton.max_iterations`: optional integer, `newton.full_after_steps`: optional integer, `step.adapt_every`: optional integer, `suppress_branch_points`: optional boolean, `follow_all_branches`: optional boolean; at most one of `label`, `type`, `decimals`; all or none of `type`, `index`; all or none of `decimals`, `hold`, `maximum` | `x` / analysis | autoX/Run | `points_computed`: `integer`, `branches_tracked`: `integer` | `autox.jobs`, `autox.diagram`, `autox.info`, `autox.options`, `session.state`, `done` | Run autoX from the current state or a stored point: its kind (what is computed), switch for a branch switch, its start (a label, a point type and index, or the current state, optionally settled first), the options of this run only (ds's sign is the direction) and the equilibria of a homoclinic start. The start point's type decides which kinds fit it. |
| `autox.run_script` | `run`: optional text (max 1024 bytes) | `x` / analysis | autoX/Script/Run all | `runs_completed`: `integer`, `points_computed`: `integer` | `autox.jobs`, `autox.diagram`, `autox.info`, `autox.options`, `autox.script_runs`, `session.state`, `done` | Run the runs of the open .autox script in order, or only the named one (its start from an earlier run's point needs that run done), each as the run its entry says; nothing runs on opening a script. |
| `autox.script` | none | `d` / analysis | autoX/Script/List runs | `file`: `file`, `model`: `text`, `runs`: `list`, `completed`: `list` | `session.state`, `done` | The open .autox script: its file, its model, its runs' names in order and which of them have run. |
| `autox.grab` | `label`: optional integer [at least 1], `type`: optional text (max 1024 bytes), `index`: optional integer [at least 1]; at most one of `label`, `type`; all or none of `type`, `index` | `d` / analysis | autoX/Grab | `grabbed`: `boolean`, `label`: `integer`, `type`: `text`, `branch`: `integer`, `point`: `integer` | `autox.info`, `autox.diagram`, `session.state`, `done` | Grab a stored point by label or type and index; omit both to pick it on the diagram. |
| `autox.configure_numerics` | `mesh.intervals`: optional integer, `limits.steps`: optional integer, `output.every`: optional integer, `mesh.collocation_points`: optional integer, `step.initial`: optional real, `step.min`: optional real, `step.max`: optional real, `limits.parameter_min`: optional real, `limits.parameter_max`: optional real, `limits.norm_min`: optional real, `limits.norm_max`: optional real, `newton.parameter_tolerance`: optional real, `newton.state_tolerance`: optional real, `newton.special_point_tolerance`: optional real, `mesh.adapt_every`: optional integer, `max_branch_switches`: optional integer, `one_way_branch_switch`: optional boolean, `output.detail`: optional choice (none, little, normal, start_jacobian, extensive, debugging), `newton.max_location_iterations`: optional integer, `newton.max_iterations`: optional integer, `newton.full_after_steps`: optional integer, `step.adapt_every`: optional integer, `suppress_branch_points`: optional boolean, `follow_all_branches`: optional boolean, `special_points`: optional map [of boolean, at most 256] | `s` / analysis | autoX/Numerics | `settings_updated`: `boolean` | `autox.options`, `session.state`, `done` | Set autoX's Numerics by their names (mesh.intervals, step.initial, ...) and the codimension-two points it detects (special_points), all or nothing. |
| `autox.configure_axes` | `plot_type`: optional choice (maximum, norm, maximum_and_minimum, period, two_parameter, frequency, average), `variable`: optional name (max 1024 bytes) [of variable], `parameter1`: optional name (max 1024 bytes) [of parameter], `parameter2`: optional name (max 1024 bytes) [of parameter], `x_min`: optional real, `x_max`: optional real, `y_min`: optional real, `y_max`: optional real, `view`: optional window (max 1024 bytes), `fit`: optional boolean | `s` / analysis | autoX/Axes | `plot_configured`: `boolean` | `autox.options`, `session.state`, `done` | Set what a view of the diagram plots: the plot type, the variable, the two parameters and the ranges, optionally fitted afterwards. |
| `autox.configure_marks` | `parameters`: required list [of text, at most 256], `values`: required list [of real, at most 256] | `s` / analysis | autoX/Mark values | `marks_count`: `integer` | `autox.options`, `session.state`, `done` | Set the Mark values: the parameters (or T, the period) and the values at which autoX labels a point. |
| `autox.import_diagram` | `file`: required file (max 1024 bytes) | `d` / analysis | autoX/File/Import XPPAUT diagram | `file`: `file`, `points_imported`: `integer` | `autox.jobs`, `autox.diagram`, `autox.info`, `autox.options`, `session.state`, `done` | Import an XPPAUT diagram (.auto) into the open model. |
| `autox.reset_diagram` | none | `d` / analysis | autoX/File/Reset diagram | `reset`: `boolean` | `autox.diagram`, `autox.view`, `session.state`, `done` | Destroy the diagram and autoX's files. |
| `autox.export` | `format`: required choice (pdf, svg), `file`: required file (max 1024 bytes), `window`: optional window (max 1024 bytes) | `d` / analysis | autoX/Export/Diagram as | `file`: `file` | `session.state`, `done` | Write a view of the diagram as a picture (pdf or svg). |
| `autox.export_data` | `target`: required choice (diagram, points, all_info, initial_data), `file`: optional file (max 1024 bytes) | `d` / analysis | autoX/Export/Data | `file`: `file`, `points_written`: `integer` | `session.state`, `done` | Write the diagram in the target's form into a file: diagram (the points and their eigenvalues as two CSV files), points (as the view plots them), all_info (every point with its parameters, extremes and eigenvalues) or initial_data (every point's main parameter and solution as initial data). |
| `autox.show_orbit` | `label`: optional integer [at least 1] | `d` / analysis | autoX/Branch/Show orbit in table | `orbit_loaded`: `boolean`, `rows`: `integer` | `session.state`, `done` | Load the stored orbit of a labelled point (the grabbed one without label) into the data table. |
| `autox.show_branch` | `branch`: required integer [at least 1], `first_point`: required integer [at least 1], `last_point`: required integer [at least 1] | `d` / analysis | autoX/Branch/Show in table | `rows_loaded`: `integer` | `session.state`, `done` | Load a stretch of a branch (its points first_point to last_point) into the data table. |
| `autox.range_branch` | `branch`: required integer [at least 1], `first_point`: required integer [at least 1], `last_point`: required integer [at least 1] | `x` / analysis | autoX/Branch/Range over a branch | `runs_completed`: `integer` | `session.state`, `done` | Run the sweep over a stretch of a branch (its points first_point to last_point), once for each. |
| `autox.draw_labeled_orbits` | `mode`: required choice (off, draw, clear_and_draw) | `d` / analysis | autoX/Branch/Draw labeled orbits | `orbits_drawn`: `choice` | `session.state`, `done` | Draw the orbits of the labelled points when grabbed: off, draw (no erase) or clear_and_draw. |
| `autox.select_2parameter_point` | `x`: optional real, `y`: optional real; all or none of `x`, `y` | `d` / analysis | autoX/Branch/Select two-parameter point | `selected`: `boolean` | `session.state`, `done` | Set the two parameters to the point picked on a two-parameter plot, or to x and y. |
| `autox.clear_grab` | none | `d` / analysis | autoX/Branch/Clear grab | `cleared`: `boolean` | `autox.info`, `autox.diagram`, `session.state`, `done` | Forget the grabbed point: a following run starts from the current state. |
| `autox.set_auto_redraw` | `enabled`: required boolean | `v` / analysis | autoX/View/Automatic redraw | `auto_redraw`: `boolean` | `session.state`, `done` | Redraw the diagram automatically when enabled. |
| `autox.restore_plot` | `parameters`: required choice (one, two), `view`: optional window (max 1024 bytes) | `v` / analysis | autoX/View/Restore last plot | `plot`: `choice` | `autox.diagram`, `autox.view`, `session.state`, `done` | Go back to the last one-parameter or two-parameter plot's axes. |
| `autox.reset_view` | `view`: optional window (max 1024 bytes) | `v` / analysis | autoX/View/Reset | `window`: `window`, `x_range`: `list`, `y_range`: `list` | `autox.diagram`, `autox.view`, `session.state`, `done` | Give the view the model's own diagram ranges. |
| `autox.zoom_in` | `x_min`: required real, `x_max`: required real, `y_min`: required real, `y_max`: required real, `view`: optional window (max 1024 bytes) | `v` / analysis | autoX/View/Zoom in | `window`: `window`, `x_range`: `list`, `y_range`: `list` | `autox.diagram`, `autox.view`, `session.state`, `done` | Zoom the view in to a box of its plotted quantities. |
| `autox.zoom_out` | `x_min`: required real, `x_max`: required real, `y_min`: required real, `y_max`: required real, `view`: optional window (max 1024 bytes) | `v` / analysis | autoX/View/Zoom out | `window`: `window`, `x_range`: `list`, `y_range`: `list` | `autox.diagram`, `autox.view`, `session.state`, `done` | Zoom the view out so that what it shows now fills a box of its plotted quantities. |
| `autox.scroll` | `dx`: required real, `dy`: required real, `view`: optional window (max 1024 bytes) | `v` / analysis | autoX/View/Scroll | `window`: `window`, `x_range`: `list`, `y_range`: `list` | `autox.diagram`, `autox.view`, `session.state`, `done` | Move the view's visible ranges by dx and dy, in the plotted quantities. |
| `autox.new_view` | none | `v` / analysis | Windows/New autoX view | `window`: `window`, `x_range`: `list`, `y_range`: `list` | `autox.diagram`, `autox.view`, `session.state`, `done` | Add a view of the diagram, with the axes of the active one; it becomes the active view. |
| `autox.hide_earlier` | none | `v` / analysis | Hide earlier branches | `hidden_points`: `integer` | `autox.diagram`, `autox.view`, `session.state`, `done` | Hide the branches so far: new runs draw alone until set_display shows them again. |
| `autox.redraw` | none | `v` / analysis | Redraw diagram | `redrawn`: `boolean` | `autox.diagram`, `autox.view`, `session.state`, `done` | Draw the diagram again. |
| `autox.pick` | `x`: required real, `y`: required real, `view`: optional window (max 1024 bytes) | `v` / analysis | Pick point | `x`: `real`, `y`: `real` | `autox.info`, `autox.diagram`, `session.state`, `done` | A point of the diagram in its plotted quantities: shown, and stored for select_2parameter_point in a two-parameter plot. |
| `autox.set_display` | `view`: optional window (max 1024 bytes), `x_range`: optional list [of real, at most 2], `y_range`: optional list [of real, at most 2], `show_earlier`: optional boolean | `v` / analysis | Set diagram display | `x_range`: `list`, `y_range`: `list` | `autox.diagram`, `autox.view`, `session.state`, `done` | Set what the page shows of a view: its zoom (a [low, high] range, [] for the whole range of an axis) and whether the hidden branches are drawn. |
| `autox.fit` | `view`: optional window (max 1024 bytes) | `v` / analysis | Fit diagram | `window`: `window`, `x_range`: `list`, `y_range`: `list` | `autox.diagram`, `autox.view`, `session.state`, `done` | Fit the view to the diagram. |
| `settings.get` | `scope`: optional choice (user, folder) | `c` / analysis | Get settings | `threads`: `integer`, `automatic`: `boolean`, `log_level`: `choice`, `log_to_file`: `boolean`, `check_for_updates`: `boolean`, `stable_equilibrium_color`: `text`, `unstable_equilibrium_color`: `text`, `stable_periodic_color`: `text`, `unstable_periodic_color`: `text`, `x_nullcline_color`: `text`, `y_nullcline_color`: `text`, `stable_manifold_color`: `text`, `unstable_manifold_color`: `text`, `theme`: `choice`, `dock_hidden`: `boolean`, `dock_width`: `integer`, `threads_max`: `integer`, `scope`: `choice`, `folder`: `text`, `file`: `text`, `file_exists`: `boolean`, `sources`: `map[text, choice]` | `session.state`, `done` | The program's settings as they stand: the thread count and whether it is automatic, the log level and whether the log goes to the model folder's file, the colors, the page's, the update check, and where each key is set (user or folder; a key in neither has its default). |
| `settings.configure` | `group`: required choice (general, colors, keymap, page, updates), `values`: required map [of text, at most 256], `scope`: optional choice (user, folder) | `s` / analysis | Configure settings | `group`: `text`, `values`: `map[text, text]` | `autox.options`, `session.state`, `done` | Set some values of one group of the user's settings.json, or of the model folder's .xppautx/settings.json with scope folder: each key with its value as JSON text, all checked, then written in one step, in place (the comments stay); the answer is the values as written. |
| `settings.open_file` | `scope`: optional choice (user, folder) | `v` / tools | Open settings file | `file`: `text` | `session.state`, `done` | Open the settings file the Settings window shows in the system's own program for it: the user's settings.json, or with scope folder the model folder's .xppautx/settings.json. The path is the program's own; a file that is not there yet is refused. |
| `settings.reset` | `group`: required text (max 1024 bytes), `key`: required text (max 1024 bytes), `scope`: optional choice (user, folder) | `s` / analysis | Reset a setting | `group`: `text`, `key`: `text`, `reset`: `boolean` | `autox.options`, `session.state`, `done` | Remove one key from the user's settings.json, or from the model folder's .xppautx/settings.json with scope folder: the setting is then the one below it (the user's, the default). The comments and the other keys stay. |
| `animation.export` | `output`: required choice (animated_gif, frames), `file`: required file (max 1024 bytes) | `d` / plot | File/Export/Animation as | `file`: `file`, `frames_saved`: `integer` | `animation.state`, `session.state`, `done` | Play the animation writing every frame into a file of the model's folder: output frames for numbered PPM files from file, animated_gif for one animated GIF file. |
| `animation.open` | none | `v` / plot | Windows/Open animation | `open`: `boolean` | `window.created`, `window.selected`, `window.destroyed`, `animation.state`, `session.state`, `done` | Open the animation window. |
| `animation.load` | `file`: required file (max 1024 bytes) | `v` / plot | Load animation | `file`: `file`, `loaded`: `boolean` | `animation.state`, `session.state`, `done` | Load an animation file (.anix or .ani) of the model's folder; its first frame shows when there is data. |
| `animation.play` | none | `v` / plot | Play animation | `playing`: `boolean` | `animation.state`, `session.state`, `done` | Play the stored rows as frames from the one shown to the last. |
| `animation.pause` | none | `v` / plot | Pause animation | `speed_ms`: `integer` | `animation.state`, `session.state`, `done` | Stop a Go that is running at the frame it is on; with none running it changes nothing. |
| `animation.step` | `rows`: required integer [at least -2147483647, at most 2147483647] | `v` / plot | Step animation | `row`: `integer` | `animation.state`, `session.state`, `done` | Move the frame shown by rows stored rows (negative: back). |
| `animation.seek` | `row`: required integer [at least 0, at most 2147483647] | `v` / plot | Seek animation | `row`: `integer` | `animation.state`, `session.state`, `done` | Show the frame of stored row row (row 0 is the first). |
| `animation.set_speed` | `ms`: required integer [at least 0, at most 1000] | `v` / plot | Set animation speed | `speed_ms`: `integer` | `animation.state`, `session.state`, `done` | Set the delay between two frames of Go in ms; it reaches a Go that is running. |
| `animation.reset` | none | `v` / plot | Reset animation | `frame`: `integer` | `animation.state`, `session.state`, `done` | Back to the first frame. |
| `animation.grab_point` | `x`: optional real, `y`: optional real, `to_x`: optional real, `to_y`: optional real; all or none of `x`, `y`; all or none of `to_x`, `to_y` | `x` / plot | Grab point | `grabbed`: `boolean` | `animation.state`, `plot.series`, `session.state`, `done` | Pick a grab point in the animation's coordinates and optionally move it; omit coordinates to begin pointer selection. |
| `animation.faster` | none | `v` / plot | Speed up animation | `speed_ms`: `integer` | `animation.state`, `session.state`, `done` | Shorten the delay between two frames of Go by a step; it reaches a Go that is running. |
| `animation.slower` | none | `v` / plot | Slow down animation | `speed_ms`: `integer` | `animation.state`, `session.state`, `done` | Lengthen the delay between two frames of Go by a step; it reaches a Go that is running. |
| `animation.set_frame_skip` | `skip`: required integer [at least 1, at most 100000000] | `v` / plot | Set frame skip | `skip`: `integer` | `animation.state`, `session.state`, `done` | Show every skip-th stored row when playing. |
| `animation.set_live_draw` | `enabled`: required boolean | `v` / plot | Draw animation live | `live_draw`: `boolean` | `animation.state`, `session.state`, `done` | Draw the animation while an integration runs. |
| `array_plot.open` | none | `v` / plot | Windows/Open array plot | `open`: `boolean` | `window.created`, `window.selected`, `window.destroyed`, `array_plot.shown`, `session.state`, `done` | Open the array plot window. |
| `array_plot.redraw` | none | `v` / plot | Redraw array plot | `redrawn`: `boolean` | `array_plot.shown`, `session.state`, `done` | Draw the array plot again from the stored data. |
| `array_plot.configure` | `first_column`: optional name (max 1024 bytes) [of column], `columns`: optional integer [at least 1, at most 1000000], `first_row`: optional integer [at least 0, at most 2147483647], `rows`: optional integer [at least 1, at most 1000000], `row_skip`: optional integer [at least 1, at most 2147483647], `z_min`: optional real, `z_max`: optional real, `auto_redraw`: optional boolean, `column_skip`: optional integer [at least 1, at most 2147483647], `top_label`: optional text (max 1024 bytes), `side_label`: optional text (max 1024 bytes), `bottom_label`: optional text (max 1024 bytes) | `v` / plot | Array plot options | `configured`: `boolean` | `array_plot.shown`, `session.state`, `done` | Set the columns and rows the array plot shows, the ends of its color scale (z_min below z_max) and its three labels (the top, side and bottom text of its PDF); what is left out stays. |
| `array_plot.fit` | none | `v` / plot | Fit array plot | `fitted_min`: `real`, `fitted_max`: `real` | `array_plot.shown`, `session.state`, `done` | Set the color scale's ends to the smallest and largest value shown. |
| `array_plot.range` | `still`: optional boolean, `tag`: optional boolean, `file`: required file (max 1024 bytes), `variable`: optional name (max 1024 bytes) [of either], `start`: optional real, `end`: optional real, `steps`: optional integer [at least 1, at most 2147483646], `reset_storage`: optional boolean, `use_old_ic`: optional boolean, `cycle_color`: optional boolean, `movie`: optional boolean, `write_each_run_to_file`: optional boolean | `x` / plot | Array plot range | `steps_completed`: `integer` | `array_plot.shown`, `plot.series`, `session.state`, `done` | Run once for each value of a parameter or variable as the one-parameter range run does, saving the array plot as GIF files of the model's folder: one movie, or with still one picture per run; tag writes the swept value on each. |
| `array_plot.export` | `format`: required choice (pdf, gif), `file`: required file (max 1024 bytes) | `d` / plot | File/Export/Array plot as | `file`: `file`, `bytes_written`: `integer` | `session.state`, `done` | Write the array plot into a file of the model's folder: format pdf (a PDF picture with the labels the options hold) or gif (the picture as the window shows it). |
| `array_plot.scroll` | `first_row`: required integer [at least 0, at most 2147483647] | `v` / plot | Scroll array plot | `first_row`: `integer` | `array_plot.shown`, `session.state`, `done` | Show the array plot from the stored row first_row on (row 0 is the first). |
| `set.rename` | `from`: required text (max 1024 bytes), `to`: required text (max 1024 bytes) | `d` / files | File/Sets/Rename | `from`: `text`, `to`: `text`, `renamed`: `boolean` | `session.state`, `done` | Rename one of the model file's own sets. |
| `set.delete` | `name`: required text (max 1024 bytes) | `d` / files | File/Sets/Delete | `name`: `text`, `deleted`: `boolean` | `session.state`, `done` | Delete one of the model file's own sets from the file. |
| `set.load_file` | `file`: required file (max 1024 bytes), `scope`: required choice (all, parameters, initial, integration, poincare, equilibria, continuation, plot, sweep, analysis), `from`: required choice (defaults, set, file), `name`: optional text (max 1024 bytes), `window`: optional window (max 1024 bytes) | `s` / files | File/Sets/Load a named part of a file | `file`: `file`, `scope`: `text`, `from`: `text`, `loaded`: `boolean` | `session.state`, `done` | Load values from a file by scope: the file's defaults (from defaults), one of its sets (from set, name) or an XPPAUT .par, .ic or .set (from file), limited to the scope, over the current values; the plot options go to the graph window names. The whole file is checked against this model first and an unknown name refuses it; nothing runs and the model file is not changed. |
| `set.apply` | `name`: required text (max 1024 bytes), `scope`: required choice (all, parameters, initial, integration, poincare, equilibria, continuation, plot, sweep, analysis), `window`: optional window (max 1024 bytes) | `s` / files | Apply set | `applied`: `text`, `scope`: `text` | `session.state`, `done` | Apply one of the model's named sets over the current values: all of it, or only its parameters, initial values or one group of options; the plot options go to the graph window names. |
| `set.save_new` | `name`: required text (max 1024 bytes), `scope`: required choice (all, parameters, initial, integration, poincare, equilibria, continuation, plot, sweep, analysis), `window`: optional window (max 1024 bytes), `state`: optional choice (initial, last) | `d` / files | Save as new set | `name`: `text`, `saved`: `boolean` | `session.state`, `done` | Write the current values (all of them, or one scope) into the model file as a new set called name; state says whether the initial values or the last state reached are saved. |
| `set.save_into` | `name`: required text (max 1024 bytes), `scope`: required choice (all, parameters, initial, integration, poincare, equilibria, continuation, plot, sweep, analysis), `window`: optional window (max 1024 bytes), `state`: optional choice (initial, last) | `d` / files | Save into set | `name`: `text`, `updated`: `boolean` | `session.state`, `done` | Replace the scope's part of one of the model file's own sets by the current values; the set's other parts stay. |
| `set.save_defaults` | `scope`: required choice (all, parameters, initial, integration, poincare, equilibria, continuation, plot, sweep, analysis, diagram, output), `window`: optional window (max 1024 bytes), `state`: optional choice (initial, last) | `d` / files | Save as defaults | `saved_as_defaults`: `boolean` | `session.state`, `done` | Write the current values (all of them, or one scope) as the model's own: its par and init lines and options groups, the diagram's and the output's options too. |
| `set.restore_defaults` | `scope`: required choice (all, parameters, initial, integration, poincare, equilibria, continuation, plot, sweep, analysis), `window`: optional window (max 1024 bytes), `field`: optional text (max 1024 bytes) | `s` / files | Restore defaults | `restored`: `boolean` | `session.state`, `done` | Put the model's own values back: everything, or one scope (the parameters, the initial values, one group of options), or with field only that parameter, state or option. |
| `set.list_file_contents` | `file`: required file (max 1024 bytes), `scope`: required choice (all, parameters, initial, integration, poincare, equilibria, continuation, plot, sweep, analysis) | `v` / files | List file contents | `file`: `file`, `format`: `text`, `scope`: `text`, `parts`: `list of {from, name, problem}` | `done` | Read a file of values whole (an .odex, or XPPAUT's .par, .ic or .set) and list its parts that hold the scope's kind: its defaults, each set, or the XPPAUT file; a part that cannot be loaded says why. Nothing is applied. |
| `set.export` | `file`: required file (max 1024 bytes), `name`: required text (max 1024 bytes), `scope`: required choice (all, parameters, initial, integration, poincare, equilibria, continuation, plot, sweep, analysis), `window`: optional window (max 1024 bytes), `state`: optional choice (initial, last) | `d` / files | Export set | `file`: `file`, `name`: `text`, `exported`: `boolean` | `session.state`, `done` | Write the current values (all of them, or one scope) as the set called name of another .odex file, a new one or an existing one that asks before a set of that name is replaced. |
| `boundary_value.solve` | `show`: required boolean | `x` / analysis | Run/Boundary values/Solve | `converged`: `boolean` | `job.computing`, `job.progress`, `plot.series`, `job.stopped`, `session.state`, `done` | Solve the boundary value problem from the initial values by shooting and make the solution the initial values; show draws every step. |
| `boundary_value.solve_periodic` | `frequency_parameter`: required name (max 1024 bytes) [of parameter], `section_variable`: required name (max 1024 bytes) [of variable], `section`: required real, `show`: required boolean | `x` / analysis | Run/Boundary values/Solve periodic orbit | `converged`: `boolean`, `period`: `real` | `job.computing`, `job.progress`, `plot.series`, `job.stopped`, `session.state`, `done` | Solve for a periodic orbit whose period is the frequency parameter, held to a section of one variable. |
| `boundary_value.solve_range` | `parameter`: optional name (max 1024 bytes) [of parameter], `start`: optional real, `end`: optional real, `steps`: optional integer [at least 1, at most 2147483646], `cycle_color`: optional boolean, `side`: optional choice (start, end), `movie`: optional boolean | `x` / analysis | Run/Boundary values/Solve over a range | `solutions_found`: `integer` | `job.computing`, `job.progress`, `plot.series`, `job.stopped`, `session.state`, `done` | Solve the boundary value problem for each value of a parameter between two values, storing a solution's start or end for each. |
| `boundary_value.configure` | `max_iterates`: optional integer [at least 1], `tolerance`: optional real, `epsilon`: optional real | `s` / analysis | Run/Boundary values/Options | `options`: `map[name, value]` | `run.numerics`, `session.state`, `done` | Set the shooting's iteration limit, tolerance and finite-difference step; the options are checked together. |
| `value.import_file` | `kind`: required choice (parameters, initial_conditions), `file`: optional file (max 1024 bytes) | `s` / files | Data/Import values file | `file`: `file`, `kind`: `choice` | `session.state`, `done` | Import the parameters (.par) or the initial conditions (.ic) from a file XPPAUT wrote, in the model's folder, all or nothing; with no file, ask for one (the result's file is empty when that question was cancelled). Nothing of ours writes these files. |
| `value.set_parameters` | `values`: required map [of parameter, of real, at most 256] | `s` / run | Data/Set parameters | `updated`: `map[name, real]` | `session.state`, `done` | Set the values of some parameters; the others keep theirs. Runs nothing. |
| `value.set_by_formula` | `name`: required name (max 1024 bytes) [of parameter], `formula`: required expression (max 16384 bytes) | `s` / run | Data/Set parameter by formula | `name`: `name`, `value`: `real` | `session.state`, `done` | Set a parameter to what a formula works out to now (once: the parameter keeps the number, not the formula). |
| `value.undo` | none | `s` / run | Data/Undo value edit | `undone`: `boolean` | `session.state`, `done` | Take back the last edit of the parameters, initial conditions or numerics (not runs, plots or files). |
| `value.redo` | none | `s` / run | Data/Redo value edit | `redone`: `boolean` | `session.state`, `done` | Put back the value edit that was undone. |
| `value.slide` | `name`: required name (max 1024 bytes) [of either], `value`: required real | `s` / run | Slide value | `name`: `name`, `value`: `real` | `session.state`, `done` | Set a parameter or a state's initial value to a number, as a slider does; moves of one slider in a row are one undo step. |
| `value.configure_slider` | `slot`: required integer [at least 0], `name`: required name (max 1024 bytes) [of either], `low`: required real, `high`: required real, `step`: optional real [at least 0] | `s` / run | Configure slider | `slot`: `integer`, `configured`: `boolean` | `session.state`, `done` | Define a slider: its slot (an existing one, or the next), the parameter or state it moves, its range, and its step (0: the page picks one; left out: the slot's own). |
| `value.delete_slider` | `slot`: required integer [at least 0] | `s` / run | Delete slider | `slot`: `integer`, `removed`: `boolean` | `session.state`, `done` | Empty a slider's slot. |
| `options.get` | `group`: required choice (integration, poincare, equilibria, sweep, continuation, diagram, plot, analysis, interface, output), `window`: optional window (max 1024 bytes) | `c` / panels | Get options | `group`: `choice`, `values`: `map[text, text]`, `unavailable`: `map[text, map[text, text]]` | `done` | The values of one group of options as their text, those the method and model use, with the choices the model cannot have; the plot group's are a graph's. |
| `options.configure` | `group`: required choice (integration, poincare, equilibria, sweep, continuation, diagram, plot, analysis, interface, output), `values`: required map [of text, at most 256], `window`: optional window (max 1024 bytes) | `s` / panels | Options | `group`: `choice`, `applied`: `list[text]` | `run.numerics`, `autox.options`, `plot.shown`, `session.state`, `done` | Set some of one group's options by their option keys, checked together: all or nothing, one undo step. The plot group's go to the graph given. |
| `output.configure` | `values`: optional map [of text, at most 256], `option`: optional text (max 1024 bytes), `file`: optional file (max 1024 bytes); all or none of `option`, `file` | `s` / files | File/Output | `group`: `choice`, `applied`: `list[text]` | `run.numerics`, `autox.options`, `plot.shown`, `session.state`, `done` | Set what a run writes by itself (the data file, the nullclines file, what a batch run makes of its data), by the output group's option keys; a path can be picked in the file dialog. |
| `events.subscribe` | `events`: required list (plot.series, plot.shown, nullcline.curves, direction_field.field, plot.marks, animation.frame, autox.info, autox.options, autox.script_runs, run.numerics, window.list, recording.player) [of choice, at most 256], `encoding`: optional choice (json, f32), `diagram`: optional boolean | `v` / panels | Subscribe to events | `subscribed`: `list[text]` | `session.state`, `done` | Send the heavy data events named (the list of heavy events the program offers) from now on, each at the end of this command; encoding f32 sends their value arrays as base64 float32 (what is left out stays as it was); diagram says whether autoX's diagram points are sent. |
| `events.unsubscribe` | `events`: required list (plot.series, plot.shown, nullcline.curves, direction_field.field, plot.marks, animation.frame, autox.info, autox.options, autox.script_runs, run.numerics, window.list, recording.player) [of choice, at most 256] | `v` / panels | Unsubscribe from events | `unsubscribed`: `list[text]` | `session.state`, `done` | Stop sending the data events named. |
| `update.due` | none | `c` / tools | Update check due | `due`: `boolean` | `session.state`, `done` | Whether the check for a newer release is due now: the setting is on and none began today (UTC). When it is, the check is recorded as begun. The page asks once when it opens. |
| `update.report_failure` | `reason`: required text (max 1024 bytes) | `c` / tools | Update check failed | `logged`: `boolean` | `session.state`, `done` | The page's check for a newer release failed: the log says why at INFO; nothing is shown. |
| `update.download` | `url`: required text (max 1024 bytes), `name`: required text (max 1024 bytes), `size`: required integer [at least 1, at most 536870912], `digest`: required text (max 1024 bytes), `version`: required text (max 1024 bytes) | `x` / tools | Download update | `downloaded`: `boolean`, `bytes`: `integer`, `ready`: `text` | `job.computing`, `job.progress`, `job.stopped`, `session.state`, `done` | Download the release file the release list named for this installation, from GitHub's file hosts only, over the system's HTTPS: no more than its size, refused if its size or sha256 digest differs, into a folder the program makes and removes. Then a portable copy's program is swapped in (ready: restart) or an installer's file is kept (ready: install). Progress comes as job.progress; Stop ends it. |
| `update.pending` | none | `c` / tools | Kept update | `pending`: `boolean`, `version`: `text` | `session.state`, `done` | Whether an update's installer file was kept by an earlier download (Later): it is checked again against its recorded size and sha256 and offered only when it still is that file; one that is not is removed and the log says why. The page asks once when it opens. |
| `update.discard` | none | `c` / tools | Discard kept update | `discarded`: `boolean` | `session.state`, `done` | Remove the kept installer file: the page found it is not newer than this program. |
| `update.restart` | `save`: optional boolean | `d` / tools | Restart to update | `restarting`: `boolean` | `done` | After a portable copy was updated: ask the leave question Quit asks, then start the new program, reopening the model or session saved, and quit. Only the window and the browser page restart. |
| `update.install` | `save`: optional boolean | `d` / tools | Install update and quit | `restarting`: `boolean` | `done` | After a download that kept an installer's file: ask the leave question Quit asks, hand the checked file to the system's installer (msiexec for an .msi, which starts the program again at its end, reopening the model or session saved and with --browser in the browser page; the software installer for a .deb, which only installs: no shell, no sudo) and quit. |
<!-- registry:end -->

## Startup

1. `hello`: protocol version (4), `about` (Help > About xppautX's lines, from core/xpp_about.cpp: an array of lines, each an array of parts `{"text":...}`, with `"url"` too when the part is a link (`https:` or `mailto:`); the first line's text is `xppautX <version>`; a blank line is `[]`), `quit` (File > Quit's question as the core asks it, W110: `question`, `recording` (the question while a recording is in progress), `restart` and `install` (an update's own leave questions, W691: each `question` and `recording`, the words the core asks `update.restart` and `update.install` with while idle), `choices` (`["Save session","Don't save"]`) and `keys` (`sd`), for a client that asks it itself while a command runs: `quit` with `save` below), window title, the three main menus
   every command's kind and
   whether it is a step (`commands`): see "Action kinds"; the limits the
   core keeps to (`limits`) and the initial window names (`window_names`): see
   "Shared limits and ids"; every file format's name as written, lowercase and without the dot (`file_formats`: `dat`, `csv`, `csv.gz`,
   `npz`, `pdf`, `svg`, `gif`, `ppm`; a choice that is one of them is shown by its name, every other choice capitalised); what joins the groups of a command's full name (`menu_separator`, ` › `: a client that names an item of a `menu_choice` row joins it the same way); the user's keymap (`keymap`: "Keymap").
2. `window` `create` for the named main graph.
3. `session.state`, then `done` (the answer to `session.get_state`, which the program runs first).

A client that draws sends `events.subscribe` next (see "The plot as data").

### Start screen (W232)

A program started with no file (the Start menu, the Dock, a launcher; a
folder instead of a file too) has a session with **no model**. `hello` then
carries `start`, and has no `window` or `session.state` after it (`done` instead);
a `hello` of a loaded model has no `start`, so a client shows the start
screen exactly while `hello.start` is there. Nothing is asked until the
client sends `session.open_model` (the start screen's button, File > Open model):
its `file` ask (title `Open model`, `wild` `*.ode *.odex *.snapx *.recx`)
answered with a file loads that model (a new `hello`), and cancelled leaves the
start screen: no error, the program keeps running.

`start`: `{"path": the state.json file ("" when there is no config folder),
"limit": how many models are kept, "recent": [{"path": absolute path,
"missing": the file is no longer there}, ...], "examples": {"folder": ...,
"names": [...], "reason": ...}}`, newest first. A recent model
that is missing is listed as missing, never dropped; opening it is an
ordinary `session.open_model` that fails with the file named. When `state.json` cannot be
read (a relative or repeated path, a control character, a path or a file
longer than the limits, more entries than `limit`, any other bad value), `recent` is `[]` and
`start` carries the common error fields (`error`, `file`, `line`, `col`,
`source`, `field`: "Errors"); nothing of the file is used and the next Open
model leaves it as it is (it is shown once more, as an error, and the model
still opens). The file is the program's, in the per-user config folder
beside `settings.json` ("Settings and state", above): its
`recent_models`, absolute paths newest first; a model is
put first when it is opened from Open model (the dialog, a path, a recent
entry), from the command line or by the OS (a `.ode` is listed by the `.odex`
it converts to), and not while a recording plays or in `--silent`.

`examples` (W233): the bundled models. `folder` is `examples/` beside the
program (found from the executable: Windows, Linux `/proc/self/exe`, macOS the
`.app`'s `Contents/Resources`; no other place is searched, so a build run from a
source checkout has none), `names` the `.odex` base names in it, sorted, at most
100, and `reason` (only when `names` is empty) says why: the program's folder is
unknown, there is no examples folder, or it holds no `.odex`. The page shows
the reason. `{"cmd":"session.open_model","example":"lecar.odex"}` opens one: the name must be
in `names` (a path, `..`, a link or any other name is the error "is not one of the
bundled examples"), the example is copied into `examples/` of the config folder
(an installed folder is read-only and a model writes beside itself), asking the
Replace question of every save when a copy is there (declining ends the command
with no change), a message says where the copy is, and the copy is opened by the
`session.open_model` below.

Open model has one owner, `session.open_model` (without a file, it asks
for one with the dialog), so the start screen's button, a recent entry
(`recent`, its place in the list), File > Open model and the OS's open-documents
event after the start all reach it. A session with no model refuses every other command with the error
"No model is open: open one first (Open model)", ending in `done` like any
command, except `session.quit` (no question: there is nothing to save), `run.stop`,
`help`, `answer`, `keymap.*`, `events.*` (accepted, nothing to send) and `settings.configure` and `settings.reset` of the user's settings (scope user, the default: the page's theme and panels work on the start screen; scope folder needs a model and is refused).
`--silent` with no file is the error "no model file was named", exit 1.

### A model that does not load

When the model does not load (a line the reader does not understand, a
formula that does not compile, a name given twice, a value an `@` option
refuses: a color that is none, an unknown variable, a word where a
number goes, ... at the option's line, W119), the server sends one
`error` event instead of `hello` and exits with status 1 (W63c). The log
(stderr, the page's `session.log` event) says it once, at its place
(`file:line:col: what`, "Errors" below), after the warnings the load
logged about the lines before it, each at its own line; the event is
the same as values ("Errors"):

    {"ev":"session.error","error":"Premature end of expression\n-X+A*\n    ^\nERROR compiling X'","file":"bad.ode","line":3,"col":0,"source":"x'=-x+a*"}

- `file`: the file the problem is in, as the server was given it, or the
  file the model includes (`#include`) when the problem is there.
- `line`, `col`: where, both from 1; 0 when not known. An .ode problem
  has its line (a statement continued with `\` is at the line it starts
  at) and column 0; an .odex one has both. A problem of the whole model
  (no equations, too many boundary conditions) has line 0.
- `error`: what is wrong, the error and warning lines logged about that
  line, joined with `\n` (a formula and a caret under where it stops
  making sense are two of them).
- `source`: line `line` of `file` as written ("" when `line` is 0).

In browser and window mode the server keeps serving after the exit, so
the page gets the event (and `exit` after it) whenever it connects.
`xpp::load_model` (core/model_load.h) returns the `xpp::Error` of a load
that fails.

### Errors

Every error is one value, `xpp::Error` (core/xpp_error.h, W140): what
failed and where, the place being the file, its line and column from 1
(0 when not known) and that line as written. It is reported one way
(`show_error`, core/xpp_ui.h; a load's by `load_model`), rendered one
way as text for the console, the log and `--silent` (`Error::text()`:
`file:line:col: what`, leaving out what is not known, `line N: what`
with no file), and sent as one shape: the `error` event (a model that
does not load, above), a `session.message` with `error`, and a failed `file`
event (`ok: 0`) carry the same five
fields, always all of them, and `field`:

    {"ev":"session.message","error":"it is for 3 parameters, the model has 12","file":"bad.par","line":1,"col":0,"source":"3   Number params","field":""}

A command line is checked before it runs (W493): text that is not valid JSON
is a `session.message` error `the command line is not valid JSON (at character N)`
(`is nested too deeply` and `has text after its value` the other two), and a
command's argument that is not the kind the command reads (a string or an
object where a number goes, a fraction where a whole number goes) is a
`session.message` error naming the command and the argument, `autox: argument "label"
must be a number, not "x"`; the command does not run. `true`, `false` and
`null` are accepted for a flag (1 and 0).

- `error`: what failed, as the user reads it (one line or several).
- `file`: the file it is in or about, as the command was given it (a
  name in the model's folder, or a path); "" when none.
- `line`, `col`: where in it, from 1; 0 when not known. A `file` with
  `line` 0 is one the command could not read (File/Import XPPAUT session state, a parameter
  or IC file, a table, autoX's files, a session or recording, W118): web2
  offers to add it to the model's folder under its own name and run the
  command again.
- `source`: line `line` of `file` as written, when it could be read;
  "" otherwise.
- `field`: the value field the error is about, as the page keys it
  (`par:gca`, `ic:v`, `num:dt`, `bc:0`: the kind, then the name in lower
  case or the `index`), "" when it is about none. A `set` of several values
  that refuses one sends it (W131), so the page shows the error on that
  field and not on the first value's.
- `action` (only when the core offers one): what the user can do about it,
  `{"label":LABEL,"commands":[COMMAND...]}`, the commands ordinary ones a
  client sends in order when the user picks it (so a recording and the
  session record them as any other steps). W260: an integration a failed
  exact Jacobian stopped (an exact derivative not finite where the
  right-hand side is: `sqrt` or `log` at 0, `1/x` at 0, a power of a base
  at most 0) is the error at the equation's line, naming the variable, the
  time and the state, offered with `"label":"Switch to differences and
  continue"` and the commands
  `{"cmd":"set","kind":"num","name":"jacobian","text":"difference"}`,
  `{"cmd":"run.continue","until":END}`, END the end the run was going to (a run
  going forward only, Continue's own condition): the run goes on from where
  it stopped, with differences. Nothing switches without them. web2 shows
  the action as a button on the error. An equilibrium or the adjoint a failed
  exact Jacobian stopped is the same error, with no action yet. W275: an
  autoX run one stopped (`autoX stopped: ...`, at the equation's line, with
  the continuation parameter's value) ends as a Stop ends it: the last
  converged point is stored as an end point (EP) with its label, and
  `autox.info`'s `stop.why` is `jacobian`. Its action has the same label and
  the commands `{"cmd":"set","kind":"num","name":"jacobian","text":"difference"}`,
  `{"cmd":"autox.run","kind":K,"label":N}`, K the run's kind, N the end point's label (no
  action when the run stored no point to restart from).

web2 shows `file`, `line` (and `col`) under the error's text in the
error dialog, with `source` and a caret under `col` when there is one,
and writes the error in Messages and the status line as the console
does (`file:line: what`).

Every error has its place (W140b; `tools/errorcheck.py` fails one made
without it):
- read from a file: the file and its line (a table file, a values file, an
  `.ani`, a data file a curve fit reads, autoX's files, a session or a
  recording), or line 0 when it cannot be read at all;
- caused by a model line, when the model loads or when it runs: that line
  (a table file a `table` line names that cannot be read; a variable an
  equation makes NaN or out of bounds; a DAE that cannot be solved, at its
  `0=` line; a CVODE failure, at the equation of the variable its error
  test or corrector failed at);
- from a command (a protocol command, a key's computation): in a recording's Play the
  `.recx` and the step's line; a command the user gave has no file, and
  the error says which command (`where`, in the log).

### Our files: all or nothing

Loading one of xppautX's own files is one operation (W125, core/xpp_io.h
`read_lines`, its comment listing every reader): the whole file is read
into a value and every line and value checked, then the value is applied
in one step, or, at the first line that is wrong, nothing is applied and
the error names the file, the line and the line as written. The same for
a file of values (`set.load_file`: an `.odex`'s defaults or one of its sets, or an XPPAUT `.par`, `.ic` or `.set`), XPPAUT's set file (`.set`: File/Import XPPAUT session state, `--convert --statefile`), a parameter file (`.par`)
and an initial-conditions file (`.ic`: `value.import_file`, Initialconds/File, `--convert --statefile`), a session file's members (`.snapx`, "Session
files"; the members are options files too), and a recording (`.recx`, "Playing a recording"); a model's
internal set (File/Apply set, `set.apply`) checks every item before it applies one,
a bad item an error at the `set` line. Strict: a line that is not one of
the file's, a key given twice or missing, a number that does not read
(`1e999` too), a value out of range (a method's or a Poincare map's
number, a boundary condition longer than its room) and a line after the
last the file holds all refuse the file; a file of ours is never read in
part. A file that cannot be read at all is the error with line 0 (above).

**One format version** (W529, Discussion #415 decision 9): the protocol (`hello.protocol`) and every file of ours
carry one number, 4 (core/format_version.h), and each reader takes exactly that version. A model (`.odex`, an imported
file too) starts with the statement `version 4`; an animation (`.anix`) with `version: 4`; `settings.json` and a session's `session.odex` (and a recording's header) start with the statement `version 4`; `settings.json` the member `"version": 4`;
a recording (`.recx`) has it in its header. A file with no version, or with another one, is refused as any bad file is,
at its first line, naming both versions (`version 3: this program reads model files of version 4`): there is no
upgrader and no older reading. The repository's own files were migrated once by tools/migrate_w529_version.py; the
number goes back to 1 when the formats settle.

User text is quoted in every such file and a choice never is (W490): a
name, a label, a title, a key, a path or a formula the user wrote (a
window's or a curve's name, a recording's model, a set's name in a `.odex`:
`set "hopf" { ... }`) is a string in double quotes even when it is one word,
and the reader refuses it bare, at its line and column; a choice, a number,
`true` or `false` and a name of the model's own (`method: runge_kutta`,
`xp: v`) are bare words, and the reader refuses one in quotes. The protocol's
JSON strings need no such rule: a string is always a string.

## The command rows of hello

`hello.commands` is the one list of commands: every registry row of the "Typed command registry" above
(`arguments` is present even when empty) and the few protocol lines that are not registry commands
(`answer`, `file`, `set`). The page's menu bar, Search commands, argument forms, quick-access toolbar,
keymap editor and keyboard help are all made from these rows; nothing on the page lists a command by hand.
A registry row has:

| field | meaning |
|---|---|
| `cmd` | the command's name (`run.initial`): what the protocol, recordings, the keymap's bindings and pins call it; never renamed |
| `label` | the command's one name, in plain words (`Save session`): sentence case, no mnemonic letters, no listed choices, unique among the rows. The menu bar, buttons, tooltips, the status line, the palette, the keymap editor, the shortcut list, a recording's step labels and the manual's command names are all this text, never written apart |
| `menu_path` | where the page's menu bar places it: one of File, Run, Analysis, Plot, Data, autoX, Windows or Help, then the submenus above the item (`File/Sets`); the label is not repeated in it, and the palette matches both |
| `menu_choice` | present when the menu shows the row as a submenu named by its `label`, with an item per value of this choice argument (`model.export`'s `language`, `data.export`'s `format`: File > Export > Model as > Python); an item sends the command with that value, no form, and what is still missing (the file) is asked as for a script. Search commands lists each item (`File › Export › Model as › Python`). The arguments stay as they are: scripts, recordings and clients send the command as before |
| `menu_fixed` | present when every item of that submenu sends one more argument, `{argument, value}` (`data.export`'s `target`, `table`: File > Export > Data as writes the table and asks nothing but the file); a place that knows another value (the table's Only output columns, the plot's curves) sends its own. The command's argument stays for scripts, recordings and clients |
| `pick` | present (`true`) when the command run with none of its arguments picks a point on the diagram (autoX's Grab): the page sends the row at once, its form left out |
| `description` | one sentence |
| `category` | `run`, `files`, `analysis`, `plot`, `tools` or `panels` (the commands the page opens from a panel or the title bar: Source, the Values panel's sets, Keyboard shortcuts, Record and Play) |
| `kind` | `c`, `v`, `s`, `d` or `x`: what the command needs ("Action kinds") |
| `default_keys` | the key that runs it (`"Ctrl+O"`: Ctrl, or Cmd on macOS); only the frequent commands have one. A key is one key press, never a sequence; any command can be bound to a key in the keymap |
| `arguments`, `groups`, `result`, `events`, `file_mode`, `file_wild` | the typed arguments the common form is made from, what the result holds, the events the command sends, and the file picker's mode and filter |

A command with no arguments runs at once; one with arguments opens one form, the same for every command
(each argument by its type: a choice a select with its names' labels, a boolean a checkbox, a window a pick of
the open windows, a name a pick of the model's names, a file the picker, a color the color field, a list or a map rows).

## Settings and state

Two files in the per-user config folder (`XPP_CONFIG_DIR` overrides it; the
folder itself is `%APPDATA%\xppautX`, `$XDG_CONFIG_HOME/xppautX` or
`~/.config/xppautX`, `~/Library/Application Support/xppautX` on macOS), both
JSON with `"version": 4` (W790, [#870](https://github.com/MuhammadMoustafa/xppautX/issues/870),
Discussion #873, core/xpp_settings.h; `Settings` and `State` are the owner's
structs). The words: *options* are a model's, *settings* are the user's, *state*
is what the program records itself.

- `settings.json` (JSON with comments, `//` and slash-star): the groups
  `general` {`threads` (`"auto"` or a whole number), `log_level` (a word of
  error, warn, info, debug), `log_to_file` (true: the log goes to `.xppautx/xppautx.log` in the model's folder; false: stderr)}, `colors`
  {the eight diagram colors, each a name or `"#rrggbb"`}, `keymap` {`bindings`,
  `pinned`: "Keymap" below}, `page` {`theme` (`system`, `light`, `dark`),
  `dock_hidden` (true or false), `dock_width` (`null` or 288 to 800), `folds`
  (a list of section ids)}, `updates` {`check_for_updates`}. A group or key
  the file does not have is an error at its line; a value of the wrong kind,
  out of its limits or not a choice is an error at its line and value.
- `state.json`: `recent_models` (at most ten absolute paths, newest first:
  "Start screen"), `last_update_check` (a UTC time, `""` for never),
  `outside_paths` (the "Allow always" answers: `model` and `path` each).
  Written whole by the program, never edited by hand.

Both files load all or nothing: a bad value is an error naming the file, its
line and the value, and none of that file is used; a missing file is the
defaults. A change (`settings.configure`, `settings.reset`, the keymap
commands) edits the one value in place, keeping the file's comments and
layout, and the whole file is checked again before it is written (temp then
rename); a bad file is never overwritten.

**A model's folder** (W791, #871) keeps what the program makes for the model in
`.xppautx/`, made only when something needs it (a read-only model folder is
an error naming it, never a fall back elsewhere); nothing else is written there (no
`.gitignore`: what a repository ignores is its owner's choice):

- `settings.json`: the same syntax and the same reader as the user's. Its keys go on
  top of the user's one by one (a list, `bindings`, `pinned` or `folds`, replaces
  the user's whole), and they are what the model runs with: hello's `settings`,
  `settings.get`, the thread count and colors a load takes. `updates.check_for_updates`
  is an error at its line there: a folder's file must not turn the update check on
  or off. A bad file is an error at its file and line and none of it is used; a link
  or a folder in its place, or a file over 256 KiB, is refused. `settings.configure` and
  `settings.reset` take a `scope` (`user`, the default, or `folder`: this file, made in `.xppautx` when it
  is not there; the folder is the session's, never a path the page sends), and `settings.get` with
  `scope` user gives the user's file alone, else what the model runs with, plus `sources` (`group.key` to
  `user` or `folder`; a key in neither is the default), `file`, `folder` and `threads_max`; hello's
  `settings` carries `groups` and `rows` (group, key, kind, choices, help, in_folder) for the Settings window
  (File > Settings, `settings.open`; Help > Keyboard shortcuts, `keymap.edit`, opens it at Keymap).
  `settings.open_file` (`scope`) opens that file in the system's opener (`xdg-open`, `open`, ShellExecute): the path is
  the program's own, a file not there yet or a link in its place is refused, and no path is an argument.
- `xppautx.log`: the log, when `general.log_to_file` is true (the program's start
  reads it with the folder's file on top, for the model the command line names; with
  none, the log stays on stderr). A process empties it only when no other xppautX holds
  it open; otherwise it appends. `log_file` is no setting any more: a settings.json that has
  it is an error at its line.
- `tmp/`: autoX's scratch folders (`xppautoX-<pid>-<N>`), made when a run or a
  restored session first needs one and removed when the program exits; a start removes
  those of a run that was killed. A recording's replay makes its working and copies
  folders in the `.xppautx/tmp` of the recording's folder (what the replay's model writes
  lands in its working folder; the model's own autoX scratch stays in the system's temp
  folder, the replay being a scratch folder itself). A model with no folder (none loaded), and an
  update's download, use the system's temp folder.

The settings and the log follow the model that is open: every load that keeps a model (the
program's start, File > Open model, Reload, a session or recording, `--server`'s) reads the
new model folder's `.xppautx/settings.json` on top of the user's, a bad one being that load's
error (the model before stays), and with `log_to_file` moves the log to the new folder's
`xppautx.log` (the old file closed). A recording's replay leaves both alone.

`settings.configure` (group, values, scope): some values of one group of `settings.json`, `values` a map of each key to the value as
JSON text (`"dark"`, `300`, `null`, `true`, `["par"]`, `"auto"` for the threads). All are checked, then written in one step: a wrong
value, a key the group does not have, or the `keymap` group (its own commands) is an error that writes nothing. The answer is the
group and the values it has now, as sent. The page's theme, the Values panel's dock and its folded sections are kept here:
hello carries them as `settings` (`{"ok", "path", "page": {theme, dock_hidden,
dock_width, folds}}`, with the error fields when the file is bad; the page then
shows the defaults and saves nothing over the file), and the page sends one
`settings.configure` for the page's values it changes. Each key's label, help and limits are hello's `settings` rows, the one table.

## Keymap

The keys are the `keymap` group of `settings.json` (W211, #265,
core/xpp_keymap.h): `bindings` (a command id with its keys, `[]` for none) and
`pinned` (the quick-access commands, in order). They hold only the user's own
differences from the command table's keys. `keymap.get`, `keymap.set` and
`keymap.reset` read, replace (checked whole, then written) and clear them; a
bad file is an error with its file, line and value and the defaults are shown
marked, and `keymap.set` refuses to write over a bad `settings.json`.
The keymap lives in the config folder's settings.json (above): nothing the file
says names another. The folder is made by the first save. The window and the
browser page both read and write it through the `keymap.*` commands, so they
never disagree.

    {
      "version": 4,
      "pinned": [
        {"name": "Reload", "steps": ["session.reload_model"]},
        {"name": "Figures", "steps": ["run.initial", "plot.export --format pdf"]}
      ],
      "bindings": {
        "session.reload_model": ["Ctrl+B", "F9"],
        "session.save": []
      }
    }

- `pinned`: the pins, in order (W775, [#855](https://github.com/MuhammadMoustafa/xppautX/issues/855)): each `{"name", "steps"}`, the name unique (1 to 64 bytes, no control character), the steps one to 8 command values (below) the page runs in order, one ordinary command each, through the batch runner File > Export > Several uses (no command of the core runs a pin: a recording holds the steps as the commands they are). A pin of one step is a toolbar button for that command, and bound as its command is. A pin of several steps is bound like a command, in `bindings`, by the id `pin "Name"` (the name quoted as JSON text), through the one binding table: the same key grammar, reserved keys and clash check (a key another command has is refused with both named), listed in `hello.keymap.commands` with its keys and run from its key as the pin's toolbar button runs it; the binding must name a pin of several steps the same file has, and `keymap.set` sends the pins and their bindings together. A step that would ask for its file takes the model's output name in the model's folder (a step with no output name and no `--file` is refused by the page); `--file` names the file. `keymap.set` sends `pinned` as the names in order and `steps` as name to steps (a name only `steps` has is added at the end), `keymap.get` answers both, and `keymap.check_step` (`step`) reads a command value as a step would be, answering `run` (the command that runs it) or the error, writing nothing. hello's `keymap.pinned` is the list of pins.
- `bindings`: a command value to its keys; for a bare command name these replace the table's `default_keys`, `[]` is no key, and a command not named keeps the table's keys.

**A command value** (W772, #852) is a command with fixed argument values, written as the `--server` text command is, in one string: the command name, then `--argument value` words in the row's own argument order, single values only (no list or map), a choice bare and any text quoted with JSON escapes inside the string. `"model.export --language python": ["Ctrl+E"]` binds the item File > Export > Model as > Python; the bare `"model.export"` still opens the command's form. The text is read by the one text-command reader (core/command_text.cpp, `read_value`) and checked as the command checks its arguments (no model, no path argument: a binding never names a file); a value that is not written as the reader would spell it (another order, extra blanks) is refused with the spelling to write. A command whose file is required and not given is run with the file picker, as a submenu item does. Any command and any fixed arguments may be named, not only a `menu_choice` item; a key runs the value only when it is pressed, through the path a click on the item takes. A model's buttons name the same value ("Buttons").

A key is one key press, never a sequence or chord (W536: no letter sequences
and no XPPAUT key preset; a key with a space is refused): the
modifiers in the order `Ctrl+`, `Alt+`, `Shift+`, `Meta+` and then one key: a
capital letter, a digit or other printable ASCII symbol, `F1` to `F24`, or
`Enter`, `Escape`, `Tab`, `Backspace`, `Delete`, `Insert`, `Home`, `End`,
`PageUp`, `PageDown`, `ArrowLeft`, `ArrowRight`, `ArrowUp`, `ArrowDown` or
`Space`. One spelling per key (`Ctrl+Shift+S`, never `shift+ctrl+s`). A key
has at most 64 bytes, a command at most 8 keys, the file 65536 bytes, its
JSON 64 levels.

**Loading is all or nothing.** The whole file is parsed and every value
checked, then it is applied in one step; a file with any of these is an error,
shown with its file, line, column and the line as written, and nothing of it is
applied: not valid JSON, text after the value, nesting too deep, a NUL byte,
a file over the size limit, an unknown top-level option, an option or a
command twice, an unknown command id or a shortcut-layer row, a value of the
wrong type, a malformed key, a key with a space (a sequence), a reserved key, a command
with too many keys, two commands or values on one key (refused with both named), a pin without a name, a name twice, a pin with no steps or more than 8, a binding or a step that is no command value (an unknown command or argument, a value the command refuses, a list or map, another spelling: the error names the value), a `preset` (an unknown option).
The effective map is checked: the keys of the commands the file leaves alone are
the table's. A missing file is all defaults and no error; a bad one never
falls back silently.

**Reserved keys** are the page's and the system's: `Alt+F4`, `Ctrl+W`,
`Ctrl+Q`, `F11`, `F12` and the browser's tab, window, address and reload keys
(`hello.keymap.reserved`, core/xpp_keymap.h). No command is bound to one and
the page never calls `preventDefault` on them.

`hello.keymap` and the `keymap.changed` event's `keymap` are one object, the load's
result as the page keeps it:

| field | meaning |
|---|---|
| `ok` | false when the file could not be loaded |
| `error`, `file`, `line`, `col`, `source`, `field` | only when `ok` is false: the common error shape ("Errors"), at the file's line (an unreadable or oversized file at no line) |
| `path` | the settings file ("" when the system names no config folder) |
| `pinned` | the user's pins, [{`name`, `steps`}...] (`[]` when `ok` is false) |
| `reserved` | the keys no command may take |
| `limits` | `keys` (per command), `key_bytes` |
| `commands` | [{`id`, `keys`, `source`}...] for every command but the shortcut-layer rows: the effective keys, and whether they are the table's (`default`) or the user's (`user`); then one entry with `source` `user` for each bound command value with arguments (`id` is the value) |
| `values` | [{`value`, `run`}...] every bound or pinned command value with arguments, and the command a client sends to run it (`run`: `{"cmd": "model.export", "language": "python"}`, with `file_picker` when the command needs its file asked for) |

When the file is bad, the page gets that error in `keymap` (in `hello`, and in
the `keymap.changed` event `keymap.get` sends) and `commands` are the table's defaults with `source`
`default`: the defaults are what the page shows while the error is up, marked
by `ok: false`, never presented as the user's; no `session.message` event is sent for a
load (the page shows the error once, from `keymap`). `set` replaces a bad file
whole; `keymap.reset` removes it.

`keymap.set`'s `bindings` and `pinned` are the parts of the user
map as the file holds it; a part left out stays as it is. The whole map is
checked by the same pipeline as the file, and an error is the `done` error
whose `file` is `the keymap sent` and whose line and `source` are in the map
as written out, the file untouched. The file is written through
`xpp::Writer` (a temporary file beside it, then a rename), one binding to a
line. A `keymap.set` or `keymap.reset` that cannot write or remove the file
is the `done` error naming it.

## Commands (client to server)

### Run, initial conditions and boundary values (W521)

The run, initial-condition and boundary-value operations are registry
commands (the generated table above lists their arguments, results and
events); the old forms (`continue`, `steady`, `abort`, `set` of an initial condition
and of the numerics the commands took) are gone. Navigation keys resolve through the keymap to registry commands, and the page's
argument form supplies typed values. Imported XPPAUT user buttons call their
leaf operations through `button.run`. A run's `done` says
`completed` or `ended_early` (an event's `arret`, a section that stops it,
`/`) with the rows stored and the time reached; an error ends it as an
error with its place, and a stop (`run.stop`, Escape) as `job.stopped`.

- `run.initial`, `run.last`, `run.old`, `run.shift`, `run.backward`: a
  trajectory from the initial values, the last state (which overwrites the
  initial values; `reset_integrals` starts an integral-equation method's
  integrals afresh, else they go on), the initial values as they stand (the
  DAE guesses are not refreshed), the last state with the clock going on, and
  the initial values backward in time. `run.last` and `run.shift` need a prior
  solution. No run while the data table shows a Fourier or histogram result.
- `run.continue` (`until` or `extra`, at most one; neither: another Total)
  appends from the current core time. The additional duration must be
  positive, with finite times and counts; it requires a prior trajectory and
  a positive Dt. Continue honours Store every N steps: the end is rounded up
  to the output grid (Dt times N; N times 1 for a map; a value within 1e-6 of
  a grid interval of a grid point counts as on it) and is at least one
  interval after the current time; the end reached is `end_time` and the
  `time` of the `session.state` that follows. `hello.continue.grid_tolerance` carries
  that 1e-6.
- `run.steady` (`decimals` 0 to 15, `hold`, `maximum`, all required)
  starts a new trajectory from Initial. Hold is at least one positive Dt,
  maximum at least hold. Ordinary trajectory output is required (no
  Poincare, histogram or FFT). All state doubles are compared rounded to
  fixed decimal places at every configured Dt; changed digits reset the hold.
  Store every N steps is temporarily 1, then restored along with Total.
  `hello.steady` supplies `max_decimals`, `default_decimals` and
  `default_hold`. The result and `state.steady` have `status` (`settled`,
  `limit`, `stopped`, `failed`), `decimals` and `time`. A steady run is not
  bounded by Total storage: when the store is full it keeps every second row.
  `settled` is not an equilibrium certificate.
- `run.range` and `run.double_range`: one run for each value of a parameter
  or variable (two: together, or each with each); every argument left out
  takes the session's current range option (the model's `sweep` options
  made it), so `{"cmd":"run.range"}` is the range the options describe.
  `done` says `runs_completed` (`grid_points`) and the rows (`total_steps`)
  they stored.
- `initial_conditions.set_dae_guess` sets the initial guesses of the algebraic variables from
  formulas (`guesses`, a map by name; none given keeps them) and returns the
  values now used. `run.shoot` (`manifold_index`, from 1) runs from a
  manifold the equilibria's shooting found.
- `run.configure` sets the integration's numerics, all given at once and all
  or nothing (an order the options keep, as `min_step` at most `max_step`,
  is judged on the result): `total_time`, `start_time`, `store_from`, `dt`,
  `method` (the key of the method table), `store_every`, `state_limit`,
  `stop_at_limit`, `delay`, `relative_tolerance`, `absolute_tolerance`,
  `min_step`, `max_step`, `eul_tol`, `eul_iter`; and, named by the option table's own names,
  the method's own: `vmaxpts` and `autoeval` (the Volterra
  method), `bandlo` and `bandup` (CVODE: giving one makes the system banded),
  `delay_real_guess`, `delay_imaginary_guess` and `delay_grid` (a model with
  delays). One that does not apply to the method or the model is an error
  naming it, judged after the call's `method` is set, and takes the whole call
  back. It is one value-undo step, and `set` of `kind` `num` refuses the keys
  above (it keeps the other numerics).
- `initial_conditions.set` (`values`, a map by state name) sets initial values; `initial_conditions.set_by_formula`
  (`variable`, `formula`) sets one from a formula, or an array range
  `u[1..5]` from a formula reading `[j]` as the element's number;
  `initial_conditions.set_by_array_formula` (`name`, `size`, `formula` of `t`, the offset) sets `size`
  states from `name` on; `initial_conditions.import` (`file`) reads a file of the model's folder
  (one number per differential equation), all or nothing;
  `initial_conditions.set_from_data_row` (`row`) makes a stored row the initial values. None
  runs anything. `set` refuses `kind` `ic`.
- `run.from_point` (`coordinates`, a map by the two states the graph `window` plots)
  and `run.from_every_point` (`x` and `y`, the clicks' coordinates as lists, at
  most 256) run from the points in plot coordinates (Initialconds' Mouse and
  mIce); the first run empties the store, mIce's runs add up and ignore the
  state limit. A graph that does not plot two states against each other is
  an error.
- `boundary_value.solve` (`show`), `boundary_value.solve_periodic` (`frequency_parameter`,
  `section_variable`, `section`, `show`), `boundary_value.solve_range` (`parameter`,
  `start`, `end`, `steps`, `cycle_color`, `side` `start` or `end`, `movie`;
  left out: the session's) and `boundary_value.configure` (`max_iterates`, `tolerance`,
  `epsilon`). A failed shoot is the error, with the iterate it failed at.
- The `analysis.*` commands (W525) analyse the stored data and set what the
  analyses use; an argument left out keeps the session's option, and a refusal
  says what the data or the option lacks. `histogram.compute` (`column`,
  `bins`, `low`, `high`, `condition`), `histogram_2d`, `autocorrelation`,
  `cross_correlation` (`lags`, `method` `direct` or `fft`), `spectral_density`
  (`type` `spectral_density`, `cross_spectral_density` or `coherence`; `window_length` 2 or more and at
  most the stored rows; `window` `square`, `parzen`, `hamming`, `bartlett` or
  `hann`), `fourier_series`, `power_spectrum` and `statistics` read a `column`
  (a name, `T` included), show their result in the data table (not
  `statistics`) and say how many bins, lags, points or harmonics it has;
  `reload_histogram`, `load_stochastic_run`, `load_stochastic_mean`,
  `load_stochastic_variance`, `adjoint_load`, `adjoint_load_orbit` and
  `adjoint_load_interaction` show a data set again, an error when there is none.
  `stochastic_integrate` (`trials`, the runs: the Range options' steps plus one)
  keeps the runs' mean and variance. `fit_curve` fits `parameters` (and initial
  values) so that `variables` follow `data_columns` (the file's column numbers,
  2 or more) of `file`, a file of the model's folder with `points` rows of
  `columns` numbers; it says whether it `converged` and the values found, which
  stay set. `lyapunov_exponent` takes `range_over_parameters` and then
  `run.range`'s arguments. `adjoint_compute` needs a stored periodic orbit,
  `adjoint_interaction` the `couplings` by differential equation (an equation left
  out keeps its coupling), `adjoint_configure` the iterations and tolerance and
  `adjoint_range` whether the next range also computes the adjoint.
  `poincare_map` (`type` `none`, `section`, `max_min` or `period`; `variable`,
  `section`, `direction` `negative`, `both` or `positive`, `stop_on_section`),
  `phase_space_torus` (`mode` `all`, `none` or `choose`, `variables`, `period`
  above 0) and `color_coding` (`mode` `none`, `velocity` or `variable`,
  `variable`, `low` and `high` together, a graph `window`; without limits the
  range of the stored data) set the Poincare map, the folded variables and a
  graph's coloring. `table.edit` (`name`; for a table of a formula `formula`,
  `points`, `x_min`, `x_max`, `auto_evaluate`, for a table of a file `file`) and
  `table.show` act on the model's lookup tables. The model's
  `@ postprocess` is the analysis command it names; the `browser` command no
  longer takes `postprocess`.
- `run.stop` stops the running command where it is; the reader thread acts on
  it the moment it arrives, so it has no `done` of its own (the stopped
  command ends with `job.stopped` and `done` status `stopped`); outside a command
  it does nothing. A recorded interruption belongs to a recording step's
  `run.stop`, whose position the player arms before the computation.

A run's files (a range's one file for each run, named `<name>_0000.dat`, `_0001.dat`, ...,
and `--ncdraw` and `--dfdraw`'s) ask before replacing one that is there, as any save does: `replace` ("Saving data") answers it, and
left out, the client does.

`state.time` is the full-precision current core time, independent of stored
float32 plot time. After a steady run, `state.steady` contains `status`,
`decimals` and `time`. Status is `settled` (unchanged digits for the hold),
`limit`, `stopped`, or `failed`. A steady run is not bounded by Total
storage: when the store is full it keeps every second row and stores every
second event from then on, so it runs until it settles, reaches its
maximum, is stopped or fails. This transient result is
cleared when another ordinary integration starts. `settled` is not an
analytical equilibrium/stability certificate. Adaptive solver internal
steps are not comparison intervals.

| cmd | fields | meaning |
|---|---|---|
| `answer` | `id`, `ok` (0/1), plus the kind's fields | Reply to an `ask`. Omitting `ok` means ok. Omitting `id` answers whichever `ask` is currently pending (a client or the recording player can answer without tracking prompt ids). |
| `set` | `kind` (`bc`, `delay`, `num`), `name` or `index`, `value` or `text` | Change a boundary condition, a delay or a numerics value no registry command takes yet (no redraw or run: W69). An option ("Action kinds"): sent during a computation it applies when that ends, never to the run in progress ("Commands during a command"). `text` is what the X11 box takes: an expression for `bc` and `delay`; BCs and delays go by `index` (BC names all read `0=`). `num` sets a main numerics field by its key (`name`: `nullcline_mesh`, ...; "The numerics as data"; the run's and the shooting's are `run.configure`'s and `boundary_value.configure`'s). A numerics value refused is a `message` `error` naming the field (`Numerics: ...`); so is what the command cannot take, nothing set (W116): a `kind` it does not have (`set takes kind delay, bc or num, not "parm"`), a `par` or `ic` (`set no longer takes parameters: send value.set_parameters`), an `index` outside the list, no `value` that is a number and no `text`. Several values in one command: `values` [{`kind`, `name` or `index`, `value` or `text`}...]: all or nothing (W131), every value checked first, the one `message` `error` naming the value that is refused and its `field`. |
| `file` | `op` (`list`, `get`, `put`), `name`, `data` | The model's folder (the working directory) for a client that cannot reach it: `put` writes `data` (base64, at most 64 MB decoded) as `name`, `get` reads `name` back, `list` lists the folder. Answered with a `file` event, then `session.state` and `done`. Names are base names only (see "Files" below). |

### Session, recording, keymap, events and tools (W528)

File > Open model, Reload, Open session, the saves, Import XPPAUT session state, Export
simulation information, Model source, Quit and the state; the recording and
the player; the user's keymap; the heavy data events a client subscribes to;
and the calculator, a source comment's action and a model button are
registry commands (the generated table above lists their arguments, results
and events: `session.*`, `recording.*`, `keymap.*`, `events.*`, `tool.*`);
the old forms are gone and refused as unknown commands. A key, a menu item and
the command do one thing. What the rows leave to say:

- `session.open_model` takes a path (`--server`'s own input only; the page
  and a recording never give one), an example's name or a recent model's
  place in `hello.start.recent` (the page's start screen). The File menu's
  key and the page's Open model button ask for the file with a `file` ask
  instead. It asks first whether to save this session (a `choice` ask, keys
  `sd`; a cancel keeps the session). A `.snapx` loads its saved model, then
  its whole session; a `.recx` is opened with `recording.open`. The result
  names the model now loaded, its variables and its parameters; a model
  that does not load is the `done` error naming the file and line, and the
  session before is kept. On success all windows but the main one are
  destroyed, and a new `hello`, `session.state` and first-start events follow; the
  client subscribes with `events.subscribe` again. `session.reload_model`
  loads the file again with the same questions and keeps the parameters,
  initial data and numerics by name.
- `session.save` saves to the file the session was last saved to or opened
  from (`state.session.file`), asking nothing; with none it is refused and
  says so (the File menu's Ctrl+S asks for a file then, as `session.save_as`
  does). `session.save_as` and `session.save_copy` take a file of the model's
  folder (`.snapx` added); `replace` ("Saving data") replaces an existing file or declines it, and left out asks
  before replacing it. A copy leaves
  `state.session` and `state.changed` as they were. `data` false leaves the
  data table out, true puts it in; left out, it goes in unless it is above
  50 MB, when a `choice` ask (keys `l` leave it out, `s` save it) decides.
- `session.quit` with `save` false ends the session at once, even during a
  computation, asking nothing (a script's and a client's quit; the window's
  close sends it). Left out, it is the user's quit: it stops a computation in
  progress, then asks "Quit xppautX? Save this session first?" (keys `sd`;
  a cancel keeps the session); `save` true is that question answered Save
  session by a client that asked it itself (the page, while a command runs):
  it stops the computation, saves the session and a recording in progress,
  then says `session.bye` and exits. A quit that saves or asks is a command of its
  own and ends with `session.state` and `done` only when it is cancelled.
  With `download` true (the browser page: it has no folder to write into, W796) a Save session
  does not exit: the core writes the session as a copy into its scratch folder (under the saved file's
  name, else the default one), offers it as the pending download and answers `done` with that `file` and
  `quitting` false, like any browser save (W786). The page fetches it once (`/download/NAME`, the page's
  token) and only then sends `session.quit` with `save` false, which ends the session: a handshake, so the
  process never exits while the file is still being fetched, and a page that closes instead ends it by its
  leave. Don't save and Cancel are as without `download`. The desktop window and `--server` do not send it:
  they write the session where it is saved.
- `session.get_state` answers the `session.state` members as its result (and sends
  the `session.state` event); `session.get_source` sends `session.source` and `equations`
  and answers with the source text and the equation lines. Both, and the
  player's controls (`recording.play`, `recording.pause`, `recording.step`,
  `recording.set_speed`), are answered at once, even during a computation,
  each with its own `done`.
- `recording.start`, `recording.stop`, `recording.add_note` and the player
  commands work as "Recordings" and "Playing a recording" below describe:
  `recording.stop` without `file` asks for one; `recording.open` takes a
  `.recx` path (`--server`'s own input only; the File menu's key asks for the
  file) and `play` says whether it starts at once; `recording.seek` runs the
  steps before `step` at once and plays on when `play` is true; a note may
  hold line breaks (at most 4096 bytes).
- `keymap.get` reads the user's `settings.json`, `keymap.set` replaces the
  bindings or the pinned commands given (what is left out
  stays; the keymap is checked whole, then written) and `keymap.reset`
  removes the file; each sends the `keymap.changed` event ("Keymap") before its
  `done`. The user's settings, not the model's: control commands, taken any
  time, never a recording's step.
- `events.subscribe` adds the named events to those the client already gets
  (`encoding` `f32` sends their arrays as base64 float32; `diagram` says
  whether autoX's diagram points are sent; left out, each stays as it was) and
  sends each at once, at the end of the command; `events.unsubscribe` stops
  the named ones. The names are `hello.features`: `plot.series`, `plot.shown`,
  `nullcline.curves`, `direction_field.field`, `plot.marks`, `animation.frame`, `autox.info`, `autox.options`,
  `run.numerics`, `window.list` and `recording.player` (see their sections below).
- `source.run_action` runs the action of comment `index` of
  `source.comments`; `button.run` presses button `index` of the
  model (`hello.userbuttons`: a `label`, the `command` value each runs and, for a value with arguments, the `run` command a client sends); a button of a bare command runs it with no argument, as the page's button runs it through the command's form, and a button of a command value runs the command with those arguments and no form (W772, #852). In a `.odex` the `command` of a button is a bare word for a command alone and a quoted string for a value with arguments: `{ label: "Frames", command: "kinescope.export --output frames" }`; it is checked as a keymap's value is, when the model loads.

## Action kinds

Every action has a kind (W95), defined once in the core and sent in
`hello`, so a client knows what it may still do while a computation runs
(see "Commands during a command"). A kind is one letter:

| kind | letter | what | during a computation |
|---|---|---|---|
| control | `c` | Abort, Quit, an answer | acted on |
| view | `v` | only changes what is shown: a zoom, a window picked, the data subscription, a menu that shows, Help | kept, and run after the computation |
| option | `s` | a value the next computation uses (W106): a parameter, an initial or boundary condition, a delay, the numerics (`set`, `value.set_parameters`, `value.slide`, `set.apply`, `set.restore_defaults`, `value.import_file`, the Parameters key, the Numerics menu's items that ask a value, File/Apply set, File/Restore defaults), autoX's Numerics, axes, Mark values and threads (`autox.configure_numerics`, `autox.configure_axes`, `autox.configure_marks`, `session.set_threads`, the autoX window's keys `n`, `u`) | taken at once, applied when the computation ends: the run in progress keeps the values it started with |
| data | `d` | saves and loads: Load values' XPPAUT files, Import XPPAUT session state, Save values into the model file (`set.save_new`, `set.save_into`, `set.save_defaults`, `set.export`, `set.rename`, `set.delete`), every file written (`data.export`), a session, autoX's diagram files, autoX's Grab (the curve is still changing) | refused |
| computation | `x` | starts one: Initialconds, Continue, Range, autoX's Run, Nullclines, Dir.field and Flow, Sing pts, Stochastic, a user button | refused |

- Each row of `hello.commands` has a `kind` (one letter): its registry row's (core/command_def.h). The kinds of the pop-up
  lists a command asks a choice with are in core/menus.cpp (checked when it compiles), for the core itself.
- `hello.commands` is every command, [{`cmd`, `op`, `kind`, `step`}...]:
  an entry with `op` is for that op, the entry without for the command's
  other lines (`data.page` is a view, `data.export` data); `key`'s
  `kind` is `""` (a key's is its menu item's). `step` says whether the
  command is a step of the user's: what a recording records ("Recordings")
  and what web2 runs again when the file it could not read has been added
  (`session.message` `file`); the client's own requests (`session.get_state`, `events.*`,
  `session.get_source`, `file`, the data table's paging), answers and
  aborts, and the recording's and player's own commands are not. It is
  core/ui_json.cpp's command table, the one handle_line dispatches from:
  every command of the table above is in it.

### Shared limits and ids

What a client must keep to, from the core that keeps to it (W118):

- `hello.player_speed`: `{ "min": 0.25, "max": 8 }`, the core's playback speed bounds. The page derives its powers-of-two speed buttons from these bounds; the core clamps requested speeds to this range.
- `hello.upload_error`: the core's upload-size refusal wording (`larger than 64 MB`), also used by the page before uploading.
- `hello.limits`: `upload`, the largest file the model's folder takes
  (bytes, xpp_files.h XPP_FILES_CAP, 64 MB); `data_rows` and
  `data_cols`, the most rows and columns one `data.page` request
  gets (2000 and 500).
- `hello.text`: what a plot text takes (core/grobs.h `LABEL_*`): `max_length` (1000 characters), `size_max` (4) and `default_size` (2); `hello.text_styles` lists the styles by name (`normal`, `bold`, `italic`, `bold_italic`).
- `hello.annotation_glyphs` (W513, #577): how the pictures draw an annotation, decided once in the core (core/grobs.cpp), for the page to draw as they do: `markers` the strokes of each marker `shape` (a list of polylines of `[x, y]` in glyph units, y up, centred on the marker's position), `half_units` the units from a marker's centre to the edge of its box at size 1 (the page maps them to its own pixels), and `arrow_head_spread` how far the two strokes of an arrow head spread either side, as a part of their length.
- `hello.line_styles` (W492, #556): how a curve's style is drawn, decided once in the core (core/picture.cpp): `dash` the pattern of each dash word at a width of 1 (a wider line multiplies it by its width, at least 1; empty: solid) and `markers` the glyph of each marker word at a size of 1 (a size s multiplies it by max(s, 0.5)): `circle` the radius of a filled circle (0 for none), `polygon` the corners of a filled polygon, `strokes` its line segments, in pixels with y down. The page draws a curve's markers and dashes from it as the PDF and SVG do.
- `hello.colormaps`: the color scales the core has, by name (the order of core/colormap.h `colormap_names`); `plot.set_colormap` changes the session's.
- `hello.window_names`: names for the main graph, initial autoX view,
  animation, array-plot and data table surfaces (`main`, `autox`, `ani`,
  `array_plot.shown`, `data`): the last three are fixed (`animation`, `array_plot_1`,
  `data`) and no graph or view may take them.
  `plots.windows` and diagram `views.names` list the actual open windows.
  Names are strings in events, asks and commands; there are no numeric
  window handles on the wire.


The running command is a *job*, numbered by the core (the sequence number of its input line, so a command sent without an `id` has one too). `job.computing`, an `ask` and the `done` that ends the job carry that number as `job`; a control command's `done`, answered while the job runs (`session.get_state`, `run.stop`'s answer, the player's controls), has no `job`. The HTTP host keeps the last `job.computing` and `ask` for a page that connects meanwhile and drops them only at the `done` of that same `job`.

The core says when the running command begins computing: `job.computing`
(once per command, before its first `job.progress`; its `done` ends it). A
client disables data and computation actions from then until that
`done`, and nothing merely because a command it sent itself is running.
Options stay enabled throughout: an edit is sent at once, and the core
applies it when it can (below).

## Annotations

The things a user places on a plot window: texts, arrows, pointers and markers (W513, #577). Each has an `id`, one counter for all four kinds, that stays its own for the session's life and its session file: a deleted annotation's id is never used again. A session holds at most 100000 texts and 100000 arrows, pointers and markers (a session file with more is refused at its line). The `annotation` command works by id, in the plot's coordinates, with no click:

- `annotation.list`: `window`. The result has `window`, `text`, `arrows` and `markers`: every annotation of the graph with its `id`.
- `annotation.add_text`: `window`, `text`, `x`, `y`, `text_size` (2), `style` (`normal`), `color` (`foreground`). Adds a text; the result is its `id`. A text starting with `%` is stored as its rest with each `\{expr}` filled in once.
- `annotation.add_arrow`, `annotation.add_pointer`: `window`, `tip_x`, `tip_y`, `tail_x`, `tail_y`, `size` (0.1: the head's length as a part of the tip-to-tail distance), `color`. Adds an arrow (a head) or a pointer (a head and a shaft); the result is its `id`.
- `annotation.add_marker`: `window`, `shape` (`box`, `diamond`, `triangle`, `plus`, `cross` or `circle`), `x`, `y`, `size` (1), `color`. Adds a marker; the result is its `id`.
- `annotation.edit`: `annotation_id`, and what changes (an argument left out stays): a text's `text`, `text_size`, `style`, `color`; an arrow's or pointer's `size`, `color`; a marker's `shape`, `size`, `color`.
- `annotation.move`: `annotation_id`, `new_x`, `new_y`. Puts a text, or an arrow's, pointer's or marker's tip, there; an arrow's or pointer's tail goes the same way.
- `annotation.delete`: `annotation_id`. `annotation.delete_all`: `window`, every annotation of the graph.

The argument is `annotation_id`, not `id`, because `id` is the request's own correlation id. All or nothing: a `window` that is no graph, an `annotation_id` no annotation has, a text that is empty or longer than `hello.text.max_length`, a `text_size` outside `hello.text`'s range or a `style` that is not one of `hello.text_styles`, an arrow whose tip is its tail, or an add when the session holds 100000 of that kind is an error and nothing changes. The result of a change is also the `marks` event of the graph (for a client that asked for it with `data`). Text,etc's Edit menu (move, change, delete the annotation nearest a click) calls the same functions.

## Plot options

A graph's curves, frozen curves, axes and exports are the `plot.*` commands of the table above (W524, #588): each takes the graph by its `window` name (the selected one when it is left out), is one command in every front end (the Curves, Axes and Numerics menus' forms call the same core functions), and ends with `done` and its result. An argument left out keeps the option the graph has (a new curve starts from the first curve's columns and look, a frozen curve from the default name and key, a marker from the last markers' options). All or nothing: a column that is no stored data column, a limit not below its upper one, a width not above 0, a legend `key` over 19 bytes or a `name` over 9, a `slot` the graph has no frozen curve in, a `curve_index` it has no curve at (the first curve is the graph's own and cannot be deleted), a 3D option on a 2D graph, markers that reach past the stored rows, an unknown color, line style word or choice, or a file name that is not a plain name in the model's folder is an error and nothing changes. `plot.set_variables` takes the model's states by name: `time_series` plots each against time, `phase_plane` two or three (the first on the x axis), `array_plot` from the first of two to the later. The exports (`plot.export_pdf`, `plot.export_svg`, `plot.load_bifurcation`) write and read files of the model's folder; an existing file asks the replace question as every save does ("Saving data"). The graph's data is written by `data.export` with `target` `plot_curves` (the curves and frozen curves of the selected graph as the columns `curve`, `x`, `y` and `z` in 3D, in the data format named by `format` or by the file's extension); `plot.export_data` was removed (W648). The old `colormap` and `plotvars` commands are gone: `plot.set_colormap` and `plot.set_variables` replace them.

## Sets, values and the data table

The model's named sets, the values (parameters, sliders, XPPAUT's .par and .ic files) and the data table are the `set.*`, `value.*` and `data.*` commands of the table above (W526, #590); each is one command in every front end. Each ask what it needs, then calls the same core functions.

- **`set.*`**: `set.apply` applies a set of the model as a patch over the current values, limited to `scope`: `all`, `parameters`, `initial` (the states) or one of the groups a set holds (`integration`, `poincare`, `equilibria`, `continuation`, `plot`, `sweep`, `analysis`; docs/odex.md); `window` is the graph the plot options go to (the active one when left out) and only a scope of `all` or `plot` takes one; a parameter-only apply leaves the initial values alone; all or nothing, one undo step. `set.save_new` appends `set "NAME" { ... }` to the model file with the current values of `scope`; `set.save_into` replaces that scope's part of one of the file's own sets (an imported set is read-only); `session.state` says whether the initial values saved are the initial ones (`initial`, what is left out means) or the last state reached (`last`). `set.save_defaults` writes the values as the model's own (its `par` and `init` lines, an `options` group), `set.export` as a set of another `.odex` file (a set of that name there asks before it is replaced), `set.rename` and `set.delete` change the file's own sets. Every save builds the new text, checks it parses, checks the file has not changed on disk since the load, replaces it atomically, and only then updates the live model; a refusal changes neither. `set.restore_defaults` puts the model's own values back for `scope` (or one `field` of it, not with `all`). `set.list_file_contents` and `set.load_file` (W321) load values from another file by scope. `set.list_file_contents` reads the whole `file` and checks it against this model, then lists its `parts` that hold `scope`'s kind, each `{from, name}`: `from` is `defaults` (an `.odex`'s `par` and `init` lines and the options a set may hold, `name` empty), `set` (one of its sets, `name` its name) or `file` (the whole of an XPPAUT `.par`, `.ic` or `.set`); a part that cannot be loaded carries `problem`, which is the error loading it gives. The `format` is `odex`, `par`, `ic` or `set`. `set.load_file` takes the `file`, a `scope`, `from` (`defaults`, `set` with its `name`, or `file`) and, for the plot options, `window`; it applies that part limited to the scope as a patch over the current values, exactly as `set.apply` applies one of the model's sets (all or nothing, one undo step), runs nothing and changes no file. An unknown name, a value that is not a number, an array's element or an option no set holds refuses the load at its file and line; a part with nothing of the scope is an error, never a silent no-op. An XPPAUT `.set` offers its parameters, initial conditions and the numerics options a set may hold; its graph, delays, boundary conditions and run position come in only through `session.import_xppaut_state` (a `.set` stores a graph as raw curve numbers and scales, which no plot option of a set names). The whole read of an `.odex`, its imports included, is within 4 MiB; an import of a path outside the model's folder asks each time and is never kept in the settings; `set.list_file_contents` lists at most 1000 parts (1 MiB of them) and refuses a file with more, which `set.load_file` takes by name; it changes nothing. `value.import_file` and the `--parfile`/`--icfile` loads are the same apply as `set.load_file` of a `file` part, one undo step.
- **`value.*`**: `value.set_parameters` sets some parameters (a map of numbers, all or nothing, one undo step) and `value.set_by_formula` one parameter to what a formula works out to now; `value.undo` and `value.redo` are the Ctrl+Z and Ctrl+Y of value edits (an error when there is nothing to undo or redo); `value.slide` sets a parameter or a state's initial value, a drag's steps being one undo step. `value.configure_slider` defines a slider slot (an existing one or the next; `step` 0 lets the page pick one, left out keeps the slot's), `value.delete_slider` empties one. `value.import_file` imports XPPAUT's `.par` (`kind` `parameters`) or `.ic` (`initial_conditions`) file from the model's folder (nothing of ours writes either: W321); with no `file` the core asks for one (the desktop window's own dialog), and a question answered with Cancel ends the command with an empty `file`. A load is all or nothing, one undo step.
- **`data.*`**: `data.page` chooses the block of the table the client shows (`from_row` to `count` rows, 0 stopping the block's `data.updated` events; the columns after `T` from `first_column`, `columns` of them) and is answered at once, even during a computation, with the rows in its `done` and the `data.updated` event; a `from_row` past the data is the last row. `data.find` selects the row nearest a value, from the selected row on. `data.set_slice_start` and `data.set_slice_end` choose the rows First..Last that `data.tabulate_column` and `data.export` keep (the last inclusive; a first row not before the last, or a last row before the first, is refused); `data.restore_full_slice` keeps all the data and replots it. `data.add_column` adds a column computed from a formula of the others and recomputed after every run, `data.delete_column` removes one (not one a graph plots), `data.replace_column` replaces a column by a formula, `'&column'` (its running integral), `'@column'` (its derivative), `'a:b'` (from a to b) or `'a;b'` (from a in steps of b), and `data.undo_replace` puts it back. `data.transpose` shows the stored data on its side (`columns` columns from `first_column` in steps of `column_skip`, `rows` rows from `first_row` in steps of `row_skip`; every one it reads must be in the data, at most one fewer rows than the model has columns; what is left out keeps the last values). `data.export` and `data.load` write and read a data file ("Saving data" below; `target` `table`, `output` or `plot_curves`, `format` by name or by the file's extension, a missing file, target or format asked for as there). `browser.postprocess` runs the model's `@ postprocess` and shows its result. Getting a row as the initial conditions is `initial_conditions.set_from_data_row`.

A file the commands write is a base name in the model's folder; replacing one that is there asks (a `choice` ask), and a No is the error `... replacing it was declined: nothing was written`. Every registry command takes the
`replace` field ("Saving data"): `1` replaces the file, `-1` declines, `0` or left out asks.

### A folder for several files (W781, #861)

The desktop window's `__xppFileDialog` takes a field `several` (true: the name written is the stem of several files, File > Export > Several, W794: a save dialog with no type filter) and the window binds `__xppReleaseFolder()`. The dialog resolves with the full path picked, or null when cancelled, and rejects when it could not open. The core grants the folder of that path, and only the window's call to its host table can: no command, answer or `/files` request carries one. While it is granted, a command's `file` argument may be a full path directly in that folder (`<folder>/name`, the name a plain base name: `xpp::files::name_ok`), written through the usual path (temp file, then rename, the replace question as for any save), so several commands can each write a file in one folder. A path in any other folder, in a subfolder, with `..`, a link in the folder (a write never follows one) or in a root folder is refused as it always was, with "not a plain file name in the model's folder"; a root folder is refused at the pick. There is one grant: the next pick replaces it, `__xppReleaseFolder()` ends it (the page calls it when its batch is done), and it ends with the program. Recordings keep the paths their commands named; played where the grant is not, those commands are refused. In a browser an export that writes numbered files (kinescope.export and animation.export with output frames) zips them in the scratch folder (`<file without its extension>.zip`, the output name's stem) and answers with the zip, the one file the page downloads; the window keeps the numbered files. A browser has no such dialog: every export it starts is a download (the paragraph "A browser save (W786...)" below).

### File > Export > Several… (W774, #854)

The window (`export.several`, a page command: File > Export > Several…) lists every export and each of its formats as a tick. Its Export button sends one ordinary command per ticked format, in the window's order, each with its `file`, a full path directly in the folder of the one save dialog the desktop window opens, titled with the count (`Export 3 files`), whose name is the stem of every file (`hello.output_stem`, the model's base, is replaced: `fig1.csv`, `fig1-curves.csv`, `fig1-array.pdf`; an extension typed is dropped, an empty name or one the core would refuse is refused with the reason) (in a browser each command has no `file` but asks for one with `file_picker`, and the page answers with the format's default name: a download) (the grant of "A folder for several files" above). Nothing combines them in the core, so a script, a recording or the Python client writes the same files with the same commands. Before the first one, the window asks `session.file_exists` for each file (`file`: its name or full path; `exists`: boolean), and when any exists asks once, Replace, Skip those or Cancel: Replace sends `replace` 1 with every command, Skip those sends none for a file that exists, Cancel sends nothing. The commands run one after another, each awaited to its `done`, and the window reports each file as written (its path) or failed (the core's reason). Its ticks are not kept between uses. In a browser the window has no dialog and no replace question (a download collides with nothing): each file is downloaded under its name, which the browser may block for several at once.


## Saving data

The data table's `data.export` (Save data) writes the data table or what the plot
shows in one of the registered data formats (core/data_formats.cpp, one line
per format):

| `format` | Extension | What is written |
|---|---|---|
| `dat` | `.dat` | XPP's own: a row per line, each value in the shortest text that reads back as exactly the stored value (a float's under `storage_precision` single, a double's under double; XPP wrote `%.8g`) followed by a blank, no names (what a batch run writes as output.dat) |
| `csv` | `.csv` | a header row of the column names, then a row per point, each stored value in the same shortest text as `.dat` (a float's under single, a double's under double); `
` line ends |
| `csv.gz` | `.csv.gz` | that CSV, gzipped (one member, time stamp 0) |
| `npz` | `.npz` | NumPy's `numpy.savez_compressed` format: a zip of `.npy` files, one float64 array per column named after it (`T.npy`, `V.npy`, ...) |

`target` is `table` (the rows First..Last of every column: `T`, then the
data table's `cols`), `output` (those rows of the model's output columns: its
`only` list when it has one, else every column: what `--silent` writes as
output.dat) or `plot_curves` (the current plot window's curves, then its
frozen curves, as one long table `curve,x,y` (and `z` in 3D), one row per
point, the curves numbered from 1; in NPZ one (points, 2 or 3) array per
curve, `curve1`, `curve2`, ...). Graphic stuff > exp(O)rt (keys `g`, `o`)
is the same Save data with `target` `plot_curves`: it asks the format and the file. `file` is the file (a name ending in a
format's extension also chooses that format when `format` is not given).
What is not given is asked, in this order: `target` as a `choice` ask named
`save_what` (keys `t`, `p`), the format as a `choice` ask named
`save_format` (one item per registered format, in the table's order, keys
`d`, `c`, `g`, `n`), the name as a `file` ask whose `wild` is `*` and the
format's extension. Before the name is asked, an empty selection reports
one error, `Nothing to save`. An unknown `target` or `format` is refused naming the choices.

Default output names (W130, #182) use `xpp::files::output_name`: the model's
base without its last extension, then the output extension. A second kind
with that extension adds `-<what>`: `lecar.csv`, `lecar-curves.csv`,
`lecar-array.pdf`, `lecar-eigen1-unstable.dat`. `hello.output_names` sends
`csv` and `curves`, the complete defaults for the two CSV buttons (the values
panel no longer saves: nothing of ours writes XPPAUT's `.par` and `.ic`, W321). Clients use these names directly, including
on reconnect or model change; they do not derive names from `hello.file`.
`hello.output_stem` (W794) is the model's base the names start with; Export > Several's window puts the stem the user typed in its place (`fig1.csv`, `fig1-array.pdf`), so one name written in the save dialog names every file (the rule is `xpp::files::stem_name`: `<stem>[-<what>]<ext>`).
W774 adds `<command>.<format>` for every format File > Export > Several… offers (`session.export_info`, `plot.export.pdf`, `plot.export.svg`, `data.export.csv`, `data.export.dat`, `data.export.csv.gz`, `data.export.npz`, `model.export.python`, `model.export.python_numpy`, `model.export.python_numba`, `animation.export.animated_gif`, `animation.export.frames`, `kinescope.export.animated_gif`, `kinescope.export.frames`, `array_plot.export.pdf`, `array_plot.export.gif`), each named by the same rule: the model's base, the format's extension and, where another kind already has that extension, its qualifier (`lecar-array.pdf`, `lecar-kinescope-frames.gif`). A format with a name the core does not give gets none here: the core adds it, never the page.

Kinescope Save asks for its first GIF as a `file` ask; later frames each
ask for their own file (the frames are numbered `<base>_0000.gif`, `<base>_0001.gif`, ... from the first). Make Anigif asks
for `<model>.gif`. Array print, table export, array range and animation
frame options contain no filename field; names are separate `file` asks.
Fit's input file is also a separate read ask. Periodic-orbit, adjoint,
coupling-function and stable/unstable manifold outputs each ask for a
name. Cancel opens no writer. Invalid names and render types report an
error, with no fallback or truncation. Typed write answers are base names;
only the native dialog's authorized path answer can select another folder.
W786 (#866): a write the page starts (an export, a save, a recording's save) has no name field: it sends `file_picker: true`
and the file dialog answers with the name and folder, starting at the default name in the model's folder. A command given
its `file` (`--server`, a recording's step, pins, Export > Several) never asks. Every export's answer names the file's full
path (`"file"`, what `command::answered_file` gives: the model's folder as the model's file system names it, so a replay's
own exports name their scratch folder).
A browser save (W786, round 3): the page answers the file ask at once with the default name and `scratch: true`. The core writes
the file into a scratch folder of the model (`files::make_temp_dir`, never the model's folder) and offers it as the one pending download
(`files::offer_download`). The page fetches it once with `GET /download/NAME` (token checked; only the pending name is served; its
folder is removed after the file was sent whole). An empty answer cancels the ask and writes nothing.
Live command errors identify the one-line virtual source `command:1` and
carry the command JSON in `source`; a recording uses its real step location.
Every committed `session.saved` event is delivered by the browser page, including
all files from a command that saves several outputs.

Every user save uses the same owner (W129, #181), including sessions,
recordings, pictures, Clone ODE, autoX exports and the session beside an
imported XPPAUT set. Numeric `replace` on a command means `1` permits the
write/replacement, `-1` declines it, and `0` or omission leaves it undecided.
Other values are errors. With no decision, a new file is written without a
question; an existing destination asks one `choice`, keys `yn`,
`<file> exists. Replace it?`. No opens no temporary file.

The desktop's Windows, GTK and macOS save dialogs confirm replacement of
an existing file themselves. Their successful `file` answer carries
`{"cmd":"answer","id":N,"file":"<picked full path>","replace":1}`.
The core accepts this decision for a write ask and asks nothing again.
Recording stores the complete file answer unchanged; replay uses its
decision even when that destination now exists. Explicit decisions in key
commands still use the recording step's `cmd`, for saves without a file ask.
When the core makes a decision itself, recording stores an owner answer
`{"save_replace":1}` or `{"save_replace":-1}` in the step's `answers`, in
save order, instead of a conditional choice key. This includes permission
to create a new file. Play consumes these answers in the save owner, so a
browser/core No stays No even if its target is absent, and a recorded new
file needs no question if it now exists. These are recorded step answers,
not file-picker answers or additional prompts.

In browser mode the page uses no save picker: its `file` answer carries no replace decision, because a browser save never meets a
file of the model's folder (it is written into a scratch folder and downloaded). A client that writes into the model's folder
(`--silent`'s built-in commands, a script) keeps its explicit `replace:1`; clients needing disk-independent runs should carry that
decision rather than assume a conditional question will occur.

Each attempted save sends `{"ev":"session.saved","saved":true|false,"file":"<destination>"}`
before the command's `done`. `true` means the complete temporary file was
committed to that destination. A decline, unsuccessful open, write, commit
or cancelled capture sends `false`. An empty save sends `false` with `file:""`
and its one error. A cancelled name ask starts no attempt. Failure errors
are shown once at the command's place, naming the destination in their text.
The page delivers only the matching successful destination (including a
suffix the core appended from the file dialog), at that command's
`done`; a `done` alone, No, or a failed commit never delivers an older file.

Array plot Range movies commit only after the sweep completes. A stopped
sweep, failed integration or cancelled pixel capture aborts the Writer and
sends `saved:false`, preserving any previous destination (W137).
The plot's Freeze > Import diagram file ask now uses wildcard `*`, so
`.dat` and `.csv` tables can both be selected; both require six columns
(x, low, high, type, branch, two-parameter flag). CSV headers are skipped.

`data.load` asks for `file` (a `file` ask, `wild` `*`) when it is
not given and reads it as `format`, or else as the format of its extension,
or else as `.dat`; the file's columns fill the stored ones in order (a CSV's
header row skipped, a 2-D `.npy` giving one column per column), at most the
storage's rows.

## Commands during a command

`animation.grab_point` is a computation (its release may integrate). The
animation's steering commands (`animation.pause`, `animation.set_speed`,
`animation.faster`, `animation.slower`) taken during a job are retained in
arrival order and replayed at checkpoints; Pause ends Go at its recorded
frame. Each has its `done` when the running command ends, after it, in
the order sent. Pause while idle is a view step with nothing running to
stop.


Input is read on its own thread, so lines keep arriving while the core
computes. Every command runs as a *job*, numbered by the position of its line
in the input.

- `run.stop` and `session.quit` with `save` false (but a `session.quit` that asks or saves, below) act the moment they arrive: they cancel the running job
  and every job whose line came before theirs, even one still waiting its
  turn, and the computation stops at its next check (every integration step;
  autoX between continuation points). So a `run.stop` sent right behind a
  command stops that command, however late the core gets to it, while a
  command sent after the `run.stop` runs normally. An answer to a prompt sent
  after a `run.stop` counts as the user's last word: the rest of that command
  is not cancelled. `session.quit` then exits. A `session.quit` that asks or saves (W59d, W110) cancels
  only a running computation, and waits its turn as an ordinary command:
  it asks, and exits only when the user says so.
- While a *computation* runs (an integration, a range of them, Sing pts, a
  boundary value problem, an autoX run: what Escape stops; the `job.computing`
  event says it began), the server judges each line the moment it arrives
  by its kind ("Action kinds"; one list, core/ui_json.cpp `during_run`):
  - acted on at once, at the computation's next check: `run.stop`, `session.quit` with `save` false,
    the stop command (`run.stop`, Escape's key; `/`, which ends a range or a shooting
    for good), and what only reads or steers a view: `session.get_state`, `data.page`, `animation.pause`, `animation.set_speed`, `animation.faster` and
    `animation.slower`;
  - taken at once, at the computation's next check, and kept for after
    it: an option (W106: `set`, `value.set_parameters`, `value.slide`, `set.apply`, `set.restore_defaults`,
    `value.import_file`, `autox.configure_*`; "Action kinds"). The computation
    runs on with the values it started with (the right-hand side, the
    integrator and autoX read nothing the option changed); `session.state` sent
    meanwhile still shows those, and a `session.get_state` taken during the run
    sends its `session.state` then its `done` at the check that takes it (W825).
    When the running command ends (its
    `done`), each option taken runs as a command of its own, in the
    order sent and before any other line: it applies then (an invalid
    one gets its `session.message` `error` then, as a refused command's), with
    its own `session.state` and `done`. So every option has one `done`, sent
    during a computation or not, and the next computation uses it; a
    session saved after the run holds it;
  - kept for their turn, run after the computation's `done` with their
    own `session.state` and `done`: an `answer` (the computation's own
    questions), every other command of the view kind (`events.subscribe`, a
    `display`, a `click`, a menu key that only shows, such as Window/zoom
    or a window's Axes: its menu opens then), and a key of the option
    kind (a Numerics item: its dialog opens then);
  - refused: a command of the data or computation kind (a key that
    computes or saves, a file written, autoX's Grab), with one
    log line when it arrives (`refused during a computation: key s`); it
    never runs, and after the computation it gets a `session.message` `error`
    ("Not while a computation runs: <command> was refused"), `session.state` and `done`
    of its own, so a client's count of commands and `done`s stays right. (Until
    W95 every such line, views included, was dropped with no reply.) A
    client that enables its actions by kind, as web2 does, sends none: it
    disables data and computation actions from `job.computing` to the
    command's `done`, sends its options at once, and sends Escape as
    `run.stop`; the recording player starts its next step after the current
    command's `done`.

  Once the computation is stopping (a `run.stop` or Escape cancelled it), a
  line that arrives is for after it: it is taken as below, so a command
  sent right behind a `run.stop` runs normally, in its turn.
- Outside a computation, while a job runs (a command in its prompts, the
  animation's Go, a command finishing), `key`, `set`, `session.get_state`, `data.page`
  and the animation's steering commands (`animation.pause`,
  `animation.set_speed`, `animation.faster`, `animation.slower`) are *control* lines
  (the animation's Go acts on them between frames: Escape or Pause stops
  it, a `set` changes a parameter under it, and still has its own
  `session.state` and `done` after the job). A control line the job does not get
  to runs after it as an ordinary command. A `set` a job takes after its
  computation began (a Flow's next trajectory, a range's next run) waits
  for the job's end, as during the computation.
- Every other command sent during a job, outside a computation, is queued
  and runs, in order, after the job's `done` (with its own `session.state` and
  `done`). A command a prompt reads that does not answer it (sent before
  the client saw the question: a click right behind the command that
  asks) is kept the same way, for after the command that asked (W95; it
  used to be dropped). An option a prompt reads applies at once when the
  command has not computed yet (a value edited while the Initialconds menu
  is open counts for the run its Go starts), else after the command, and
  has its own `session.state` and `done` after the command either way. Not in a
  recording, where each ask takes the step's next recorded answer; an
  unexpected ask stops the player.
- `run.stop` never has a `done` of its own, so a client can send it at any
  time without upsetting its count of commands and `done`s.
- The queue of waiting lines is bounded (W389, #451). The normal lines
  waiting for the core, those in the input queue and those the command
  loop keeps for after the command that runs, are at most 1024 and 64 MB
  together (core/xpp_inbox.h `MAX_PENDING_LINES`, `MAX_PENDING_BYTES`: far
  more than a client that waits for each `done` ever has waiting). A normal
  line that arrives at the full queue is refused, never queued and never
  waited for: the reader goes on, so nothing behind it is held up. The
  client gets one `session.message` `error` whose text begins `Busy:` and names the
  command (`cmd`, and its `id` when it has one), with the line, cut to 200
  bytes, as `source` (the line itself is the place; the refused command has
  no `done` of its own and ran nothing). The client sends the line again
  later, or a message queue in front of the server redelivers it. Control
  lines (`run.stop`, `session.quit` with `save` false, the stop keys and the rest this list calls acted
  on at once) are never refused, so a `run.stop` sent after a flood is read and stops the run. Over
  HTTP the refusal is `503 Service Unavailable` with that same event as the
  body (`application/json`), the command's `n=` number is not used up, so
  sending it again with that number is taken; web2 shows the error text. A
  body of several lines is taken line by line up to the refused one.
  The program's own lines (a recording's next step, a model the system asks
  to open) are never refused.
  The longest input line is the byte bound, 64 MB (a `--server` line over it
  is discarded and answered by one `input` error); an HTTP body is capped at 1 MB.
- A command whose job was cancelled (by `run.stop`, Escape, `session.quit`) sends
  `job.stopped` before its `session.state` and `done`: where the computation got to,
  which is what the recording player uses to replay the interruption (below).
  A `session.quit` with `save` false read by the computation's own check ends the command at once: it sends
  `job.stopped` too, then `session.bye` and the exit (it never reaches `session.state` and `done`), the same
  `job.stopped` as when the computation sees the cancel first and the quit runs after the command.

## Sweeps on threads (W434, [#496](https://github.com/MuhammadMoustafa/xppautX/issues/496))

`run.range`, `run.double_range` (and the commands that run a range inside: `stochastic.compute`,
`lyapunov_exponent.compute` over parameters, `array_plot.range`) compute their runs on as many threads as the
`threads` option gives (`session.set_threads`, `autox.options`' `threads`; automatic is all the physical cores), when
the runs are independent and the model allows it:

- `use_old_ic` is on (every run starts from the session's initial data), and the range does not follow autoX's diagram;
- the model is compiled and its right-hand side is pure (`Model::rhs_impurity` is empty, the condition autoX's
  collocation threads need): no delays, networks, DAE, Markov variables, rebuilt function tables or integral equations,
  every program native; global flags (events), Wiener and Ornstein-Uhlenbeck noise are allowed; and no unchanged-digits
  run, no animation drawing as it goes, no recording being made and no replayed stop at a row is on (a Stop is replayed at a row, which runs side by side cannot reach).

The threads are the session's worker pool (`xpp::WorkerPool`, shared with autoX's collocation threads): started by the first sweep or autoX run
that needs them, kept for the next one and started again only when that one needs another count (a sweep uses one thread per run slot, autoX one
fewer than its `threads`, the main thread being one of them), and joined when the session ends. A job of `follow_all_branches` that runs beside others
keeps a pool of its own for its collocation, since two jobs cannot share one dispatch.

A sweep that does not meet them computes its runs one after another on the session, by the same function, and, with
more than one thread asked for, says why at INFO in the log. `equilibrium.range` and `boundary_value.solve_range` always go one
after another (each search or shot starts from the one before; a Monte Carlo step adds to the list of equilibria and draws
their manifolds in order) and say so.

The results do not depend on the thread count: each run is computed from the session's state at the sweep's start (the
initial data, the parameters, a seed of its own) and nothing an earlier run left, the runs are joined in order on the main
thread, and the rows, `write_each_run_to_file`'s files, the messages (a run's WARN lines are held and written in run
order), `plot.series`, `job.progress` and the sweep's drawing come out as for the runs one after another, to the last
bit. `job.progress` and `plot.series` of a sweep on threads come as each run is taken in, not as its rows are stored.
`run.stop` ends every run at its next checkpoint, and the sweep reports the runs completed in order, as it does with one
thread.

Each run has a seed of its own: the sweep's seeds are the stream (`xpp::seed_stream`) from the seed set for the next run,
the k-th one for run k, computed before any run starts, so run k has the same numbers on one thread or sixteen. The
`seed` of `session.state` and of the data table is the seed of the run shown (the last one taken in); the numerics' seed
for the next run is the one after the last run's, as after that many Go's, and the generator ends the sweep seeded with it.
`equilibrium.range` with `monte_carlo` seeds each step the same way. This changed what a stochastic sweep gives (W434): a
run drew from the stream the runs before it left, it now draws from its own.

## Playing a recording without an interface

`xppautX run.recx --silent` loads the recording's snapshot and plays its
steps through the same player as File/plaY recording, without a window,
browser, stdin reader or protocol output. Display pacing is skipped.
It exits 0 when every step played cleanly, and 1 after any error. Each
failure is printed once on stderr with its file, line and source: a
command failure names the `.recx` step, a model failure its model line.
An unexpected question, unused answer or missed recorded interruption
stops the player; nothing after that step runs. A command needing pixels
from the interface fails in this mode.

A step's `abort` arms `xpp::job::stop_at_rows`, `stop_at_point` or
`stop_at_frame` before its computation. The job stops at that exact row,
autoX branch/point or animation frame, as interactive replay does. If it
never reaches that place, playback fails at the step. An interruption of
`other` cannot be placed and the command runs to completion.
An autoX stop at point P ends the branch with an EP repeating point P - 1; a stop that lists `jobs` (a run of branch
jobs, `follow_all_branches`) arms each job to its own point (`xpp::job::stop_jobs`): a `finished` job runs to its end (and its
points start the jobs they started), a `stopped` one is cancelled alone when it stores its point N - 1, a `never_started` one
is not started, and a job the recording does not list is not started; the step ends stopped, as the recorded one did, and
fails when a job did not end as recorded. The list is read whole when the recording opens (W618, #689): it holds at least one
job and no more than a run of branch jobs makes: 2 + 2 x (the diagram's point limit + 1), the two roots and at most two jobs
for each point the jobs hold (`XPP_DIAGRAM_POINTS_LIMIT` lowers the limit as it does the diagram's). Each key is no longer than
the jobs, and each key element is a whole number from 0, each state `finished`, `stopped` or `never_started`, each
stopped job with its `point` from 1 and no other job with one. A list outside those bounds refuses the step: the recording says
`file:line: step N cannot be played: it has an invalid recorded interruption: <why>` and nothing is played (a recording without
a `jobs` key stops one run at its point, as before);
an integration stop counts stored rows, including the initial row. A range
stops in the first run to reach that row count.

The whole recording and every step are read and checked before a model
loads or a step runs. Input is capped at the file API's 64 MiB limit;
JSON nesting and snapshot archive expansion retain their reader limits.
Reads use the recording's embedded files. Silent playback keeps its output
in the current folder where the command was launched, under plain base
names only: no paths, subfolders or links, including the initial model load.
An existing output requires confirmation; without it playback stops at that
step, exits 1, names the file and recording step, and leaves the file
untouched. Recorded save decisions do not authorize replacing launch-folder
outputs. See [Question answering](#question-answering) for the answering policy.
Interactive Play's own steps still write only
in its private scratch folder; use `--server` and the `file` command to
inspect those files before closing. The user's own exports and saves during Play (W786) go where
they are named: a page export opens the file dialog, which starts in the recorded model's own folder (when the recording keeps an
absolute path to it and that folder is on this machine) or else the folder of the model open before Play, never the
recording's or the scratch folder; a recording keeps the model as it names itself, so a bare name leaves the before-Play folder. Protocol clients wait for
`ask` and `done`; recordings are the only playable file format.

`examples/recordings/lecar_autox.recx` records the former autoX example's
steps: select Le Car's `hopf` named set, find its fixed point, import
it, continue the steady branch, grab the Hopf point, continue the periodic
branch, and save the diagram. Run it with:

    xppautX examples/recordings/lecar_autox.recx --silent

## Recordings

File/recorD (key `d` of the File menu) or `recording.start`
starts recording the session (W59a, core/json_record.cpp; the file's
format is core/recx.h); File/recorD again or `recording.stop` writes it,
`name.recx`, one plain text file that any editor opens:

```
version 4
session {
  program: "xppautX 8.1",
  model: "lecar.odex",
  recorded: "2026-09-30T10:14:02Z",
}

@snapshot
UEsDBBQAAAAAA...(the session file, base64)
@end

@file lecar.odex
par iapp=0.1
...
@end

@steps
# First run: the cell fires once and settles.
{"step":"Run → Initial","cmd":{"cmd":"run.initial"}}
{"step":"Run → Configure","cmd":{"cmd":"run.configure","total_time":1e7}}
{"step":"Run → Initial","cmd":{"cmd":"run.initial"},"abort":{"what":"integrate","rows":2193,"t":219.2}}
{"step":"Zoom window 1","cmd":{"cmd":"display","window":"main","x":[0,50]},"view":true}

fingerprint: 5f0c...(64 hex digits)
```

- The header (W285, W322), everything before the first line that starts with
  `@`, is `.odex` syntax (docs/odex.md "Session files"): the statement `version 4` (another is
  refused) and one `session` statement with the `program` (`--version`'s),
  the `model`'s file as it names itself and `recorded`, when the recording
  began (UTC), every key named and in any order. A text that is no such
  statement, a key twice, one missing or one it does not know is refused at its
  line and column. The steps stay JSON protocol lines.
- `@snapshot` ... `@end` (W59d): the session as it was when the
  recording began, what Save session writes to a `.snapx` ("Session
  files": the model, the values, the numerics, the windows and what they
  show, autoX's diagram) but without the data table, which the replay
  computes again; its bytes in base64, 76 digits a line, as a `@binary`
  section. It is the state at that moment, not the history before it: a
  recording begun partway through a session replays from there. Every
  recording has one: a file without it is not a recording (opening it is
  an `error` message, nothing else changes).
- `@file NAME` ... `@end`, one section per file: the model's files first
  (its `.ode` or `.odex` and every file its load read, as a session file
  saves them), then every other text file the session read while
  recording (a set, a parameter or IC file, a table, an animation), by
  the name it was opened with, a line of the file a line here. A line of
  the file that is `@end` or starts with `@@` is written with one more
  `@` in front. A file read again with other bytes (a model edited and
  reloaded) is a second section of the same name, after the first. A file
  that is not text (a `.snapx` opened while recording, a
  binary table) is a `@binary NAME` section instead: its bytes in base64,
  76 digits a line, then `@end` (W59b). A recording holds no data: a
  replay computes it again.
- `@steps`: one JSON object a line, one per step. A step is everything
  from the command's start to its `done`: the command, the answers to what
  it asked, and where it stopped when a `run.stop` or Escape cancelled it.
  `step` is a label for a person: the command's `label` (`Save session`) or its name and values.
  `cmd`: the command, whole (`value.set_parameters`, `run.initial`, ...),
  whether it was typed, clicked in a menu or run from a key: a step is a
  command and nothing else (W536: a step that holds `keys`, `win` or
  `button`, the old key and button forms, is refused at its line, naming the
  member and its value). `answers`: the answer to every ask, in
  order: a `string` ask's value, a `form`'s values (an array), any other
  ask's answer without `cmd`, `id` and `ok` (`{"file":"x.set"}`,
  `{"xd":1.5,"yd":-60}`, a choice's or a grab's `{"key":"Tab"}`), `null` for a cancel;
  a `pixels` ask (the client's, not the user's) has none.
  `view`: the step only changes what is shown (its kind, "Action kinds",
  refined by the menu item it picked), so a player may run it quickly.
  `abort`: the `job.stopped` event's `at`, recorded in the step
  ("Playing a recording without an interface"). `during`: the keys the running job read itself, each
  `{"key":K,"at":AT}` with where the job was when it took it: `/` ending a
  range or a shooting, Escape stopping the animation's Go (an Escape
  during a computation cancels it: that is `run.stop`). Animator pause and
  speed controls use `{ "cmd": <command>, "at": AT }` in the same array,
  in arrival order, and replay at their checkpoint. `files`: the file
  sections the step read, counted from 0 in the file's order, in the
  order it read them; the player serves each read from them. Every zoom or pan (`window.set_display`) is a step of its own. A
  option sent while a command had not computed yet (a value edited while
  the Initialconds menu is open) is a step of its own just before that
  command's, since it applied before anything computed. Not steps:
  `session.get_state`, `events.*`, `keymap.*`, `redraw`, `data.page` (`from`), `file`, an
  `run.stop`, `session.quit`, and the `recording.*` commands; nor File/recorD's own opening of
  the File menu (the `f` just before the `d` that stops).
- `# ` lines just before a step are its note (a note of several lines is
  several `#` lines; `#` alone is an empty line of it): `recording.add_note`
  sets it while recording, and an editor can add or change one later.
- `fingerprint:` the SHA-256 (64 lowercase hex digits) of every line of
  the `@file` sections (their `@file` and `@end` lines included) and every
  step line, in the file's order, each followed by `\n` (a CR before it
  not counted). The header, blank lines, the notes and the fingerprint
  line itself are not in it: editing a note keeps the fingerprint, and a
  changed step or embedded file does not match it any more. A `@binary`
  section's lines, and the `@snapshot` section's, are in it as they are
  written.

Idle time is not recorded, and nothing is read from any older format:
there is none. `tools/servercheck.py` (`check_recording`) reads a file
back. The `recording.*` commands are not steps either.

## Playing a recording

File/plaY recording (key `y` of the File menu), Open model of a `.recx`,
or `recording.open` opens a recording in the
player (W59b, core/json_player.cpp): it asks, as Open model does, whether
to save this model's session first, then loads the session the recording
began from, its `@snapshot` (W59d): its model, from the files saved there,
then everything as it was when Record was pressed, as Open model of a
`.snapx` restores it (the data table excepted: the steps compute it). The
`recording.player` event lists the steps, and `state.player` says where the player
is. A recording that does not read (not one, a header line missing,
twice or not one of `program:`, `model:`, `recorded:`, no `@snapshot`, a
section with no `@end`, no `@steps`, a step that is not a JSON object
with a `cmd`, or that holds `keys`, `win` or `button`, no `fingerprint:` line or a line after it) is an
`error` message at its line (`file` the `.recx`, `line`, `source`: W125)
and nothing changes: every step is read before anything is played or
loaded. One whose
fingerprint does not match plays all the same: `recording.player`'s `intact` is
false, and the page says it was changed after it was made.

Faithful: each step runs exactly as recorded, nothing fixed, skipped or
changed. The player sends the step's command (its `cmd`, whole), then answers each question the command
asks with the recording's next answer of its kind: a `choice`
ask, like any other ask, the next of
`answers` (a `choice`'s `{"key":"y"}`, a `string`'s value, a `form`'s values, a `file`'s or any other
answer's members; `null`: a cancel). A `save_replace` owner answer is
consumed by the save operation before checking the disk, without another
prompt or input; it does not delay arming a recorded interruption. A
`pixels` ask is the client's, as always. With the step's last input it
arms its `abort`, or its first `during` key
("Playing a recording without an interface"): the job stops, or is handed the key, exactly where the
recorded one did. A step that asks a question it holds no answer for, ends
with answers left over, or never reaches its interruption gets a `session.message`
`error` (`Step N of the recording ...; the player stopped`) and the player
pauses; an open question is then the user's to answer.

Files: while a step runs, a file it reads is the recording's copy, the
next of the sections its `files` names with that name (the same name, or
the same file name from another folder), never the disk's: a file the
recording does not hold for that step is not there (an `error` message
says so). The model's own load reads the recording's first section of
each name. The replay runs in a scratch folder of its own (its outputs go
there; `file` lists and fetches them), so a play writes nothing beside
the recording and plays the same the second time. The replay starts from
the snapshot, so a recording begun later in a session (a parameter
changed, a run, a diagram computed before Record) replays exactly; a
recorded Open model of a file the recording does not hold, or a folder
this machine lacks, stops there. `recording.seek` loads the snapshot again.

Pace: only computation takes time. Before each input the player sends
`recording.press` (what it is about to send, `ms` before it sends it): a step's
first input 700 ms plus the note's reading time (35 ms a character, at
most 3 s), a menu's key 600, a dialog's answer 900 plus 40 a character
of it (at most 2500), a message 1200; a view step's a third. Each of
these is then scaled by 1.5 (`PACE_SLOWDOWN`: 1x was a little too fast, maintainer 2026-10-01), so
the first input of a step at 1x is 1050 ms plus 1.5 times the reading time. After a
step's `done` it waits 800 ms (a view step 250) before the next, never
merging or skipping one. The result is divided by `speed`. `pause` stops the
clock (the wait keeps what is left), `step` runs one step, `from` N runs
the steps before N with no wait (their `recording.press` events 0 ms), then pauses
(or plays on).
The player acts from the command loop's and a question's wait for input,
so the core stays on its one thread and keeps reading the client's lines
while it waits. `tools/servercheck.py` (`check_player`,
`check_player_ani`) and `tools/autoxcheck.py` (`recording.open`) play recordings
back and compare the data.

Wildcard matching uses constant stack space, including long runs of `*`.
File-kind suffixes are case-insensitive and require a basename before the
extension: `model.ODEX` is an .odex file; `.odex` and `dir/.odex` are not.
Input strings are decoded whole: command and operation names, model names,
values, file paths and wildcard patterns have no per-field character caps.
An HTTP command body over 1 MB is refused with HTTP 413; a `--server` input
line over 64 MB (the queue's byte bound, W389) is discarded through its newline and produces one `session.message`
`error` naming the input limit. Neither executes a truncated command. A
workspace basename over 255 bytes is refused as `not a plain file name in the model's folder`, never shortened.
An unreadable workspace listing is a failed `file` event (HTTP `/files`: 500),
not an empty successful listing. Failed file opens report `cannot open FILE:
REASON`, with the requested file in the error's place and the system or explicit
reason in its text. Clients use the structured file/place fields, not this
wording, to locate files.

## Python client

`python/xppautx/__init__.py` is a client of `--server`, Python standard library only (the seed of a pip package):
`Client(model, binary=None)` starts the program (`binary`, else the `XPPAUTX` environment variable: nothing searches
the disk) with an argument list, never a shell string, in the model's folder; `command(name, **arguments)` sends one
command and returns its `done`'s result, waiting for that `done` and nothing else; an `ask` is answered by
`answers={kind: function(ask) -> the answer's fields}` and otherwise cancelled (`ok` 0) and raised; a failed command
or a model that does not load raises `XppError`, whose text is "Errors"' `file:line:col: what` and whose `.error`
holds the event's fields; leaving a `with` (or `close()`) sends `session.quit` with `save` false and waits for the
exit. `examples/python/poc.py` is the walk-through: load, parameters and variables, set values, integrate, read the
rows (`data.page`), a parameter sweep on one server, an equilibrium, save the session, quit. `scratch=True` runs the model in a copy (removed at close). `python/xppautx/arrays.py`'s `Session` is a `Client` that
reads the data and the diagram as numpy arrays. The checks' `Server` (tools/xppclient.py) is a `Client` with the checks'
own additions.

## --silent

`xppautX model.ode --silent` is a script of these same commands, built in
(core/json_silent.cpp): after the model loads with no interface at all (a
model that does not load exits 1), the command line and the model's `@`
options say which commands, kept as an internal list with no file
reader, their events going nowhere and what the core says
going to the log as with no interface (nothing new on stdout; an error
message leaves the exit status 1). Each step is made when its
turn comes, after the steps before it ran, since an internal set may
change any option. The questions the commands ask are answered by the
script's next lines; one it does not expect stops it (exit 1). For each
run (once with no set, or for each set named by the model's `run_set` options in
turn, each set's data then in `<set>.dat` unless `--outfile` is given):

| what | commands |
|---|---|
| the internal set | `set.apply` with its `name` and scope `all` |
| the run | `run.initial`, `run.range` when a sweep writes each run's file, or `stochastic.compute` (the sweep's steps plus one runs) for an `after_run` of `mean_of_runs` or `variance_of_runs` |
| `@ postprocess=` (`output: { after_run }`) | the analysis it names (written to `after_run_file` when the model names one, `output.dat` keeping the trajectory), with the model's options: `histogram.compute`, `spectrum.fourier_series`, `spectrum.power`, `spectrum.density` (with its `type`) or `histogram.compute_2d` |
| `after_run` `mean_of_runs` or `variance_of_runs` | `stochastic.show_mean` or `stochastic.show_variance`, the data `output.dat` is then written from (to `after_run_file`, `output.dat` keeping the last run's trajectory, when the model names one) |
| output.dat (`@ output=`, `--outfile`; not with `--noout`) | the output columns' rows as `dat` (core/browse_data.cpp `save_data_file`, `data.export`'s `target` `output`), replacing the file, called by the script itself |
| `--mkplot` | `plot.export_pdf` (or `plot.export_svg` for `--plotfmt svg`) with the picture parameters of the model |

After a run, the core computes requested nullclines (`nullclines.draw`, `output: { nullclines_file }`; a `.ode`'s `ncdraw`)
and `direction_field.draw` phase-plane data (a `.ode`'s `dfdraw`)
in every mode, before exports: `nullclines_file` (`ncdraw=2`: `nullclines.dat`) also writes the nullclines (a row a segment: `nullcline` 1 or 2, `x1`, `y1`, `x2`, `y2`, in the data format its extension names) and
`direction_field.draw` `arrows_and_save`/`scaled_arrows_and_save` (`dfdraw=4`/`5`) dirfields.dat through the normal writer rules in the current
working folder (W346). These are no longer extra script commands.
After every run the script sends `--equil 0`/`1` as `equilibrium.export` with `file` `"equil.dat"` (`shoot` true for `--equil 1`, `replace` 1 to replace the batch output). 
## Events (server to client)

A JSON number is any finite double: every finite value up to the largest
double (1.7976931348623157e+308) is sent as a number, written with 15 or 17
significant digits, whichever reads back exactly. NaN and the infinities are
sent as `null`, since JSON has neither (the rule is core/json_number.h's).
A `null` in a number field therefore means "not a finite number", never "a
large value".

Every event has one name, `resource.event`, its owner resource's (W529). `hello`, `done`, `ask` and `exit`
are the protocol's own and stay bare: `hello` opens a session, `done` ends every command, `ask` is a question and
`exit` is the process ending. The table is generated from the core's declarations (`help events` answers the same
list), so it holds every event, its fields in the order it sends them (an `op` field names the form of an event that
has several) and whether a client asks for it with `events.subscribe`. What each event carries is described in the
sections below.

<!-- events:start -->
| Event | Fields | Sent with | Meaning |
|---|---|---|---|
| `hello` | `protocol`, `features`, `title`, `file`, `output_stem`, `output_names`, `commands`, `lists`, `userbuttons`, `keymap`, `about`, `quit`, `window_names` | always | The first event, and again after Open model or Reload loaded a model in its place. |
| `done` | `job`, `id`, `status`, `result`, `error`, `file`, `line`, `col`, `source`, `field` | always | A command's end: every command sends one, with its result when status is ok. |
| `ask` | `job`, `id`, `kind` | always | A question the running command asks; answer it with its `answer`. |
| `exit` | `code` | always | The process ended (said by the host in browser mode). |
| `session.state` | `sliders`, `pars`, `ics`, `now`, `rates`, `bcs`, `delays`, `view`, `autox`, `rows`, `win`, `seed`, `session`, `changed`, `can_undo`, `can_redo`, `recording`, `player`, `sets` | always | The session's current values, sent after every command. |
| `session.saved` | `saved`, `file` | always | The save owner's result for this exact destination; only true authorizes delivery. |
| `session.source` | `lines`, `comments` | always | The model's source lines. |
| `session.equations` | `lines` | always | One dX/dT=... line per equation. |
| `session.message` | `bottom`, `help`, `box`, `autox`, `calc`, `error`, `file`, `line`, `col`, `source` | always | Status text: one of bottom, box, autox or calc, or an error with its place. |
| `session.error` | `error`, `file`, `line`, `col`, `source` | always | The model did not load: sent instead of hello, then the program exits. |
| `session.log` | `text` | always | What the program printed on stderr, in chunks cut anywhere (said by the host in browser mode). |
| `session.ping` | none | always | Beep. |
| `session.bye` | none | always | The program is exiting normally, sent before an error-free exit. |
| `job.computing` | `job` | always | The running command began computing: until its done the server refuses data and computation commands. |
| `job.progress` | `n`, `of` | always | A computation's progress, at most 10 a second. |
| `job.stopped` | `at` | always | The command's computation was cancelled; at says where it stopped. |
| `job.live_state` | `time`, `now`, `rates` | always | The solver's doubles for every state at the latest output step of a running integration. |
| `plot.series` | `op`, `win`, `rows`, `three`, `enc`, `xlabel`, `ylabel`, `zlabel`, `curves`, `shift`, `columns`, `from`, `version` | `plot.series` | A plot window's curves as numbers; with op append only the rows stored since, with op end the run's end (from and version). |
| `plot.runs` | `win`, `enc`, `erased`, `clear`, `drop`, `keep`, `add` | `plot.series` | A plot window's earlier runs changed. |
| `plot.shown` | `active`, `simultaneous_plot`, `windows` | `plot.shown` | Every plot window and the active one. |
| `plot.cleared` | `win` | `plot.series` | The Erase command blanked plot window win. |
| `plot.redrawn` | `win` | `plot.series` | The Redraw command drew plot window win again. |
| `plot.marks` | `win`, `enc`, `equilibria`, `text`, `arrows`, `markers`, `frozen` | `plot.marks` | A plot window's equilibria, text, arrows, markers and frozen curves. |
| `nullcline.curves` | `win`, `enc`, `xname`, `yname`, `xcolor`, `ycolor`, `x`, `y`, `frozen` | `nullcline.curves` | A plot window's nullclines as segments. |
| `direction_field.field` | `win`, `enc`, `scaled`, `color`, `n`, `du`, `dv`, `grid`, `speed`, `flows` | `direction_field.field` | A plot window's direction field and its flow's trajectories. |
| `equilibrium.found` | `type`, `cplus`, `cminus`, `rplus`, `rminus`, `im`, `values`, `eigenvalues` | always | The result of an equilibrium search. |
| `window.created` | `kind`, `win`, `w`, `h`, `title` | always | A window was made. |
| `window.selected` | `kind`, `win`, `w`, `h`, `title` | always | A window became the active one. |
| `window.destroyed` | `kind`, `win`, `w`, `h`, `title` | always | A window was destroyed. |
| `window.renamed` | `window`, `new_name` | always | A window was renamed. |
| `window.list` | `windows`, `split` | `window.list` | Every open window, whether it is shown and its group, and the split view, sent again when it changed. |
| `autox.diagram` | `op`, `view` | always | The autoX diagram as data, each view of it; the rest of its fields depend on op (axes, reset, add, views). |
| `autox.info` | `info`, `stab`, `stop`, `notes`, `start_refined` | `autox.info` | autoX's info strip and stability circle, and why the last branch ended. |
| `autox.jobs` | `running`, `queued`, `done`, `jobs` | always | A run of branch jobs (follow_all_branches) changed: how many jobs run, wait to start and have ended, and each running job's points so far; the last one is the run's end. |
| `autox.joined` | `jobs` | always | A run of branch jobs (follow_all_branches) was joined: each job that kept its points, with its key and the branch its joined points carry. |
| `autox.summary` | `branches`, `follow`, `lines` | always | A run ended: per branch what it found and why it stopped, what can be followed from the points found, and the lines autoX's Output shows (the same text). |
| `autox.options` | `numerics`, `pars`, `axes`, `marks` | `autox.options` | autoX's options as data. |
| `autox.script_runs` | `open`, `file`, `model`, `runs` | `autox.script_runs` | The open .autox script's runs in order: each one's name, what it starts from, whether it has run and the error that refused its last attempt and why it was not made when its start lay on a branch the diagram holds (each null when none). |
| `autox.view` | `earlier`, `show`, `active`, `views` | always | autoX's hidden branches, the active view and each view's zoom. |
| `array_plot.shown` | `title`, `nx`, `ny`, `values`, `enc`, `colormap`, `ramp`, `zmin`, `zmax`, `tlo`, `thi`, `first_row`, `tag` | always | The array plot's cells and colors. |
| `animation.state` | `pos`, `rows`, `fly`, `grab`, `skip`, `speed`, `loaded`, `open` | always | The animation's state for its slider and toggles. |
| `animation.frame` | `pos`, `rows`, `t`, `speed`, `skip`, `dim`, `w`, `h`, `prims` | `animation.frame` | A frame of the animation as data. |
| `kinescope.film` | `op`, `count`, `win`, `cycles`, `delay` | always | The kinescope: capture, reset, play or autoplay. |
| `data.updated` | `rows`, `cols`, `row0`, `start`, `end`, `from`, `col`, `data` | always | Rows of the data table. |
| `run.numerics` | `fields` | `run.numerics` | The main numerics as data. |
| `recording.player` | `file`, `model`, `intact`, `steps` | `recording.player` | A recording opened in the player, and its steps. |
| `recording.press` | `step`, `what`, `index`, `ms` | always | What the player sends next, before it sends it. |
| `keymap.changed` | `op`, `keymap` | always | The keymap, after keymap.get, keymap.set or keymap.reset. |
| `file.result` | `op`, `name`, `ok`, `size`, `sha256`, `data`, `files`, `error`, `file`, `line`, `col`, `source`, `field` | always | The answer to a file command. |
<!-- events:end -->

### What the events carry

The fields and meaning of the events no later section describes (the table above has every event and its fields).

**`hello`**: First event, and again after `session.open_model` or `session.reload_model` loaded a model in its place; `features` are the events `events.subscribe` takes. `lists` are what a form field `*n` picks from: 0 T and every variable, 1 ODE variables, 2 parameters, 3 both, 4 markers, 5 methods (items like `2 Box` start with the number to enter); `line_styles` (above), `colormaps` (above). `defaults` {`pars`, `ics`}: the ODE file's values, one per entry of `session.state`'s `pars` and `ics` in their order (what `default` restores).

**`session.state`**: Current values; `view` maps pixels of the active window to plot coordinates (and has its `title`: what the window plots as text, `W vs V`, which the title bar shows) (x = xlo + (xhi-xlo)(px-left)/(right-left), y likewise with bottom/top) and `autox` those of the autoX diagram, for a readout under the mouse; `theta`, `phi` are the active window's 3D angles (degrees, meaningful when `three`), so a client that turned a 3D plot itself (`view3d`) can confirm the core agrees; `rows` is the number of stored time points, `now` the current state, one value per `ics` entry: where the last run ended or stopped (what Initialconds/Last and `set` `from` `last` copy into the ICs), `win` the active window; `seed` is the seed the last run actually used (each Go, do_range sweep -- Stochastic > Compute's many runs included -- or `--silent` picks and logs one, W71's "a seed per run"; absent before any run in this session); option the numerics' seed to it and Go reproduces that run's data byte for byte; `session` is `{"file": ...}`, the session file last saved or opened (a path as it was given to `save`, the absolute path of one opened); absent before any; `changed` (W209, always sent) is whether the session file the next save would write differs from the one last saved, opened or loaded with (W884): its state text (the values, the options, the views, windows and marks, the generator, the names of the frozen curves), the rows stored and where the run ended, or the autoX diagram's points; a closed autoX view or a graph's label is a change as a parameter is; a save (`session` `save`, Save session, Quit's save, the import of a set file) and the end of a load or of opening a session file make it `false` (the page shows the unsaved dot in its title); a `session.state` sent while a command is still running repeats the `changed` the last state measured, and the state that ends the command measures it again; `can_undo` and `can_redo` say whether the table's `undo` and `redo` have a value edit to take back or put back ("Undo and redo of value edits" below); `sets` lists the model's named sets (W323): each one's `name`, the `scopes` it holds entries of (`parameters`, `initial` and the option groups a set may hold) and, for a set an import brought, its `file` (read-only in the window; the sections' Sets lists mark it); `unavailable` (W774) lists the commands that cannot run now, each as `{cmd, reason}`: `animation.export` ("needs an animation loaded"), `kinescope.export` ("needs captured frames") and `array_plot.export` ("needs an array plot"); the File > Export > Several window and the File menu grey the item of each with its reason, and the command refuses to run with the same words (a command's `requires_session`: an export needs its animation, frames or array plot), so the list is empty (`[]`) when all can run; `recording` is there while a recording runs ("Recordings"): the steps recorded so far and the note set for the next one; `player` while a recording is open in the player ("Playing a recording"): `step` the next step to run (the number of steps at the end), `running` the step running (-1 between steps), `playing`, `speed`, `fast` (running steps with no pace to a `from` step), `intact` (the fingerprint matches).

**`job.live_state`**: The solver's doubles for every ODE/Markov state at the latest output step of a running integration, paced at the input interval, with no subscription ("Live integration state (W200)"); `rates` as `state.rates` ("Recording startup and all-state inspection"). The final `state` follows.

**`job.stopped`**: The command's computation was cancelled; sent before its `session.state` and `done`. `at` says where it stopped: `{"what":"integrate","rows":N,"t":T}` for an integration, N the rows in storage (as `state.rows`) and T the time of the last one stored (9 digits: the stored single-precision value exactly); `{"what":"autox","branch":B,"point":P}` for an autoX run, P the last point it stored on branch B (the end point the cancel adds, as in the diagram's data; a run of branch jobs, W606: B and P as the joined diagram numbers them, and `"jobs":[{"key":[0],"state":"finished"},{"key":[1],"state":"stopped","point":N},{"key":[1,4],"state":"never_started"},...]`, every job in the order they are joined in, its `key` (the root's index, then for each generation the point it was found at doubled, plus one for its -step_size run), its `state` (`finished`, `stopped` at its point N, counting the end point the stop makes, or `never_started`: the run was stopped while it waited, or before it stored a point) and, for a stopped one, its `point`); `{"what":"ani","frame":F}` for the animation's Go, F the frames it had shown (W59b); `{"what":"download","bytes":B,"size":S}` for an update's download (`update.download`), B the bytes received and S the file's size (the log says it too: stopped at B of S bytes; a recording never replays it, the replay downloads nothing, W690); `{"what":"other"}` for anything else. The recording player replays the interruption from it (see "Playing a recording without an interface").

**`recording.player`**: A recording opened in the player ("Playing a recording"), sent when its model has loaded and again after a `recording.set_step_note`: the `.recx` (absolute path), its model's file, whether its fingerprint matches (`false`: it was changed after it was made; it plays all the same), and its steps, each its line's object ("Recordings": `step`, `cmd`, `answers`, `view`, `abort`, `during`, `files`) with its `note` ("" for none).

**`recording.press`**: What the player sends next, before it sends it: `what` `answer` (`answers[index]`, a dialog's or a choice's answer) or `cmd` (the step's `cmd`); it goes `ms` milliseconds later (the pace at the speed set), so the page shows it first; 0 while running to a `from` step. A step's first `press` tells the page the step runs: the questions it asks until its `state` with `player.running` -1 are the player's to answer, never the page's (a `pixels` ask excepted).

**`session.message`**: Status text. Results (a fit outcome, mean, Liapunov exponent, saved BVP point, or autoX toggle) use `bottom` (W133). `box` with empty text removes a hint box. An `error` carries its place ("Errors" above, W140): `file` with `line` 0 is a file the command could not read (W118), which web2 offers to add and run the command again.

**`job.progress`**: Computation progress, at most 10 a second.

**`session.saved`**: The save owner's result for this exact destination; only `true` authorizes delivery after the command's `done` (W129).

**`equilibrium.found`**: Result of Sing pts. `eigenvalues`: the Jacobian's `[re,im]` pairs, one per variable; absent for a delay equation.

**`session.source`**: File/Prt src.

**`session.equations`**: One `dX/dT=...` line per equation.

**`animation.state`**: Animation state for its slider and toggles, sent with every frame drawn and after every animation command: `pos` the row the next step starts from, `speed` the ms between frames of Go, `loaded` 1 when an `.anix` file is loaded, `open` 1 while the animation window exists. `animation.frame` is a frame as data, for a client that asked (`events.subscribe`); see "The animation as data".

**`array_plot.shown`**: The array plot (the array plot surface; W492, #556 made it data only): `ny` rows of `nx` cells, row by row, `values` their numbers (as a series column; `null`/NaN off the stored rows and columns), `colormap` the session's color scale by name and `ramp` its 256 colors from the low end to the high one: a cell is the ramp's color at floor(256 * fraction), fraction being (value - `zmin`) / (`zmax` - `zmin`) clamped to 0..1 (core/colormap.h `ramp_color`); with `zmax` not above `zmin` no cell is colored. `tlo` and `thi` are the times of its first and last row, `first_row` the stored row its first row of cells shows (`array_plot.scroll`'s argument). `tag` the range-saving frame's text. Print writes the same cells and colors as a PDF.

**`kinescope.film`**: Kinescope. The client keeps the frames: on `capture` it copies window `win` as it is drawn now; `play` shows them, `autoplay` plays `cycles` times `delay` ms apart.

**`data.updated`**: Rows `from`.. as [T, column `col`, `col`+1, ...]; `null` for NaN. Sent for a `data.page` request (as its `done`'s `rows` too) and after any command that changed the data while the client shows the data table.

**`session.error`**: The model did not load: sent instead of `hello`, then the program exits (see "A model that does not load").

**`file.result`**: The answer to a `file` command (see "Files" below).

**`keymap.changed`**: The answer to a `keymap.get`, `keymap.set` or `keymap.reset` command.


In browser mode (`xppautX model.ode`) events stream from `/events?t=TOKEN`.
Commands are POSTed to `/cmd?t=TOKEN`, one per request (a body of several
lines gives several commands). xppautX answers each connection on a thread
of its own, so a connection that sends nothing (a browser's preconnect) or a
stalled upload holds up no command, `run.stop` above all; two POSTs in flight at
once may therefore reach the core in either order, and a client that needs
its order sends the next one once the last was answered, as the page does.

The token is 128 random bits from the system's random source (`getentropy`,
`rand_s` on Windows), made once at start, and it is the only thing that
authenticates a request to `/events`, `/cmd`, `/leave`, `/files` and
`/download`: a missing or wrong one gets `403` before anything else is read. It
travels in the query (`?t=`) because the window and the system browser open the
page by its address, and a browser's `EventSource` cannot send headers, so the
address that carries it is the one channel both have. It is printed on the
`XPP:` line and is then in the browser's address bar and history, the user's
own; the window's title shows the model's name, not the address. The server
listens on 127.0.0.1 only, so another machine cannot reach it, and a page on
another site cannot read the token (the same-origin policy), so it reaches a
request only from this user's browser or a program the user runs. If the
system's source fails, xppautX logs why and exits without opening its port: it
never falls back to a weaker source.

A request target (the path and query together) over 1023 bytes is refused with
`414 URI Too Long`, whole; it is never cut to a shorter path that might match
something. An unknown method is `405`.

A client may number its commands (W124): `/cmd?t=TOKEN&p=PAGE&n=N`, `PAGE`
its own id (1 to 64 letters, digits, `-` or `_`; the page uses 32 random hex
digits, new on every load) and `N` 1, 2, ... in the order it sends them. A
POST that failed with no answer (a connection the browser or the network
dropped, before or after it got there) can then be sent again as it was:
xppautX remembers the last number each id's commands reached the core with
and answers a number not above it with 204 without running the command a
second time. The page does that, after 0.1, 0.3, 1 and 3 seconds, and says
the command did not reach xppautX only when all of these failed too; a
status it got back (403, 413, 400) it never sends again. One of `p` and `n`
without the other, or either malformed, is 400 "bad command number". A
command without them (a script, `curl`) runs as it comes, each time it is
sent.

When the page goes away (web2's `pagehide`, browser mode only: the desktop
window closes through its own path) it POSTs `/leave?t=TOKEN` with
`navigator.sendBeacon` (204; 403 without the token). xppautX then waits about
2 seconds for an event stream to connect again, which a reload does within
that, and ends the program as the watchdog would (no `session.bye`, no page left to
tell) if none has and no other stream still answers. This includes a program
that has stopped on an error (no `session.bye`, `exit` `code` 1) and only serves its
log: it keeps serving while a page is open and ends the same way once the
last page has left (W112), though not if no page ever connected. A page that vanishes
without a word (a crashed browser) is found by the heartbeat, an SSE comment
every 2 seconds, and ends the program after 10 seconds without a page. Before
closing, the browser-mode page also asks the browser's own "Leave site?"
(`beforeunload`): closing the tab loses the session.

Two more events come from the host, not the server: `session.log` {`text`} carries what the
server printed on stderr (xppaut reports model errors, such as a formula that does
not parse, only there; also when the Windows exe was started with no stderr
at all, as from Explorer: the host gives the stream one, T27), in chunks cut
anywhere, which the page joins into lines and classifies line by line, and `exit` {`code`} says the process ended. The page
shows one error at a time in a red box (the newest replaces it and the next
command clears it; a load failure or crash stays with the output that explains it)
and keeps everything under "Messages".

### The autoX diagram as data

A run beginning a segment carries `parameters`, the branch's `[name,value]` pairs in model order, at full precision (W339, [#400](https://github.com/MuhammadMoustafa/xppautX/issues/400)). Its point coordinates resolve the continued values over these immutable constants.

The server sends the autoX diagram's points (the selected autoX view) as data, so that
a client draws it and can zoom, pan and name the point under the mouse
without a round trip. The data describe exactly what XPP's diagram shows
(and what PDF and SVG export draw): after `autox.hide_earlier` (Clear) it
is empty (web2 does not send it: its Clear only hides the branches so far).
An Axes change (the AutoxPlot form, last 1 par, last 2 par), File/Load
diagram and File/Reset diagram draw the diagram again at once, so a client
always holds the diagram in the current quantities without a reDraw.

A point is one `add_point()` of `core/autox_nox.cpp`, in the quantities the
axes plot (`autox_xy_plot`: the parameter against the maximum, norm,
period, ... of the Axes option), in the order it was plotted.

**Views of the diagram** (W50). The one diagram has any number of views
(at least one), each with its own axes (plot type, variable, parameters,
ranges) and zoom: I-V beside I-gca in two-parameter work. Every `diagram`
event names its `view` (`"diagram_1"`, `"diagram_2"`, ...) and applies to that view's points and
axes; a client keeps one list per view. Every view holds one entry per
point of the diagram, in the same order, so a point's index is the same
in every view (the grab, `info.point`, Clear's `earlier`): a point a view
does not plot (a one-parameter point in a two-parameter view, a
two-parameter point in another) comes with `d` 0 and `x`, `y` `null`. One
view is the active one (`autox.view`'s `active`): the Axes menu (the AutoxPlot
form, zoom, Fit, Scroll, last 1 and 2 par, Default), the exports, the info
strip and a Run go by its axes (its parameters are the ones a run
continues in), and a grab's point by its data.

- `{"ev":"autox.diagram","op":"views","n":N,"names":["diagram_1",...]}` lists
  the open views in display order. The client preserves each named view's
  data and drops names absent from the list. Names stay unchanged when a
  preceding view closes.
- `{"cmd":"autox.new_view"}` adds a named view with the active
  one's axes and makes it active (the Axes menu's New view does the same).
  `{"cmd":"window.select","window":"diagram_1"}` selects it;
  `{"cmd":"window.close","window":"diagram_1"}` destroys it (the
  diagram is the session's and stays). Destroying the last view closes autoX;
  File/autoX reopens it. `window.hide` and `window.show` take a view off
  the screen and bring it back with its axes and zoom. These are views (kind `v`),
  queued while autoX computes, while each view receives the run's points.

- `{"ev":"autox.diagram","op":"axes","view":"diagram_1", xmin, xmax, ymin, ymax, x0, y0, wid, hgt, plot, xlabel, ylabel}`:
  the diagram was drawn again at these axes (`plot` is the view's
  projection, by name: `maximum`, `norm`, `maximum_and_minimum`, `period`,
  `two_parameter`, `frequency` or `average`; W491); the points are unchanged. Pixel `x0 + wid*(x-xmin)/(xmax-xmin)`,
  `y0 + hgt - hgt*(y-ymin)/(ymax-ymin)` of the selected autoX view is (x, y) in the
  core's pixels (what a pixel answer to a `grab` or `rubber` ask means).
- `{"ev":"autox.diagram","op":"reset","view":"diagram_1","keep":k, ...the axes fields}`: drop every
  point of that named view after the first `k` (all of them for 0), then the axes as above.
- `{"ev":"autox.diagram","op":"add","view":"diagram_1","from":n,"runs":[...]}`: points `n`, `n+1`, ... of view v
  (`n` is the number of points the client holds) in runs of points that
  share their branch, kind and style and whose numbers count up by one:

| run field | meaning |
|---|---|
| `br`, `pt` | branch, and the number of the run's first point (absolute values) |
| `ty` | 1 stable steady state, 2 unstable steady state, 3 stable periodic, 4 unstable periodic, 5 not applicable: a steady point of a boundary value or homoclinic branch, which has no stability (core/autox_codes.h DiagramPointType, W866) |
| `calc` | present only on a point of a boundary value or homoclinic branch: `boundary_value` or `homoclinic` (its branch kind, W866). Such a point has `ty` 5 and `stable` false |
| `stable`, `periodic` | what `ty` is (W118): stable or not, a periodic orbit or a steady state; what a client reads. `stable` is false for `ty` 5 |
| `f2` | two-parameter curve (1 limit point, 2 limit point of periodics, 3 Hopf, 4 torus, 5 branch point, 6 period doubling, 7 fixed period, 13 neutral saddle); absent for one parameter |
| `d` | how it is drawn: 0 not at all (the next line starts from it), 1 a line back to the point before it, 2 filled circles of radius 3 at y and y2, 3 open circles |
| `c`, `lw` | color (a color: `foreground`, `#rrggbb`, see "Colors") and line width |
| `new` | 1: the run's first point starts a new line (no line back) |
| `from` | the label the continuation that computed the run's first point started from (Auto.irs: the point Grab took), on the first point of such a continuation only; absent otherwise, and for a diagram loaded from a file or computed before autoX kept it. A periodic branch's `from` names the Hopf point it bifurcates from |
| `job` | the branch job that computed the run (W606, `follow_all_branches`): its number among the jobs that kept their points, counted from 1 in the order they are joined in; absent for a run that is not a job's, and for a diagram loaded from a file. A run never joins one of another job |
| `live` | a running branch job's points, drawn as they are stored (W620, `follow_all_branches`): the job's id as `autox.jobs` gives it, from 1; absent for the diagram's own points. A live run's `br` and `pt` are the job's own (the join renumbers them), its `from` is left out, its `lab` entries carry the type and the number 0 (typed, not numbered; the join's labels are numbered), and it carries no `parameters`. Runs of different jobs are never one run, and their points arrive interleaved. The join replaces them: see "Branch jobs' points live" |
| `jac` | how the Jacobian of the autoX run that computed the run was formed: `difference` (XPPAUT's forward differences) or `exact` (the Numerics' Jacobian at that run, W278); a run never joins one with another option, so one diagram can hold both |
| `x`, `y` | the values, one per point (`null` for NaN) |
| `y2` | the second value (the minimum, for hi and lo), when it differs from `y` anywhere in the run |
| `lab` | [[index in the run, label, type (a point type's name, from hello's `point_types`: `end`, `fold`, `hopf`, `branch_point`, `period_doubling`, `neimark_sacker`, `user_point`, `no_convergence`, `bogdanov_takens`, `cusp`, `zero_hopf`, `generalized_hopf`, `resonance_1_1` to `resonance_1_4`, `fold_flip`, `fold_neimark_sacker`, `flip_neimark_sacker`, `double_neimark_sacker`, `snic`, `homoclinic`, `heteroclinic`, `hopf_end`, `branch_closed`, `cycle_fold`, `cycle_branch_point`, `output`, `regular`)], ...] for the labelled points |

On equilibrium fold curves, BT means Bogdanov-Takens (stored ITP -21), CP cusp
(-22), ZH zero-Hopf (-23). On Hopf curves the encodings are BT -31, GH
generalised Hopf -32, and ZH -33. GH uses the first Lyapunov coefficient.
These are typed `AutoxPointKind` values in `core/autox_codes.h`; `ty` remains
the stability classification. Their location uses the same pipeline as the
other special points (W364, #426).

A run of autoX sends `add` events as the points come, at most a few a
second. A redraw that plots the same points at other axes
(reDraw, Fit, zoom, scroll) sends only `axes`: the server
compares the points it plots again with what it sent, and only when they
differ (another Axes quantity, new points) does it send `reset` with how
many still agree and `add` for the rest. The points of a redraw go out
when the redraw is over, not while it runs. A new autoX window starts empty.

**`autox.info`**: what the autoX window's info strip and stability circle
show, as data, for a client that asked with
`{"cmd":"events.subscribe","events":["autoxinfo"]}`. It is sent at the end of that
command, and then whenever what it says changed: before every ask (so
every step of a grab brings the point's strip and circle before the grab
asks again), at the end of a command, and at most ten times a second while
autoX runs; a command that changes neither sends none. A redraw of the
diagram (reDraw, new axes, a loaded diagram) leaves the strip and the
circle as they were: after a run, the run's last point; after a grab, the
grabbed point. core/autox_data.cpp
keeps it, from what autox_nox.cpp shows there; `stop` comes from
core/autox_stop.cpp, which autox_lib1.cpp tells where it ends a branch (T23).

```
{"ev":"autox.info",
  "info":{"point":18,"br":1,"pt":19,"type":2,"sym":"HB","lab":2,
         "par":[{"name":"iapp","value":0.2624638},{"name":"phi","value":0.2}],
         "norm":0.2891081,"var":"V","u":-0.1989438,"per":14.44537,"x":0.2624638,"y":-0.1989438,"y2":-0.1989438},
 "stab":{"periodic":0,"circle":[[0.9069413,0.4214016],[0.9069413,-0.4214016]],
         "eig":[[6.093e-05,0.434962],[6.093e-05,-0.434962]]},
 "stop":{"why":"limits.parameter_max","text":"parameter iapp reached limits.parameter_max (0.5)","br":1,"pt":49,
         "value":0.5048396225954056,"limit":0.5},
 "notes":["Br 1 Pt 12: a Hopf bifurcation (HB) between points 12 and 13 was not located (the corrector did not converge); it is missing from the diagram"]}
```

| field | meaning |
|---|---|
| `info` | the point the strip shows: the one a grab's cursor is on (the strip changes only while grabbing); `null` before a grab, and in a new autoX window |
| `info.point` | its index in the `diagram` data (the points the client holds, the same index in every view), -1 when they do not have it (after Clear, or a load not drawn yet) |
| `info.br`, `pt`, `type`, `calc`, `sym`, `lab`, `f2` | branch and point number (positive, as in `diagram`), `type` as a run's `ty` (1 stable steady state .. 5 not applicable, with `stable` and `periodic` as a run's), `stability` the same as a name: `stable`, `unstable` or `not_applicable` (a boundary value or homoclinic branch, W866; the CSV's `stability` column says the same), `calc` (only on those branches) the branch kind: `boundary_value` or `homoclinic`, the label's type (a point type's name, `end`, `fold`, `hopf`, ...; `info.sym` is the name, its mark and label come from hello's `point_types`), the label (0 for none), and for a two-parameter point its curve kind as `f2` |
| `info.jac` | `difference` or `exact`: the Jacobian option of the run that computed the point (as a run's `jac`) |
| `info.par` | the continuation parameter's `name` and `value`, and the second parameter's for a two-parameter point (the strip then shows both; for a one-parameter point it shows a blank name and 0) |
| `info.norm`, `var`, `u`, `per` | the norm, the variable of the Axes option and its value, the period: `null` for a steady state, which has none (W858, [#939](https://github.com/MuhammadMoustafa/xppautX/issues/939)), except at a Hopf point or on a Hopf or neutral-saddle curve, where the orbit it starts has one; the strip shows the period of a periodic orbit only |
| `info.x`, `y`, `y2` | where the active view plots the point, in the quantities of its axes (another view's are its own `diagram` data's point `info.point`) |
| `stab` | what the circle shows: the point autoX computed last, or the grab's cursor; `null` before any |
| `stab.periodic` | 1: `circle` holds the Floquet multipliers of a periodic orbit; 0: e^λ of each eigenvalue λ of a steady state (XPP keeps them so: inside the unit circle is stable) |
| `stab.circle` | `[re,im]` per variable, the values themselves (the X11 circle clamps them to ±1.95). All `[0,0]`: not computed. Always a stored diagram point's own values, while autoX runs and while grabbing alike (core/autox_stability.h). autoX computes a steady state's eigenvalues and a periodic orbit's multipliers at every point it stores, a run's first point included (W858): a run restarting from a stored point of the same orbit (a PD, TR or NS point of a periodic branch, for a two-parameter curve of orbits) or from a steady Hopf point (the zero-amplitude orbit, whose multipliers are exp(lambda T) of the Hopf point's eigenvalues) takes that point's values, and otherwise the first point's pencil gives them. A Hopf start's first point (a periodic branch from a Hopf point) is critical: its multipliers are exp(lambda T) of the Hopf point's eigenvalues, but its sign (`ntot`, the stability in the diagram and the CSV) is the branch's next point's, the limit of its cycles' stability as the amplitude goes to zero (W858). A periodic run from a point of another kind (a two-parameter run, a period doubling's branch switch) starts with none; a run from a Hopf point takes the zero-amplitude values above; a two-parameter curve of periodic orbits (a limit point's, a period doubling's, a torus') has none at all, autoX computing no multipliers along it. (XPPAUT stores the last values computed with every point, so its first points carry those of another point.) |
| `stop` | why the run's last branch ended; `null` until one ends, and again when a run starts or autoX's window is new. autoX labels the end EP (a limit, Max points, Stop, a Mark value) or MX (no convergence); this says which |
| `stop.why` | `parmin` / `parmax`: the continuation parameter went below Par Min (RL0) / above Par Max (RL1); `normmin` / `normmax`: the norm autoX checks went below Norm Min (A0) / above Norm Max (A1); `npts`: the branch has Max points (NMX); `user`: Stop (a `run.stop`); `mark`: a Mark value set to stop (autoX's UZR endpoint); `jacobian`: the exact Jacobian was not finite (W275: an error with an action follows); `noconv-min`: no convergence even at the smallest step (Dsmin); `noconv-fixed`: no convergence with a fixed step (IADS 0); `noconv-switch-min`, `noconv-switch-fixed`: the same while switching to a bifurcating branch; `no_second_branch`: the first step of a branch switch from a cycle's branch point, along the second tangent, did not converge down to `step.min`: no branch of cycles was found to leave the point that way (W963); `noconv`: no convergence, how not noted. A no convergence's `text` names the Newton options that gave up (`ITNW`, `EPSL`, `EPSU`) and, when the last linear solve was singular, its smallest pivot (W491); it is logged as a WARN where autoX's Output is not shown |
| `stop.text` | the reason in words, to follow "Stopped: " (the page's status strip); autoX's Output gets the line `Branch 1 stopped at point 49: parameter iapp reached Par Max (0.5)` for every branch that ends |
| `stop.why` | `limits.parameter_min` / `limits.parameter_max`: the continuation parameter went below `limits.parameter_min` / above `limits.parameter_max`; `limits.norm_min` / `limits.norm_max`: the norm autoX checks went below `limits.norm_min` / above `limits.norm_max`; `limits.steps`: the branch has `limits.steps` points; `user`: Stop (an `abort`); `mark`: a Mark value set to stop (autoX's UZR endpoint); `jacobian`: the exact Jacobian was not finite (W275: an error with an action follows); `noconv-min`: no convergence even at the smallest step (`step.min`); `noconv-fixed`: no convergence with a fixed step (`step.adapt_every` 0); `noconv-switch-min`, `noconv-switch-fixed`: the same while switching to a bifurcating branch; `no_second_branch`: the first step of a branch switch from a cycle's branch point, along the second tangent, did not converge down to `step.min`: no branch of cycles was found to leave the point that way (W963); `noconv`: no convergence, how not noted; `snic`, `homoclinic`, `heteroclinic`: a branch of cycles whose period grew over 5 points to twice its shortest while its orbit lingers (a mesh point's speed at most 1e-6 of the fastest's) near the equilibria the `text` names: one with a zero eigenvalue, one saddle, two or more saddles in turn (W518: the end point's type is that name); `period_unbounded`: the same with equilibria that fit none of them, the end an `end`; `hopf_end`: a branch of cycles whose amplitude fell over 3 points to at most 0.001, or whose parameter turned round within one step of the Hopf parameter the line of the squared amplitude through the last two cycles gives (W612), where the equilibrium at the orbit's mean has a complex pair with real part at most 0.01 of its imaginary part (W604: the end point's type is that name; its parameter, states and period are the Hopf point's: the line of the squared amplitude to zero, the equilibrium there, 2 pi over its pair's frequency); `branch_closed`: the branch came back to its start, every parameter and state within 8 times EPSS (1 + |a|) of it (W604). A no convergence's `text` names the Newton options that gave up (`newton.max_iterations`, `newton.parameter_tolerance`, `newton.state_tolerance`) and, when the last linear solve was singular, its smallest pivot (W491); it is logged as a WARN where autoX's Output is not shown |
| `stop.text` | the reason in words, to follow "Stopped: " (the page's status strip); autoX's Output gets the line `Branch 1 stopped at point 49: parameter iapp reached limits.parameter_max (0.5)` for every branch that ends |
| `stop.br`, `pt` | the branch and point number of the end (positive, as in `diagram`) |
| `stop.value`, `limit` | what crossed the limit and the limit: the parameter and `limits.parameter_min`/`limits.parameter_max`, the norm and `limits.norm_min`/`limits.norm_max`, the point count and `limits.steps`, the step size and `step.min`, the period for a global end (`snic`, `homoclinic`, `heteroclinic`, `period_unbounded`; the limit `null`), the amplitude for `hopf_end`, the parameter for `branch_closed`; `null` where there is none |
| `notes` | what the run lost or could not trust, in words (W491): a special point autoX gave up locating (the corrector did not converge, its test does not apply, or not in `newton.max_location_iterations` iterations and not bisected: the point is missing from the diagram), or one it located and refused because its test is a jump, noise or a double zero, not a smooth crossing (`was not accepted at parameter ...`, W545), or a branch point of cycles whose test, a ratio of determinants, is beyond the size a crossing within the step gives (the same words, W547), Floquet multipliers that are inaccurate (period doubling and torus detection are off until they are accurate again); `[]` for none, cleared when a run starts or autoX's window is new. Each is also written in autoX's Output (`Warning: ...`), or logged as a WARN where autoX's Output is not shown |
| `start_refined` | `true` when the run's start was a steady state whose residual was above `newton.state_tolerance` and Newton's method (the Sing pts options) refined it before the run (W495, #559); `false` otherwise. Cleared when a run starts |
| `stab.eig` | steady states only: the eigenvalues λ = log z of the `circle` values, `[null,null]` where z is 0 (Re λ below about -745); the imaginary part is only known modulo 2π, its principal value |

Cycle-curve resonances use AUTO-07p's signed point codes: `-55` for R1 on
a fold curve, `-76` for R2 on a flip curve, and `-85`, `-86`, `-87`, `-88`
for R1, R2, R3, R4 on torus curves. Session diagrams preserve these typed
kinds and the curve's starting kind (W400, #462).

W404 (#466): maps label a Neimark-Sacker point `TR` and a flip `PD`. On map fold, flip and torus curves, `LPD` is fold-flip (28/78), `LTR` fold-torus (23/83), `PTR` flip-torus (77/87), and `TTR` torus-torus (88). Strong resonances use -25 through -28 on fold curves, -75 through -78 on flip curves and -85 through -88 on torus curves. These typed kinds use the same `special_points` booleans and session diagram pipeline as cycle resonances.

Numbers are doubles in the shortest of 15 or 17 digits that reads back
exactly, `null` when not finite. `tools/servercheck.py` checks that the
point is the `diagram` data's point it names and that the circle holds
what autoX printed (its fort.9) for that point, and runs
tools/models/autox_stop.ode into each `stop` reason (`limits.parameter_min` and `limits.parameter_max`, `limits.norm_max`, `limits.steps`, no convergence with a fixed and at the smallest step, and
Stop).

### autoX's options as data

`autoxoptions.special_points` is an object of named booleans `bogdanov_takens`, `cusp`,
`zero_hopf`, `generalized_hopf`, `resonance_1_1` to `resonance_1_4`, `fold_flip`, `fold_neimark_sacker`, `flip_neimark_sacker`, `double_neimark_sacker`, all true by default. `autox.configure_numerics` accepts a partial object, e.g.
`{"cmd":"autox.configure_numerics","special_points":{"generalized_hopf":false}}`. Set all twelve
false to disable all equilibrium, cycle and map codimension-two detection. Invalid names or
non-booleans refuse the whole transaction. Session options require all twelve
lines (`bogdanov_takens true` or `bogdanov_takens false`, etc.); validation precedes application.

What the autoX window's Numerics, Axes (the AutoxPlot form and
the plot type) and Mark values forms edit, as data, for a client with
forms of its own (web2, docs/ui-v2.md T22). **`autox.options`** is sent to a
client that asked with `{"cmd":"events.subscribe","events":["autox.options"]}` at the
end of that command, and then whenever the options changed: at the end of
a command and before every ask. The options exist from the model's load,
before autoX's window opens (a model with more variables than autoX takes
has none, and gets no event). core/autox_options.cpp keeps it. Each option has one name (W531), the same in the
event, `set`, the options file, a model's `continuation` options and the manual; autoX's own names (NTST, DS, MXBF ...) are
read on import only. `suppress_branch_points`, `one_way_branch_switch` and `follow_all_branches` are checkboxes in both forms and use
`true` or `false` in commands and saved options (W499), `output.detail` one of the level names. `follow_all_branches` (W596,
on by default, sent with the run like the others and saved in the session file's options) makes `autox.run` from the current
state (an equilibrium start, a Periodic start from an integrated orbit) continue both directions, +|step.initial| and -|step.initial|, as two
jobs at once, and every branch point (of equilibria or cycles), Hopf point and end of cycles at a Hopf point or a SNIC they find (W605) one more job
(two for a branch point and for the equilibria through an end: +|step.initial| and -|step.initial|; one for a Hopf point's cycles), never twice for one point;
the diagram, `autox.diagram` events and `autox.info` come when all have ended, in the order a queue served in turn would run the jobs (the two directions,
then the jobs the first found by their points, then theirs), repeats dropped, branches and labels numbered so; `run.stop` while the jobs run at once ends both, keeps their points and joins them (how far each got depends on timing); when they run one after another (Threads 1, or a model whose evaluation cannot be shared) it ends the first and the second never starts. A recorded stop is replayed job by job (below).
Off: one run, in the direction the sign of `step.initial` gives.

A run of branch jobs (W606) ends each job on its own. A job that fails (no convergence is a branch end, not a failure: a nonfinite
solution, a job that cannot be set up) ends alone: its points are kept and still start the jobs they found, the others go on, and
a `session.message` error says at once which job (the kind of its branches, the point it started from, the direction), how many
points it had and why, with the option where there is one; the run ends ok and `autox.info`'s `notes` end with "autoX: K of M jobs
ended early (the messages above say why)", counting only those. A cycle branch's end at a SNIC or a Hopf point whose equilibria already lie on an equilibrium branch of the diagram starts no job (W862,
[#943](https://github.com/MuhammadMoustafa/xppautX/issues/943)): `notes` then holds, before the counts, one line per end, "autoX: the equilibria
through the end of branch N where the parameter is P are not followed: they are on an equilibrium branch the diagram already holds (within 8 times
newton.special_point_tolerance = E of it)". An error of the whole run (the diagram's limit, memory) stops every
job as Stop does, finished jobs and the points so far kept, the jobs joined, the error shown once (the command's own, as
for one run). Stop (`run.stop`) keeps the finished jobs, lets the running ones keep their points, drops the queued ones and joins
the rest; the `notes` then say "autoX stopped: F of M jobs finished, S stopped, N never started". The `autox.jobs` event
`{"ev":"autox.jobs","running":R,"queued":Q,"done":D,"jobs":[{"live":3,"key":[0,5],"points":55},...]}` comes whenever those counts change
while the jobs run (a job ended early counts as done), the last one at the run's end (`running` 0, `jobs` empty); `jobs` are the
running jobs in the join's order, each with its `live` id, its `key` in the queue (the integers of the recorded stop's `jobs` below: a
root's index, then the point each job was found at and its direction, level by level) and the points it has drawn live so far (W627, [#699](https://github.com/MuhammadMoustafa/xppautX/issues/699): the live
points sent before the event, never more; a job that ends between two events may be listed only with 0), sent
again as they grow no more often than ten times a second; the diagram's points carry `job` (the run field above).

`{"ev":"autox.joined","jobs":[{"key":[0,5],"branch":3},...]}` (W631, [#703](https://github.com/MuhammadMoustafa/xppautX/issues/703)) comes once,
after the join's points, in every run of branch jobs (`follow_all_branches`; a run of one branch sends none): each job that kept its points, in the join's order, with
its `key` as `autox.jobs` gives it and the `branch` its joined points carry (a job is one run, so one branch: its points' `br` is that
number). A job the join dropped as a repeat is not listed. Nothing is stored per point; the page moves a job's legend options to its branch.

`{"ev":"autox.summary","branches":[{"br":1,"found":[{"sym":"LP","lab":23,"name":"fold","par":"hfix","x":0.2701}],"stop":{"why":"limits.parameter_min","pt":57,"text":"hfix reached limits.parameter_min (0)"}}],"follow":[{"sym":"LP","lab":23,"kinds":["two_parameter"]}],"lines":["Branch 1: fold (LP 23) at hfix = 0.2701; stopped at point 57: hfix reached limits.parameter_min (0)","From LP 23: a two-parameter continuation"]}` (W860, [#941](https://github.com/MuhammadMoustafa/xppautX/issues/941)) comes once when a run ends (`autox.run`, the Run key, an .autox script's run, a stopped or failed run too), after the run's points, whenever the run stored points or ended a branch. Per branch the run made (`br`, the diagram's number): `found` lists the special points it stored on it (`sym` the mark, `lab` the label, `name` the point's type, `par` the continuation parameter and its value `x`, null when not a number); `stop` is the branch's end, `null` when it did not end (`why` the key of `autox.info`'s `stop`, `pt` the point, `text` its words). `follow` lists each found point whose type starts a run (the table hello's `autox_run` gives: `kinds`, the run kinds a point of its type can start). `lines` is the text autoX's Output shows, in the same order: each branch, then the follow lines, then "No branch point or Hopf point to follow" once when `follow_all_branches` is on and nothing found could be followed.

Branch jobs' points live (W620). While the jobs run, each one's points reach the client as they are stored, as `autox.diagram`
`add` events whose runs carry `live` (above), appended to the points the diagram had when the run began: typed (a limit point,
a branch point and a Hopf point are in `lab` with number 0) and not numbered, since the join numbers branches and labels in the
order the jobs would have run one after another, which is only known when all have ended. Only the core's main thread sends them:
the jobs' threads record their points and wake it, and it sends what is new no more often than ten times a second (every one, with
`XPP_NO_THROTTLE`; jobs that run one after another send theirs as they are stored, at the same pace). The `stab` of `autox.info`
follows the earliest running job in the join's order (the info strip, as for one run, is what a grab shows). The join then sends
`{"op":"reset","keep":K}`, K the number of points the diagram had when the run began, which drops every live point, and `add`
events from K with the joined, numbered points (`job`, never `live`); a run with no point to join sends the `reset` alone. A client
that reads `live` runs only to draw them keeps nothing of them past that `reset`. A run of one branch (`follow_all_branches` off)
sends no `live` run.

```
{"ev":"autox.options",
 "numerics":{"mesh.intervals":15,"limits.steps":2000,"output.every":500,"mesh.collocation_points":4,"step.initial":0.02,
             "step.min":1e-05,"step.max":0.02,"limits.parameter_min":-0.2,"limits.parameter_max":0.5,"limits.norm_min":0,
             "limits.norm_max":1000,"newton.parameter_tolerance":0.0001,"newton.state_tolerance":0.0001,"newton.special_point_tolerance":0.0001,
             "mesh.adapt_every":3,"max_branch_switches":5,"one_way_branch_switch":false,"output.detail":"normal",
             "newton.max_location_iterations":8,"newton.max_iterations":7,"newton.full_after_steps":3,"step.adapt_every":1,
             "suppress_branch_points":false,"follow_all_branches":true},
 "axes":{"plot":"maximum_and_minimum","var":"V","par1":"iapp","par2":"phi","xmin":-0.2,"xmax":0.5,"ymin":-0.5,"ymax":0.4},
 "marks":[["iapp",0.25],["T",30]],
 "threads":"auto","threads_auto":4,"threads_max":16,
 "rules":{"mesh.intervals":{"label":"Mesh intervals","integer":true,"min":1,"message":"Mesh intervals must be a whole number of at least 1"},
          "step.initial":{"label":"Step size","nonzero":true,"message":"Step size must be a number other than 0"},
          "output.detail":{"label":"Output detail","choices":["none","little","normal","start_jacobian","extensive","debugging"],"message":"..."}, ...},
 "pairs":[{"lo":"step.min","hi":"step.max","strict":false,"message":"Min step size must be at most Max step size"}, ...],
 "step":{"key":"step.initial","lo":"step.min","hi":"step.max","message":"The size of Step size must be from Min step size to Max step size (its sign is the direction)"}}
```

| field | meaning |
|---|---|
| `numerics` | the Numerics form's fields by their names, in the form's order, with autoX's own name (a search word, read on import only) in brackets: `mesh.intervals` (NTST), `limits.steps` (NMX), `output.every` (NPR), `mesh.collocation_points` (NCOL), `step.initial` (DS; its sign is the direction), `step.min` (DSMIN), `step.max` (DSMAX), `limits.parameter_min` (RL0), `limits.parameter_max` (RL1), `limits.norm_min` (A0), `limits.norm_max` (A1), `newton.parameter_tolerance` (EPSL), `newton.state_tolerance` (EPSU), `newton.special_point_tolerance` (EPSS), `mesh.adapt_every` (IAD), `max_branch_switches` (MXBF, 0 or more), `one_way_branch_switch` (MXBF below 0; boolean `true`/`false`, never 0/1), `output.detail` (IID: `none`, `little`, `normal`, `start_jacobian`, `extensive`, `debugging`), `newton.max_location_iterations` (ITMX), `newton.max_iterations` (ITNW), `newton.full_after_steps` (NWTN), `step.adapt_every` (IADS), `suppress_branch_points` (SuppBP; boolean), `follow_all_branches` (boolean; W596: a run from the current state continues both directions as jobs at once) |
| `axes.plot` | the projection, by name: `maximum`, `norm`, `maximum_and_minimum`, `period`, `two_parameter`, `frequency`, `average` (a client labels it from its name; XPPAUT's numbers 0-4, 10, 11 are read only from an imported XPPAUT `.auto` file) |
| `axes.var` | the variable the y axis plots (Y-axis) |
| `axes.par1`, `par2` | Main Parm and Secnd Parm, two model parameters (`null` if none) |
| `axes.xmin` .. `ymax` | the diagram's axes |
| `axes` | all of it the active view's (see "Views of the diagram") |
| `marks` | Mark values: `[name, value]` per user point, where the parameter `name` (any model parameter) or the period `T` reaches `value` autoX labels the point (UZ) |
| `threads` | the thread count of autoX and sweeps, a program setting (W267) and not an option of the model or the session: `"auto"` or a whole number from 1 to `threads_max`; the same for every model, read from `settings.json` (`threads`) when a model is loaded |
| `threads_auto` | the count `"auto"` gives autoX's collocation on this computer: its physical cores (the performance cores where the system says which), at most 4; a sweep's runs and autoX's two directions use all the physical cores for `"auto"` |
| `threads_max` | the most `threads` may be: the computer's logical processors |
| `rules` | what each `numerics` value takes, by key (W118): `label` (the form's, derived from the key: underscores as spaces and a capital first letter), `boolean`, `choices`, `integer`, `positive`, `nonzero`, `min`, `max` (each only when it holds) and `message`, what a `set` of a value it does not take is refused with; the same table `set` checks with (core/autox_options.cpp num_fields) |
| `pairs` | the values that must be in order: `lo` below `hi` (`strict`) or at most it, and the refusal's `message` |
| `step` | the first step `key` must be from `lo` to `hi` in size, whichever its sign, and the refusal's `message` |

Numbers are doubles in their shortest exact form, the whole-number fields
as integers; `null` when not finite.

`events.subscribe` also takes `diagram`, true or false, (W439, #501). Diagrams
are delivered initially; omitting this field keeps that choice. `false` stops
diagram collection and delivery for this client, while autoX still computes and
stores its complete numerical diagram. `true` replays the current diagram,
including points computed while delivery was off. This switch is independent
of `events`; `events: []` stops the listed data subscriptions. A non-boolean
`diagram` is one command error and changes no subscription.

**`autox.configure_numerics`, `autox.configure_axes`, `autox.configure_marks` and `session.set_threads`** (W516) write
the options without the forms, each part only when given. `autox.configure_numerics` takes any of the Numerics
by their names and `special_points`; `autox.configure_axes` the axes: `plot_type`, `variable`, `parameter1`,
`parameter2` (model names), the four ranges `x_min`, `x_max`, `y_min`, `y_max`, `fit` for Axes/Fit afterwards and
`view` (a diagram view's name: its axes, made the active one; the active one's without it); `autox.configure_marks` the
whole list as two lists of equal length, `parameters` (a model parameter, or `T` for the period) and `values`
(both `[]` for none); mark storage grows with the session. Sent commands and
  session files have a 65,536-mark input allocation budget (W331, [#392](https://github.com/MuhammadMoustafa/xppautX/issues/392)).
  The legacy User action asks for a count, then a form with exactly that many values;
  cancel or one invalid value leaves the entire list unchanged.
Each command checks every value first and sets all or nothing (a refused part of one command changes nothing of
it): a whole number
where the form's field is one; `mesh.intervals`, `limits.steps`, `output.every`, `newton.max_location_iterations`,
`newton.max_iterations`, `newton.full_after_steps` at least 1; `mesh.collocation_points` 2 to 7; `output.detail` one of its
names; `mesh.adapt_every`, `step.adapt_every` and `max_branch_switches` at least 0; the two booleans `true` or
`false`; `step.initial` not 0; `step.min`, `step.max` and the three tolerances above 0; `step.min`
at most `step.max`, |`step.initial`| from `step.min` to `step.max` (T23; checked when one of the three
is given), `limits.parameter_min` below `limits.parameter_max`, `limits.norm_min` below `limits.norm_max`, `x_min` below `x_max`, `y_min` below `y_max`;
names of parameters and variables the model has. A refusal is the command's `done` with `status` `error`, naming the
value: the message the event's `rules`, `pairs` or `step` gives it (`mesh.collocation_points=9: Collocation points must be a whole
number from 2 to 7`), so a client checks a form with the core's rules and
says what the core would.

`threads` (`"auto"` or a whole number from 1 to `threads_max`) is the thread
count (W267). It is checked with the rest, and saved by `prefs::update_prefs`
into the per-user `settings.json` (`threads: auto` or
`threads: 4`; `$XPP_CONFIG_DIR` names the folder) before anything of the
set is applied: a count outside the range, a word other than `"auto"`, or a
`settings.json` that cannot be read or written (it is never overwritten
while it is bad) refuses the whole set (`the thread count must be
"auto" or a whole number from 1 to 16 (this computer's logical processors)`).
A pool already running keeps its count until the next run. The results never
depend on it (W247, W434). The same count is the number of threads `run.range`, `run.double_range`,
`stochastic.compute`, `lyapunov_exponent.compute` over a range and `array_plot.range` compute their
runs on, side by side, when `use_old_ic` is on and the model is compiled with a pure right-hand side (W434, "Sweeps on threads" below). It is not in a session file, and a
recording's replay changes the session's count only, never the file.

autoX's options are saved in the `autox` group of the session's `session.odex`
(core/xpp_session_autox.cpp, write_autox_settings); Reload keeps them in memory.
The forms and `set` change the same fields and show what the other wrote.

`set` is an option (W106): sent while autoX (or anything) computes, the
core takes it at once and applies it after that job's `done`, as a command
of its own (a continuation already running keeps the options it started
with; the next run uses the new ones). `tools/servercheck.py` checks that the
event is what the forms show, that a form's OK and a `set` show in it,
that bad values are refused whole, and that `limits.steps` set to 12 stops the next
run at 12 points.

### The options panels

Every option panel is generated from the option table (core/model_options.cpp, W616). **`hello.options`** is a list of groups
(`integration`, `poincare`, `equilibria`, `sweep`, `continuation`, `diagram`, `plot`, `analysis`, `export`, `output`, the table's
order; a group with only lists, `interface`, has no panel), each `{group, label, rows}`: `label` is the group's name as words, `rows` its
options in the table's order, each `{key, section, label, kind, help, default}` with, as the row has them, `choices` (a choice row's
names), `boolean` (a yes/no), `nonzero`, `minimum`, `maximum` and `exclusiveMinimum` (the limits the JSON Schema of the options block gives it).
`key` is the row's `.odex` key inside its group (`step.min`), `section` the key's part before its last dot (the titled section of the
panel, `""` for none), `label` its last part as words, `kind` one of `number`, `whole`, `name`, `choice`, `choice_set`, `path`, `text`, `sets` and `color`, and
`default` the value a fresh session of the model holds, as text. A page writes none of these. A `choice_set` row (the continuation group's
`special_points`, the codimension-two points a run detects) has its `choices` (the names); its value, in `options.get` and `options.configure`, is the
chosen names separated by commas, in the choices' order, `""` for none, and the page shows one check box per choice, labelled as a choice is. A `sets` row (the output group's `run_set`) names some of
the model's sets: its value, in `options.get` and `options.configure`, is the checked names, one per line in the model's order, `""` for none, and a
value given replaces the whole list (the `.odex` repeats the key, one name each); the page shows the model's sets as a check list.

**`options.get`** (`group`, and `window` for the plot group's graph) answers `{group, values, unavailable}`: each row of the group the
session's method and model use, its value as text (a boolean `true` or `false`, a choice its name, a color as the core writes it), and
the choices the model cannot have, by row and name, with why. **`options.configure`** (`group`, `values`: a map of keys to texts, `window`)
sets some of them: every value is checked first, a bad one or a key the group has no row for refuses the whole set naming it, and a
good set is one undo step. **`output.configure`** is the same for the output group (`values`), and with `option` (a path row's key)
and `file_picker` asks for the file dialog and sets that path to what is picked; File > Output opens its panel. The program's settings are set by `settings.configure` (one group, some of its keys with their values, all or nothing; below), not by a command of their own. command row that has a panel carries its group in `hello.commands[].panel` (`run`'s peers `equilibrium.configure` and
`poincare_map.set` do): the page opens the group's panel in place of the command's form (`panel` is the group, `group:section,section` for the sections a command uses, a `+` when the command keeps its own arguments beside the rows; an argument with `option` is the row of that key, shown in the panel and left out of the form), and the command itself stays the
one scripts and recordings send. `tools/servercheck.py --only options` checks all of it.

### The numerics as data

The main numerics, the Numerics menu's values (W106), as data for a client
with fields of its own (web2's values panel). **`run.numerics`** is sent to a
client that asked with `{"cmd":"events.subscribe","events":["numerics"]}` at the end of
that command, and then at the end of any command that changed them.
core/numerics_options.cpp keeps it.

```
{"ev":"run.numerics","fields":[
  {"key":"total_time","label":"Total time","value":30},
  {"key":"dt","label":"Dt","value":0.05},
  {"key":"store_every","label":"Store every N steps","value":1,"integer":true},
  {"key":"storage_precision","label":"Storage precision","value":"single",
   "choices":["single","double"]},
  {"key":"method","label":"Method","value":"runge_kutta",
   "choices":["discrete","euler","modified_euler","runge_kutta",...]},
  {"key":"jacobian","label":"Jacobian","value":"difference",
   "choices":["difference","exact"]},
  {"key":"subsystem_split","label":"Subsystem split","value":"equations",
   "choices":["equations","run"]},
  {"key":"stop_at_limit","label":"Stop at the limit","value":true,"boolean":true},
  {"key":"relative_tolerance","label":"Relative tolerance","value":0.001,"unused":true}, ...]}
```

Equilibrium and nullcline options are set through their registry commands: `nullcline.set_mesh --mesh N`
and `equilibrium.configure --newton.max_iterations N --newton.tolerance X --newton.jacobian_step X --newton.search_limit X`.
The numerics event retains the keys `nullcline_mesh`, `newton.max_iterations`, `newton.tolerance`, `newton.jacobian_step`
and `newton.search_limit`; the old `set` forms for these keys are unknown commands (W522, #586).

The fields, in the menu's order: `total_time` (the run duration, 0 or more;
a negative value is refused with its place), `start_time`, `store_from`, `dt`, `nullcline_mesh` (nullcline mesh),
`newton.max_iterations`, `newton.tolerance`, `newton.jacobian_step`, `newton.search_limit` (sIng pt ctrl),
`store_every`, `storage_precision` (W613, [#681](https://github.com/MuhammadMoustafa/xppautX/issues/681): what the data table keeps each value as, `single` (a float, XPPAUT's own; the default) or `double`, by name; changing it converts the stored rows and what is derived from them in place, with no question, a double rounded to the float storing it under single keeps), `state_limit` and `stop_at_limit` (a boolean: whether a variable past the limit ends the run),
`method` (its name, `choices` its names, W484 [#548](https://github.com/MuhammadMoustafa/xppautX/issues/548): the key of the
solver table, never its number), `jacobian` (W260:
how every Jacobian of the model is formed, `difference` by XPPAUT's forward differences or `exact`
from the model's own derivatives, by name as `method`), `subsystem_split` (W433: what the independent
subsystems a report shows are split by, `equations` or `run`, by name; with `run` a Poincare section or stop in use
joins every state into one; the solvers keep the equations' split), `relative_tolerance`,
`min_step`, `max_step`, `absolute_tolerance`, `eul_tol`, `eul_iter` (the method's own), `delay` (only
for a model with delays), `bvp_max_iterates`, `bvp_tolerance`, `bvp_epsilon` (bndVal). Each key
is the words of its label, and the XPPAUT words (`total`, `nmesh`, `newt_tol`, ...) are not keys
(W216). A choice's `value` is its name, as are its `choices` (a page shows each as its name with
underscores as spaces and a capital first letter, `runge_kutta` as "Runge kutta"; a label is never
written apart from the name); a yes or no is `"boolean":true` with a `true` or `false` value. `integer` marks a whole-number
field; `unused` one the current method does not use; `advanced` one that tunes how a method works inside (W808; the page folds a section of such rows); `unavailable` the choices the model
cannot have, each by its name with why (`{"exact":"noisy.odex:2:1: uses random numbers"}`: a
model with no exact Jacobian, "Numerics" in docs/manual/06-numerical-parameters.md). The exact
Jacobian is made only when asked for (the model's own `jacobian: exact` option, or `set num jacobian exact`),
so a model's `exact` is offered until it was chosen once: the reason appears after that choice was refused.

**`{"cmd":"set","kind":"num","name":KEY,"value":V}`** (or `"text"`) sets one
field. The core checks the value first and changes nothing on a bad one,
with a `session.message` `error` naming the field (`Numerics: Store every N steps must be a
whole number of at least 1`): a number; `dt` not 0; the tolerances,
`state_limit`, `newton.search_limit`, `newton.tolerance`, `newton.jacobian_step` above 0; `stop_at_limit` `true` or `false`; `delay` at least 0; the whole-number
fields at least 1; `jacobian` exactly a name of `choices`, one the
model can have (`Numerics: Jacobian: exact is not available: WHY`); `method` exactly a name of `choices`, one
the model can use (Volterra only for integral equations, and only it then;
Symplectic only for an even dimension; methods that draw Wiener noise once per step for a model with Wiener noise, W379 [#441](https://github.com/MuhammadMoustafa/xppautX/issues/441); `unavailable` on `method` lists incompatible methods with the reason). W132 ([#184](https://github.com/MuhammadMoustafa/xppautX/issues/184))
uses the same solver picker for the menu, values panel, model options and
set import. A method refusal keeps the previous method; `@ method` rejects
unknown or unsuitable methods at its file and line. A number is no name: `set num method 3` is refused, while
the legacy `@ meth=8` key of a `.ode` (read on import only) means DoPri8(3).
Then it applies the numerics as
leaving the Numerics menu does (the delays' and integrals' memory for a new
`dt` or `delay`, a fresh solver; a method that picks its own steps stores
every output time, store_every 1). The Numerics menu asks for the same fields
with the same checks (W119): a value it refuses shows the same error and
keeps the value before. The fields are the numerics rows of the model's
option table (core/model_options.cpp), which also gives their `@` names
and defaults. An option ("Commands during a command"): sent during a run it
applies when the run ends.

### Colors and line styles (W478, W479, W492; #541, #542, #556)

**Colors.** Every color of ours, in every event, file and command, is one text: `#rrggbb`, `#rrggbbaa`
(the alpha, 00 clear to ff opaque, written only when not opaque) or `foreground`, the color a page
draws dark on a light theme and light on a dark one and a picture draws black. A CSS color name is read (a
form's color field, a `text` command, a file) and written back as hex. There is no color number anywhere
of ours; XPPAUT's 0 to 10 are read in a `.ode` and a `.set` only, as the RGB of XPPAUT's own
table (`foreground`, then red `#ff0000`, `#f06400`, `#ffa500`, `#ffcd00`, `#c8c800`, `#c8eb4b`, `#00e100`,
`#00c8c8`, `#0000ff` and purple `#a020f0`). The alpha is drawn by the page, in SVG (`fill-opacity`,
`stroke-opacity`) and in PDF (an ExtGState). The color of the color scale (the array plot's cells, the
color-coded orbit, the animation's expression colors) is a color of the session's `ramp`.

**Line styles.** A curve, a frozen curve and a new curve's start (the option `line.*`) carry their style as
five keys: `draw` (`line`, `points` or `both`), `dash` (`solid`, `dashed`, `dotted` or `dash_dot`), `width`
(pixels, above 0), `marker` (`circle`, `square`, `triangle`, `diamond`, `cross`, `plus` or `star`) and
`marker_size` (pixels, 0 or more, a radius). XPPAUT's line type (-5 to 1) is read on import only. The page
draws them from `hello.line_styles`, and the PDF and SVG writers from the same table.

**Pictures.** `Graphic stuff` writes a PDF (one page, 640 by 400 points; Helvetica and Symbol, two of the
standard 14 fonts, nothing embedded; no date and no identifier, so the same plot is the same bytes) or an SVG, with
no form: the graph as the panel shows it (W656); a batch run's picture is `output: { picture_file }`, its extension picking
`pdf` or `svg` (a `.ode`'s `@ plotfmt=ps` imports as `<model>.pdf`). PostScript is gone.

### The plot as data

The page (docs/ui-v2.md) draws the plots itself from numbers. Five events carry them, each sent only to
a client that asked with
`{"cmd":"events.subscribe","events":["series","plots","nullclines","dfield","marks"]}` (any of
the names alone works too), at the end of that command and then at the end
of every command after which what it says has changed. Nothing else sends
them, so a command that only redraws sends none. They come before the
command's `session.state` and `done`, in that order: `plot.shown`, the `plot.series`, the
`nullcline.curves`, the `direction_field.field`, the `plot.marks`.

**`plot.series`**: one event per plot window (any open plot `win`), each at the end of
a command after which what that window shows has changed: the stored data
(an integration, Continue, a browser Load or Replace, ...; this changes
every window), the window's curves (Xi vs t, Viewaxes, Graphic
stuff/Add curve, ...), or the window itself (a new one gets its series at
once). The active window's comes first. Switching the active window sends
none: the client has every window's already. A client that shows one plot
keeps the event whose `win` is the active one (`plots.active` or
`state.win`).

```
{"ev":"plot.series","win":"main","rows":601,"three":0,"xlabel":"","ylabel":"","zlabel":"",
 "curves":[{"x":1,"y":2,"z":1,"color":"foreground","draw":"line","dash":"solid","width":1,"marker":"circle","marker_size":3}],"shift":[0,0,0],
 "columns":[{"col":0,"name":"T","data":[0,0.0500000007,...]},
            {"col":1,"name":"V","data":[-0.143999994,...]},
            {"col":2,"name":"W","data":[0.0299999993,...]}]}
```

| field | meaning |
|---|---|
| `win` | an open plot window ID, as in `window` and `plot.shown` |
| `rows` | stored rows: every column has this many values (0 before an integration) |
| `three` | 1 when the window is a 3D plot (then `z` matters) |
| `xlabel`, `ylabel`, `zlabel` | the window's axis labels (Viewaxes), the only place they are sent; a change of a label alone sends the series again; empty means "the plotted column's name" |
| `curves` | the window's curves (`MyGraph->nvars` of them): `x`, `y`, `z` are storage columns (0 is T, `i` is `cols[i]` of `data`), `color` its color ("Colors") and its style ("Line styles": `draw`, `dash`, `width`, `marker`, `marker_size`) |
| `shift` | row shifts of the x, y and z columns (a lag plot): point `i` pairs x row `i - shift[0]` with y row `i - shift[1]`, from row `max(shift)` on |
| `columns` | T and each column a curve uses, once each: `col`, its `name`, and `data`, one value per row (`null` for NaN) |

The values are the stored numbers, each in the shortest text that reads back as
exactly the stored value (a float's under `storage_precision` single, the
default; a double's under double): `output.dat` for the same run holds the same
digits (`tools/servercheck.py` checks this). The base64 float32 encoding
("Binary values") rounds a double to a float. The event carries the whole data every
time, and `version`, a number that changes when the stored data does (an
integration, a browser Load, ...): a series with the version of the one
before shows the same data again (other curves or style of it), another
version other data. The core keeps the series a new run replaces as an
earlier run, drawn lighter under the current one, until Erase or Redraw,
and sends it as a `plot.runs` event ("Display state" below); an `append` from
row 0 starts such a run.

At the start of each integration (its first stored row) the server sends
`session.state` too, so the initial conditions the run starts from (Initialconds/Last
sets them to where the last run ended) show while it runs; `state.now` is
where the last run ended, or stopped.

**`plot.shown`**: the plot windows as a list, sent when anything in it changed
(a window made or destroyed, the active one, a window's axes, curves
or 3D view); its text is compared with the last one sent.

```
{"ev":"plot.shown","active":"graph_1","windows":[
 {"win":"main","title":"main","three":0,"xlo":-0.6,"xhi":1.2,"ylo":-0.25,"yhi":1.2,
  "box":{"xmin":-0.6,"xmax":1.2,"ymin":-0.25,"ymax":1.2,"zmin":-12,"zmax":12},
  "theta":45,"phi":45,"persp":0,"zplane":-1000,"zview":1000,
  "curves":[{"x":1,"y":2,"z":1,"color":"foreground","draw":"line","dash":"solid","width":1,"marker":"circle","marker_size":3}],"shift":[0,0,0]},
 {"win":"graph_1","title":"graph_1",...}]}
```

| field | meaning |
|---|---|
| `active` | the active window: the one keys, Viewaxes, Xi vs t, ... act on (`window.select` selects another) |
| `window.list` | every plot window, by `win`; a window missing from the list was destroyed |
| `title` | the window's name, exactly as written by its user |
| `three` | 1 for a 3D plot |
| `xlo`, `xhi`, `ylo`, `yhi` | the window's axes (Viewaxes, Window/Zoom); in 3D the projected view's |
| `box` | the 3D box (3d-params, Viewaxes in 3D): the data ranges of x, y and z |
| `theta`, `phi` | the 3D view's angles in degrees (3d-params, `3`) |
| `persp`, `zplane`, `zview` | perspective on (1) or off, and its planes |
| `curves`, `shift` | as in `plot.series` |

Numbers are the doubles themselves, in the shortest of 15 or 17 digits that
reads back exactly; `null` for a value that is not finite. `window.new`, `window.close` and `window.close_extra` change the list; `window.select` with a window's name makes it active.

**`nullcline.curves`** and **`direction_field.field`**: what a phase plane shows besides its
curves, one event per plot window, each saying what XPP's window
shows: Nullcline/New, Dir.field/flow and the redraws that draw them again
fill them; anything that blanks the window empties them unless it draws them
again (Erase; Viewaxes to other variables, which redraws without them). So after Erase both are
empty, and a later redraw brings the nullclines back (they are redrawn
while Nullcline/Restore is on) but not the field Erase turned off. Each is
sent at the end of a command when the window's content differs from the
last one sent (compared value for value: drawing the same again sends
nothing), and for every window once after `events.subscribe`. The active window's
comes first.

```
{"ev":"nullcline.curves","win":"main","xname":"V","yname":"W","xcolor":"#f06400","ycolor":"#00e100",
 "x":[-0.596100688,0.475000024,-0.600000024,0.503065467,...],"y":[...],
 "frozen":[{"x":[...],"y":[...]}]}
```

| field | meaning |
|---|---|
| `xname`, `yname` | the variables of the x- and y-nullclines (where their derivative is 0): the window's x and y axes when they were computed; `""` before any |
| `xcolor`, `ycolor` | their colors (`#f06400` and `#00e100` unless the model sets them) |
| `x`, `y` | the x- and y-nullcline as line segments, 4 values each: `[x1,y1,x2,y2, x1,y1,x2,y2, ...]`, in plot coordinates, in the order XPP draws them; empty when the window does not show them |
| `frozen` | the frozen nullclines (Nullcline/Freeze) the window shows, the same colors, each set's `x` and `y` as above |

```
{"ev":"direction_field.field","win":"main","scaled":1,"color":"foreground","n":17,"du":0.1125,"dv":0.090625,
 "grid":[-0.600000024,-0.25,0.305723518,0.952120364,...],"speed":[0.0421,...],
 "flows":[{"color":"foreground","x":[-0.600000024,-0.59258616,...,null,...],"y":[...]}]}
```

| field | meaning |
|---|---|
| `n` | grid points a side (Dir.field's Grid + 1); 0 when the window shows no field (then `grid` and `speed` are empty) |
| `du`, `dv` | the grid's spacing in plot units, x and y |
| `grid` | one arrow per grid point, 4 values each: `[x,y,ux,uy, ...]`, the point and the field's direction there as a unit vector in plot coordinates (`0,0` where the field is 0), x outer, y inner, in XPP's order |
| `speed` | one per arrow: the length of the field's (x, y) components there, in plot units per unit time |
| `scaled` | 1 (Scaled Dir.Fld): every arrow the same length, a quarter of a grid cell's diagonal in XPP; 0 (Direct field): lengths in proportion to the speed, the fastest a whole cell's diagonal. The client scales the arrows to its own grid spacing on screen: a direction in plot units maps to pixels with the axes' scales, so it is normalized after that mapping. |
| `color` | the arrows' color (the window's first curve's) |
| `flows` | Flow's trajectories in this window, one entry per curve of the window (its `color`): `x` and `y` of the points drawn, the trajectories one after the other with `null` (NaN) between two. Points that move less than 1/5000 of the axes from the last one kept are left out |

Values in these arrays are float32 (9 digits in JSON). Dir.field/flow's
Colorize (colored cells) sends no arrows yet.

**`plot.marks`**: what a plot window shows on top of its curves, one event per
window, saying what XPP's window shows there: the equilibria Sing
pts marked (its symbols), Text,etc's text, arrows, pointers and markers,
and Graphic stuff/Freeze's frozen curves. As with `nullcline.curves`, drawing
fills it and anything that blanks the window empties it unless it draws
the marks again: a redraw (Redraw, Window/Zoom, Viewaxes, ...) draws the
text, objects and frozen curves again but not the equilibria, which
XPP's window loses too; Erase clears them all until the next redraw. A
freeze adds its curve at once (the window already shows it: it is the
current curve), and a deleted mark goes at the end of the command that
deleted it (Freeze/Delete and Remove all do not redraw). Sent at the end
of a command when the window's marks differ from the last ones sent, and
for every window once after `events.subscribe`; the active window's first.

```
{"ev":"plot.marks","win":"main",
 "equilibria":[{"x":-0.1425351775676935,"y":0.034048992272573395,"type":"saddle","symbol":"triangle"}],
 "text":[{"x":-0.298305094,"y":0.498503745,"text":"\\1a\\0-point 6","size":3,"font":0}],
 "arrows":[{"kind":"pointer","x1":0.1,"y1":0.2,"x2":0.6,"y2":0.8,"size":0.2,"color":"#c8c800"}],
 "markers":[{"x":0.9,"y":0.1,"shape":"diamond","size":2,"color":"#00e100"}],
 "frozen":[{"key":"first run","name":"frz1","color":"#ffcd00","draw":"line","dash":"solid","width":1,"marker":"circle","marker_size":3,"x":[...],"y":[...]}]}
```

| field | meaning |
|---|---|
| `equilibria` | the points Sing pts marked (Monte Carlo's too), in the order marked, each once: `x`, `y` in plot coordinates (the window's x and y variables at the equilibrium, the doubles themselves: the `equilibrium` event's values for those variables), `type` what its symbol says (`stable`: no eigenvalue with a positive real part; `saddle`: some on each side; `unstable`: the rest) and `symbol` XPP's (`circle`, `triangle`, `box`). 2D windows only |
| `text` | Text,etc's labels: `id` the label's id, which the `annotation.*` commands name it by (`annotation_id`) (it stays its own while the label lasts; a deleted label's is never used again), `x`, `y` where the text starts (its baseline, plot coordinates), `text` as drawn (`\{expr}` already replaced by its value), `source` as written (what the edit dialog starts from), `size` 0-4, `font` (1: all in the symbol font; 0 otherwise), `style` (`normal`, `bold`, `italic` or `bold_italic`, as `hello.text_styles`) and `color` (a color; the page draws style and color, the PDF and SVG output the size and the color, not the style). XPP's markup stays in the text: a backslash and `1` switches to the symbol font, where the Latin letters show Greek ones (`\1a` is α, Adobe Symbol encoding), `0` back to roman, `s` and `S` a subscript and a superscript one size smaller (they add up), `n` back to the baseline and size; any other character after a backslash is dropped. Bytes that are not UTF-8 are Latin-1 |
| `arrows` | Text,etc's arrows and pointers: `id` (as the text's), `kind` `arrow` (only a head) or `pointer` (a head and a shaft), the head's tip at `x1`, `y1`, pointing from `x2`, `y2`; `size` the head's length as a fraction of that distance (half as wide as long); `color` a color |
| `markers` | Text,etc's markers (Marker, marKers): `id` (as the text's), `x`, `y`, `shape` (`box`, `diamond`, `triangle`, `plus`, `cross`, `circle`), `size` (1 is about 1% of the window), `color` a color |
| `frozen` | the frozen curves of the window (2D ones): `slot` (the number `plot.freeze_curve` gave it, which `plot.edit_frozen` and `plot.delete_frozen` take), `key` (its legend text) and `name` (Freeze's Edit form), `color` its color and its style (`draw`, `dash`, `width`, `marker`, `marker_size`, as a curve's), `x`, `y` the values of the curve's x and y columns when it was frozen (float32, as `plot.series`: equal to that `plot.series`' columns then) |

Label and object positions are the stored float32 values, 9 digits.

**Binary values.** After `{"cmd":"events.subscribe","events":["series"],"encoding":"f32"}`
every `plot.series` event (full or append) has `"enc":"f32"` and each column's
`data` is a string (and so is every value array of `nullcline.curves`,
`direction_field.field` and the frozen curves of `plot.marks`, which then carry `"enc":"f32"` too): the base64 (RFC 4648, with padding) of the values as
IEEE float32, 4 bytes each, least significant byte first, whatever the
host's byte order. NaN and infinities travel as they are. That is 5.3
characters a value instead of about 12, and nothing to parse: a million
rows of three columns is 16 MB, which a browser decodes in milliseconds
(`Uint8Array.fromBase64`, or `atob`). The decoded floats are exactly the
JSON numbers read as float32. `events.subscribe` without `encoding`, or with `json`,
means JSON numbers. A client should read `enc` on every event: a server
that does not know the option sends JSON numbers.

**Live runs.** While an integration runs (Initialconds/Go, Continue, a
range, ...), the rows it stores go out as they come for
the active window, at most about once a display frame (60 times a second):

```
{"ev":"plot.series","op":"append","win":"main","from":1200,"rows":2400,
 "columns":[{"col":0,"data":[...]},{"col":1,"data":[...]},{"col":2,"data":[...]}]}
```

| field | meaning |
|---|---|
| `from` | the row the first value of each column is: the client keeps its rows `0..from-1` and drops any others it holds |
| `rows` | the rows the client holds after this event: `from` plus the number of values |
| `columns` | `col` and `data` for the columns of the window's last full `plot.series`, in its order (no names) |

A new integration starts again from row 0, so its first append has `from`
0; Continue's first has `from` equal to the rows already there. The
appends of one command are contiguous: each `from` is the previous
`rows`. When the window's curves change during a command (so the columns
would not be the last full series'), the server sends a full `plot.series` of
the rows stored so far instead and appends after it. A command that
appended ends, before its `session.state` and `done`, with the rows stored since
the last append (one more append) and then

```
{"ev":"plot.series","op":"end","win":"main","rows":20001,"version":7}
```

instead of the whole series again (a million rows are tens of MB): the
client's series is then whole, `rows` rows (what the appends delivered),
and `version` is its data's version, as a full `plot.series` would carry. No
append follows it. When the window's curves changed after its appends,
the command ends with the full `plot.series` instead. A command without
appends ends with the full `plot.series` of a window whose data changed. The
other windows get only their full `plot.series`, after the active one's. A
client that did not ask for `plot.series` gets none of these.

The appends come from the integrator itself (`rows_stored()` in
core/xpp_ui.h, called for every stored row; `plot_data_rows_stored` in
core/plot_data.cpp sends at most one append per 1/60 s, so a page that
draws each on its next animation frame extends the curve at every frame;
W82).

Import XPPAUT session state (File/Import XPPAUT session state, key `r` of the File
menu, `session.import_xppaut_state`; `--convert --statefile` is its headless form, written into the `.odex`) takes an XPPAUT `.set` and nothing else
(W321; our own values are `.odex` sets, `set.load_file`).
The file (positional lines, a value and its label, ending with its model's equations,
`RHS etc ...`) is read whole, every named value checked against the model at its line (the delays, boundary conditions and couplings must be expressions of the model, the transpose's and the array plot's first columns columns of it),
and only then applied in one step: the parameters, initial conditions, numerics, delays,
boundary conditions, coupling, the run position, the active graph, Transpose, the array
plot, the torus and the range options. Nothing is written beside it. The `changes` of the
result (and the one `message.bottom`) name the parts the file actually changed (those that differ from the session); a failure names the file and
the line and changes nothing.

### Undo and redo of value edits

W210: the Session keeps a stack of snapshots of the parameters, the initial
conditions (and a delay equation's history) and the numerics, the values a
Reload carries over. Each of `set`, `value.set_parameters`, `value.set_by_formula`, `value.slide`, `set.apply`, `set.restore_defaults`, `value.import_file`, `set.load_file` and `initialconds`' Last (Run from last state, which overwrites
the initial conditions) pushes the values as they were before it applies;
a push forgets what could be redone. The registry commands `value.undo` and `value.redo`
(kind `option`: during a run they wait
for its end like any value edit) bring back the top of the undo or the redo
stack in one step, whatever the snapshot held (the values panel, the tables
and the delay setup follow), and put the values they replaced on the other
stack. With nothing to take back or put back they fail with an `error`
naming the command (`state.can_undo` and `state.can_redo` tell the client
first). The stacks hold the last 100 snapshots (`MAX_VALUE_UNDO`,
core/value_undo.h), the oldest dropped first; a load starts them empty. Runs,
plots, data, files and the session file are not part of a snapshot, so an
undo does not change which file Ctrl+S saves to.

## Session files

A session file, `name.snapx` (W57, core/xpp_session.cpp; its pure part,
the member names, the manifest and the model's members, core/snapx.h),
is a zip of ordinary files, in this order:

| Member | What it holds |
|---|---|
| `session.odex` | the state (W322): one file in `.odex` syntax (docs/odex.md "Session files"): `version 4`, a `par` line for every parameter and an `init` line for every variable of the model, an `options` block with every saved option row (the numerics, the Jacobian included, the sweeps, ranges, Transpose, array plot, torus and coupling options) under the option table's groups and keys, and one `session { ... }` statement: the manifest keys `model` (the model's own file, as the model names it) and `data` (true when `data.npz` is there); `run` (the run's position and, in `ending`, the values the last run ended at), `delays` and `boundary`; `sliders`, a list (at least the three model-option slots, at most 256) of groups of `name` (empty clears it), `low`, `high` and `step`; `random` (`seed`, the next Go's; `wiener` and `ou`, the Wiener parameters' and the Ornstein-Uhlenbeck processes' current values; `generator`, the generator's state as one quoted text); `nullclines` (a `current` group and a `frozen` list of groups, at most 10000, each pair with its `x_axis` and `y_axis` (variable numbers) and its `x_segments` and `y_segments`, four finite float coordinates per segment, at most 10000 segments a curve); `autox` (`options`, the keys of the `autox` `set` command: each Numerics key, the special points, `plot`, `var`, `par1`, `par2`, `xmin`, `xmax`, `ymin`, `ymax` and the `marks` list; `views`, one group per view with its quoted `name`, `hidden` (whether `window.hide` hid it), the axes and the `zoom`; `active`, the active view's name); `windows`, every open plot slot as a group in order (its quoted `name`, its `curves` by variable name with color and style (`color`, `draw`, `dash`, `width`, `marker`, `marker_size`), the labels, the rotation, scales and box (`rm`, `xlo`, ...), the `zoom` and the earlier-runs toggle `previous_runs`), `active` (the active window's name), `data_hidden`, `autox_view` and `added_columns`; and `marks` (the `labels` list: window, x, y, size, font, style, color, text, each value checked, a text 1 to 1000 characters, at most 50; the `arrows_and_markers` list; `freeze_each_run`; the `frozen_curves` list of used slots in slot order: zero-based slot, boolean used, window, type, color, the style keys of a curve, the point count, key and name). Every key is there; the numerics and the values are checked as `set` `num` and the `@` lines check them |
| `model/<name>` | the model (W103): its `.odex` first (`model/` and `name`), then every other file its load read, each by the name the model gives it (a path as the model writes it, relative to its folder or whole): the files it includes, its file tables, its animation; byte for byte |
| `autox/diagram.csv`, `autox/solutions.s` | full-precision diagram and restart orbits when a diagram exists (xpp_session_autox.h); each diagram point's `jacobian` column is 0 (difference) or 1 (exact), the option of the run that computed it, required: a `diagram.csv` without it is refused with its file and line (W278) |
| `frozen.npz` | the frozen curves' points, one (points, 3) array `curve<slot>` each, when there are some |
| `data.npz` | the data table as Save data's NPZ writes it (`T.npy`, `V.npy`, ..., `seed.npy`), unless left out |

W376 (#438): saves omit closed windows and unused frozen slots. The saved
numbers preserve gaps and recording IDs; they must increase, with window
zero first and open. Before allocation, parsed entries, runtime slots
(including gaps), curves and frozen points share a 512 MiB estimated
expansion budget, the archive's byte limit, rather than a fixed count.
An excess fails at its member's line with `too many ... for the session
memory limit`. Active windows and mark references must name open windows.
A frozen curve's `points` must match its actual NPZ arrays exactly. The
options tokenizer and archive/NPZ readers retain their file-size and
recursion protections. Every member is validated before applying any of
it; this is also the snapshot pipeline for recordings. Layouts missing
`open` or `used` are refused.

The generator line has one portable layout (W169, #221): 312 decimal
unsigned 64-bit MT19937-64 state words in array order, the next-word index
(0 through 312), the spare-normal flag (0 or 1), and its finite binary64
value written with 17 significant decimal digits in the classic locale.
The recurrence and initialization are MT19937-64's standard parameters.
Already saved libstdc++ states have this layout; a different library's
layout is rejected at the `generator` value's line, without conversion or fallback.
Recording scratch roots and their parent folders are compared by real
path, allowing linked temp-folder ancestors such as macOS's `/var`;
links inside scratch and writes through subfolders remain refused.

Opening one (`session.open_model`, `session.open`, the command line) loads the model
saved in it, from those saved files alone: an edit to the `.ode` since,
or its absence, makes no difference, and a file the model reads that is
not saved in it is a file that is not there. Then it restores the
state: `session.state`, `plot.shown`, `plot.marks` (but Sing pts' equilibrium symbols),
`autox.view` and the diagram in each of its views are as they were at the
save, the diagram exactly (every digit). The earlier runs a window keeps until Erase are
not saved. A file without its model (`model/<name>` missing, as in every
session file saved before W103), or without its state file `session.odex`, is refused (a
`session.message` `error` says what is missing) and nothing changes. So is one
whose session statement has a key it does not write, or a key twice (`s1.snapx/session.odex:5:3:
`later` is not an option of the session`), and a session of an
older layout (W322: the state in several members, one for each part): the ordinary error, with no logic to explain
it; and (W116) one with a part it always
writes missing (a `par` or `init` line, a group of the `session` statement, the `generator`, which must also load as a generator state; `data.npz` when
`data` is true, and only then; autoX's two when one is there; the points of
every frozen curve `marks` lists) or one whose state does not read: a
key missing or a value that is not a number, a value out of range, a key it
does not know, a variable, a window or a slot it does not have, a value
of autoX's it does not take; and (W145) a numerical option its rule
refuses, as `set` `num` and an `@` line refuse it (0 `store_every`, 0 `DeltaT`),
more added columns than the model has room for or one whose formula does
not compile, an arrow's or marker's type out of range, a color that is none, a
manifest key given twice. The state is read whole and checked
against the model's load before it is kept, and only then applied (W125):
the session before stays exactly as it was, its model included; the
error's place is the line and column of the state file, named inside its archive
(`file` `s1.snapx/session.odex`, `line` 11, `col` 7, `source` the line as written):
`s1.snapx/session.odex:11:7: s1.snapx could not be loaded (the model has no
variable "nosuch"); lecar.odex is still loaded` (at the start, the
command line's file, the `error` event, then exit 1). A member missing
is named on the file itself (`s1.snapx: its session.odex is missing`). The command
line opens one too, `xppautX name.snapx` (every mode but `--silent`),
from its own folder.

A recording, `name.recx` (W59c), is registered with the OS beside them (the
same scripts in `tools/associate/`), and `xppautX name.recx` (every mode
but `--silent`) starts the recording's own model and opens the recording in
the player and starts playback automatically, as `recording.open` does, without the question
File/open Model asks (nothing is open to save).

### autoX diagram files

W339 ([#400](https://github.com/MuhammadMoustafa/xppautX/issues/400)) removes
the `autoxoptions.pars` field and `autox.configure_axes`'s `pars` (an unknown argument).
Use `state.pars` for all model parameter names and `axes.par1`/`par2` for
the continuation. `autox/diagram.csv` begins with contiguous
`branch,ID,VALUE...` records, with one value per model parameter in model
order. The point header follows: the previous metadata, then `branch`,
`continued` and `values` (semicolon-separated indices and full-precision
values), then the state and spectrum columns. Point indices name model
parameters directly; autoX's numerical indices are distinguished from them.
Only continued values and the period vary at each point. Grab and label
restart resolve them over the branch's immutable parameter record.
Old xppautX session layouts are rejected; XPPAUT `.auto` import remains.
XPPAUT omitted parameters cannot be recovered from a foreign file and use
the importing model's values.

Session ZIP input and total decompressed members are limited to 512 MiB,
with at most 4096 entries; duplicate file members are refused. Saved autoX
views are limited to 4096 and diagram points to 1,000,000, also capped by
the 512 MiB budget for their expanded vectors. Restart headers, complete
payloads and parameter indices use autoX's shared reader checks; restart
meshes are bounded by the same byte budget at autoX's largest dimension. Member text,
options, dimensions and parameter indices are checked before the new
model is kept. Members remain virtual files, with temporary model copies
named by their numeric index; archive paths are never extracted.

autoX's File > Save diagram (`s`) calls Save session (`.snapx`), with the
same data-table choice. Load diagram (`l`) opens a `.snapx` through Open
session: it asks whether to save first and replaces the whole session,
even when its saved model is already open. The diagram's full-precision
points, options, views and restart orbits are the session's `autox/`
members ("Session files"). Import diagram (`f`, wildcard `*.auto`)
imports a foreign XPPAUT diagram into the model open, after a reset asks
for confirmation; no `.auto` file is written.

### Display state

What the page displays is the core's (W65, docs/ui-v2.md): the earlier runs
of each plot window until Erase, its zoom, whether the earlier runs are
drawn, and autoX's hidden branches and zoom. They are members of the
session (`xpp::Session::plot_display`, `autox_view`, core/display_state.h),
set by `window.set_display` or by the runs themselves, and sent as data,
so a session file can save them. The page keeps a copy it changes at once
(a drag cannot wait for a round trip) and sends the change; the core's
events set it back, and it leaves a window's own alone while its change is
on its way.

**`plot.runs`** (with `plot.series`): a window's earlier runs. A full series with
other curves (Xi vs t, Viewaxes, ...) forgets them; a full series of other
data (its `version`) keeps the current run as an earlier one, unless the
current one grew by appends in this command (the `end` closes that run)
or was erased; an append that starts again before the rows the client holds
(a new run under way, the next run of a range) keeps the current run first.
A run kept so is the series the client holds already, so the event says
`keep` instead of sending its data again. Erase forgets them and hides the
current run (`erased` 1) until its next run or Redraw. At most 50 earlier
runs per window are kept, and 16 million values (rows times columns) in
the earlier runs of all windows together: a window keeping a run drops its
own oldest ones first, never its newest.

```
{"ev":"plot.runs","win":"main","erased":0,"clear":0,"drop":0,"keep":0,"enc":"f32","add":[
 {"rows":601,"three":0,"curves":[...],"shift":[0,0,0],
  "columns":[{"col":0,"name":"T","data":[...]},{"col":2,"name":"W","data":[...]}]}]}
```

| field | meaning |
|---|---|
| `win` | the plot window |
| `erased` | 1: Erase blanked the window, the current series is not drawn |
| `clear` | 1: forget every earlier run held first |
| `drop` | forget this many of the oldest ones first |
| `keep` | 1: then the window's series, as the client holds it, becomes the newest earlier run (a new run replaces it) |
| `add` | runs to append after that, newest last: `rows`, `three`, `curves`, `shift` and `columns` (`col`, `name`, `data`) as in `plot.series`, of the columns the run's curves use |

Sent when it changes (not at all for a window with none), and whole (`clear`
1 with all the runs) after `events.subscribe` asks for `plot.series` again.

**`plot.shown`** carries each window's `zoom` (`{"x":[low,high]|null,"y":...}`,
the part of its axes shown; `null` the window's own) and `runs` (1: the
earlier runs are drawn) and `freeze` (1, the default: a trajectory a new run
replaces is kept as an earlier run until Erase; 0: it is dropped, and only the
current run is drawn). Other axes or curves of the window (Viewaxes,
Window/Zoom, Fit, Xi vs t) drop the zoom. `window.set_display` sets them:
`{"cmd":"display","window":"main","x":[0,10],"y":null,"runs":false,"freeze":true}` (a missing key
is left as it is).

**`autox.view`** (with `autox.info`): `{"ev":"autox.view","earlier":n,"show":0,
"active":"diagram_1","views":[{"name":"diagram_1","zoom":{"x":null,"y":null}},...]}`, sent at the end of
a command when it changed, and at once after `events.subscribe`. `earlier`: the
diagram's points before this index are the branches computed before Clear
(the autoX window's key `c` sets it to the points so far, in every view; a
diagram of fewer points, File/Reset diagram, lowers it, closing autoX clears
it); `show` 1: they are drawn; `active` the active view; `views` one entry
per view of the diagram (W50), its `zoom` as above, dropped by other axes
of that view (closing autoX drops every view's zoom; the views stay).
`{"cmd":"autox.set_display","view":"diagram_2","show_earlier":true,"x_range":[...],"y_range":[]}`
sets `show` and `"diagram_2"`'s zoom (the active view's without `view`; `[]` is the whole range of an axis).

## Question answering

Every core question goes through `xpp_ui`; the active front end's table
supplies the context and this owner decides who answers (W304,
[#363](https://github.com/MuhammadMoustafa/xppautX/issues/363)). The window
and `--server` ask the user. `--silent` and `--convert` ask the terminal,
reading a console or pipe line with a `TERMINAL_QUESTION_SECONDS` wait
(60 seconds); EOF or that deadline means no answer. `-y` / `--yes` takes
the suggested answer and prints `QUESTION -> ANSWER (answered automatically)`
on stderr. `--check` takes no answer, even with `--yes`, and writes no
conversion or playback output. A question declined there is a diagnostic.
A string's empty terminal answer accepts its suggestion; a choice accepts
its key or its label; confirmation accepts `y` or `yes`. No answer cancels
an entry or declines confirmation. An outside-path question's suggested
answer allows once; no answer refuses permission.

A recording or built-in command script supplies the answers held in that
command, independently of these user questions; recorded answers in
`--silent` are printed in the same format. A recording's launch-folder
output replacement is an independent question and uses the answering
policy above, never a recorded save decision.

### Asks

| kind | fields | answer fields |
|---|---|---|
| `choice` | `name`, `title`, `choices`, `keys`, `hints`, `def` | `key` (empty or `ok:0` cancels); for an item past the end of `keys` (a menu with more items than keys: the named sets past the 26th, W229), `index`, the item's place in `choices` |
| `choice` | `title`, `question`, `choices`, `keys` | `key` |
| `string` | `title`, `name`, `value`, `ok`, `cancel`, `kinds` | `value` (any length: no dialog cuts what is typed, W76) |
| `form` | `title`, `names`, `values`, `kinds` | `values` (same length, each of any length: W76 dropped `max`). A name starting with `*n` means the field picks from `hello.lists[n]`: a variable (`*0`), a parameter (`*2`), a marker (`*4`), ...; for a list whose items start with a number (`2 Box`) the value is that number. A form may also carry `columns` and `rows` (arrays of text), asking for a grid: its first `columns.length * rows.length` fields are the cells, row by row (field `r * columns.length + c` is column `c`, row `r`), and the others follow as plain fields. Viewaxes' 2D View (`X`, `Y`; `Variable`, `Min`, `Max`, `Label`) and 3D View (`X`, `Y`, `Z`, then `XLo`, `XHi`, `YLo`, `YHi` and the 3D params' ten fields) are the only grids (W225): the core reads every field whole before it sets any, and a variable that is not one, a number that is not one, a Min not below its Max (or XLo/YLo not below XHi/YHi) is a `message` error naming the field, with nothing applied. |
| `checklist` | `title`, `names`, `flags` | `flags` |
| `file` | `title`, `mode` (`read` or `write`), `file`, `wild`, `dir`, `save_dir`, `dirs`, `files` | `file` (a name in `dir`, or a full path anywhere, whole: the desktop window's own dialog answers with one, W88); a native save dialog also supplies `replace:1` and passes the ask `id` as `ask` to `__xppFileDialog`; the binding grants that exact path once for that prompt, so `replace:1` alone never authorizes an external write (W177, #229), while a browser save supplies no decision for the core's model-folder copy (W129); or `cd` (a folder name or `..`, in `dir`: only the folder listed changes, not the process's) or `wild` (a new pattern) to be asked again with that listing; `save_dir` is the writable model folder offered for a native save retry after permission denial; `dir` starts as the folder of the file of that `wild` last chosen (unless that is a scratch folder), else the model's own folder: during Play the recorded model's folder when the recording keeps an absolute path to it and it exists, else the folder of the model open before Play; never the recording's folder, autoX's or a replay's scratch folder (W151, W786). A write answered by a name is a path in `dir` (the command answers with its full path), except a replayed step's own name, which goes to the replay's scratch folder as recorded |
| `text` | `title`, `value` (the text), `size`, `style`, `color` | `value`, `size` (a whole number in the range of `hello.text`), `style` (one of `hello.text_styles`), `color` (a color); a value outside them is a `message` `error` and the text is not added. Text,etc/Text asks a `mouse` first (where the text goes), then this; a cancel adds nothing. |
| `mouse` | `win` | `x`, `y`; or `xd`, `yd` (data coordinates, below) |
| `rubber` | `win`, `flag` (0 box, 1 line) | `x`, `y`, `x2`, `y2`; or `xd`, `yd`, `xd2`, `yd2` |
| `grab` | `win` | `key`; or `x`, `y` (or `xd`, `yd`) for a click on the diagram; or `point`, a point of the `diagram` data by its index (with `key`, that key after it) |
| `drag` | `win` | `what` (`down`, `move`, `up`), `x`, `y` (or `xd`, `yd`) for each pointer event; cancel or a key ends. Window/Scroll and autoX Axes/Scroll ask it again after every event. |
| `pixels` | `win`, or `kinescope.film` (a kinescope frame index) | `w`, `h`, `rgb` (base64 of w*h*3 bytes). Frame, GIF and kinescope writers use it: only the client has the picture, which web2 renders from the data it holds (the window's chart, or a kinescope frame's snapshot). |

Range Integrate, Double Range Integrate and Range Equilibria are typed forms
(W487, [#551](https://github.com/MuhammadMoustafa/xppautX/issues/551)): their
yes/no fields (`Reset storage`, `Use old ic's`, `Cycle color`, `Movie`,
`Shoot`, `Monte Carlo` and `Write each run to its own file`, W349,
[#410](https://github.com/MuhammadMoustafa/xppautX/issues/410)) are
`boolean` fields answered `true` or `false`, the steps are `integer`
fields of at least 1, Start and End are `real`, and the double range's
`Vary both` is a `choice` of `together` or `independently`. Every answer is
read by its kind before any is used, a bad one is an error naming its field.
`Write each run to its own file` controls `sweep.write_files` and matters only
with Reset storage on. The existing `form` ask and `values` answer carry them.

A range run that fails (a solver's error) ends the sweep with that error,
prefixed `Range stopped at <parameter> = <value> (run n of N): `. A run that
ends early without failing (a state at `state_limit`, an event's `arret`, a
section that stops the run) is reported once at the end as a `session.message` with a
`bottom` line, `n of N runs ended early; the first at <parameter> = <value>: <why>`,
and one WARN log line per such run.

**Field kinds.** A `string` or `form` ask says what each of its fields
takes, in `kinds`: one entry per field (a `string` ask has one), from the
call site that knows it (core/xpp_ui.h `XPP_FIELD_*`).
`integer`: a whole number, digits with a sign (the core reads it with
`atoi`). `number`: a decimal number (`atof`). `file`: a file's base name. `name:N`: a name
from `hello.lists[N]` (`name:0` T or a variable). `text`: anything. Every
field of a prompt whose call site says nothing is `text`, and a client
reading an ask without `kinds` (an older core) treats every field as
text. For the kinds above the kinds are a client's guide, not a check: the
core reads what it is answered as it always did. A typed form (W485, #549;
core `ask_form`) is different: every field is checked by its kind, all of
them, before any is used, and a bad value is a `session.message` `error` naming the
field (`Poincare map: Direction: "up" is not one of negative, both,
positive`), nothing applied. Its extra kinds: `boolean` (the answer is the
text `true` or `false`; a checkbox), `choice` (one of the names in the
form's `options` entry for the field, exactly; a select whose labels are the
names with underscores as spaces and a capital first letter, derived, never
written apart) `real` (a plain number, no `%formula`; `integer` takes
the same) and `color` (`foreground`, `#rrggbb`, `#rrggbbaa` or a CSS color name; the page's picker gives the first three: a color and its alpha). The form ask carries `options` (per field the names of a `choice`,
`null` for another kind) and `ranges` (per field `{min, max}` of an `integer`
or `real`, either key only when given, `null` when it has none) beside
`kinds`; the answer stays `values`, one text per field. Poincare map's form
(Numerics, Poincare map) is the first: Section `real`, Direction `choice`
(`negative`, `both`, `positive`), Stop on section `boolean`. A `*n` field (above) picks from its list
whatever its kind. web2 marks a field whose text its kind does not take
and does not answer until it is corrected (web2/src/store/fieldKinds.ts);
`tools/servercheck.py` checks the kinds of a `formula`, a form of
numbers, an `integer` and a `name:0` ask.

**Data coordinates.** A point of a `mouse`, `rubber`, `drag` or `grab`
answer can be given in the plot's own quantities instead of pixels: `xd`,
`yd` for the point (`xd2`, `yd2` for a rubber band's second corner), in the
coordinates `state.view` maps to (the active window's `xlo`..`xhi`,
`ylo`..`yhi`; for the autoX diagram, the selected autoX view, those of `state.autox` or
the `diagram` `axes`). The server turns them into the nearest pixel of its
window at the axes it has when the answer comes (the inverse of the
mapping `state.view` describes), and the command goes on exactly as for a
click at that pixel: Window/Zoom by `xd`..`xd2`, `yd`..`yd2` gives that
box within a pixel, and Initialconds/Mouse at `xd`, `yd` starts from that
point within a pixel. A point outside the window is fine (its pixel lies
outside too). When both are there, `xd`/`yd` win over `x`/`y`. A client
that draws the plot itself (web2) answers in data coordinates and needs
no pixel geometry. `tools/servercheck.py` checks that a box in data
coordinates zooms exactly as the same box in pixels.

**Grab by point.** A grab is a cursor on the diagram's points that the
client moves until a key takes the point (`Return`) or cancels (`Escape`,
or `ok` 0): arrow keys, `Tab` (the next labelled point), `Home`, `End`,
`PageUp` and `PageDown` as in the X11 program, a click (the nearest
point), or `{"point":i}`, point `i` of the `diagram` data as the client
holds it (the order of `add`), which moves the cursor to exactly that point.
Each answer that moves it brings the new point's `autox.info` (to a client
that asked for it) and asks again. `{"point":i,"key":"Return"}` moves and
takes in one answer. An index the data do not have (out of range) is
ignored, and so is the key that came with it: the grab asks again. So is a
point autoX no longer has: after Reset diagram or a load the data are the
old diagram until reDraw.

**Grab by label.** `{"cmd":"autox.grab","label":N}` grabs the
stored point labelled `N` directly, with no ask: the same outcome as the
interactive grab above ending with `Return` on that point (`grabpt`, the
parameters, the info strip, the stability circle, and what a following
`autox.run` with a `label` starts from). `{"cmd":"autox.grab","type":"hopf","index":k}`
grabs the `k`-th (1-based, in stored order) labelled point of that autoX
type instead (a point type's name, the same names as hello's `point_types`: `branch_point`, `end`, `hopf`, `fold`, `no_convergence`, `period_doubling`, `neimark_sacker`, `user_point`, and the others: "the 2nd hopf"). A label no stored point has, or a `type`/`index` with
no such point, is an error in the `done` and nothing changes -- the diagram,
`grabpt` and the info strip stay as they were. The interactive grab is
the autoX window's key `g`, `{"cmd":"key","win":"autox","key":"g"}`,
which asks (`grab`, above). A script that recorded an interactive grab (W59) replays it as the
keys it was answered with, exactly as it was driven; `autox.grab` is for
a script that names the point instead (W56's --silent commands).

**Running autoX: `autox.run`** (W516, W306). `{"cmd":"autox.run","kind":K,...}` runs autoX and ends with its `done`
(`points_computed`, `branches_tracked`); an error of the run (`autoX stopped: ...`) is the `done`'s error, shown
once. `kind` is what is computed: `equilibrium`, `periodic`, `two_parameter` (the curve of the start point's type),
`fixed_period`, `bvp`, `homoclinic`, `heteroclinic`; `switch: true` is a branch switch (at a branch point, or the
period doubling at a period doubling). The start is one of `label` (a stored point), `type` with `index` (the
`k`-th point of that type, as `autox.grab`), or neither: the current state (the initial conditions and the last
integration, for `periodic`, `bvp` and the connections), settled first by the `steady` command's rule when
`decimals`, `hold` and `maximum` are given. The start point's type is never an argument: it comes from the point,
through one table, hello's `autox_run` (`kinds`, the `current` kinds, and `rows` of `point`, `family` and the `kinds`
and `switch` kinds they allow; the first row of the point's effective type and family, `other` for any other type,
the `neutral_saddle` curve's own), and `autox.info`'s `start` is the grabbed point's row (`label`, `type`, `family`,
`kinds`, `switch`; `null` when none is grabbed), so a page offers only the kinds that fit. A kind that does not fit is
an error naming both (`two_parameter needs a point of type hopf, ...; label 12 is a regular point of a steady
branch`). A new start from the current state with an `equilibrium` run needs `replace_diagram` when the diagram has
points: `true` begins it again, `false` adds the branch. The Numerics' names (`step.initial`, whose sign is the direction,
`limits.steps`, ...) given to `autox.run` hold for that run only; an omitted one is the session's. A homoclinic or
heteroclinic start takes `unstable_dimension`, `stable_dimension` and `left_equilibrium` (and `right_equilibrium`), the
session's own when omitted. Before a run, a model whose autoX equations use `t` (directly or through a function or a
fixed variable; auxiliary quantities do not count) is refused, with each such equation's file and line, and the
start of a steady-state run whose residual is above `newton.state_tolerance` is refined by Newton's method (a WARN naming
the equation with the largest residual) or refused as not a steady state. The autoX window's Run key asks XPPAUT's
menus and ends in the same function. It is the command the error of an exact Jacobian's failure offers to repeat
(`error`'s `action`, above), from the end point's label.

**autoX scripts: `autox.run_script`, `autox.script`** (W306). A model file named `name.autox` opens with the model it names
(`xppautX name.autox`, File > Open model, `--server name.autox`, `session.open_model`) and the autoX window opens with it at the load: the load's `session.state` carries `autox` (the window's axes, as for any open autoX window) and the page makes its tab active with the Script panel, so no command is sent for it (W854 Opening a .autox opens the autoX window with its script, #935); a `.ode` or `.odex` load never opens it. A script of named runs in the
model's own syntax (`version: 4`, `model: "x.odex"`, an optional `diagram: "x.csv"`, and `runs: [ {...}, ... ]`, each run
a `name`, a `kind`, `switch`, `replace_diagram`, `parameters` (one or two model parameters), `start`
(`{ run, type, index }`: the `index`-th point of `type` among the points the named earlier run stored, since a label is
assigned while a run goes), `settle` (`decimals`, `hold`, `maximum`), `homoclinic` (the homoclinic arguments of `autox.run`) and `options`
(the Numerics by their names, for that run only)). It is read whole before anything loads: every run is checked by `autox.run`'s
own validator and against the model's parameters, and a fault is an error at the file, line and value with nothing loaded
(`session.error` for a launch, the `done`'s error for an open). Nothing computes on open. `{"cmd":"autox.script"}` answers
`file`, `model`, `runs` (the names in order) and `completed` (the names that have run, those whose points the diagram still
holds). `{"cmd":"autox.run_script"}` runs every run in order, or `{"cmd":"autox.run_script","run":"name"}` one; each is
`autox.configure_axes` for its `parameters` then the `autox.run` its entry says, so the events are `autox.run`'s, and an error is the
run's own, named by the run and the script (`run "cycles" of x.autox: ...`); a run that starts from a run not done is refused
naming both. The result is `runs_completed` and `points_computed`; the diagram is read as for any run (`autox.diagram`,
`autox.export_data` with `target` `diagram`). A new diagram (a run with `replace_diagram`, Reset diagram, a loaded one) leaves no earlier run done.
`--silent` on a script runs every run, then writes the diagram (`autox.export_data` with `target` `diagram`, to the script's `diagram` file).
python/xppautx/arrays.py is the Python library over this protocol (docs/manual/09-autox.md "Scripts").

**The file ask's mode.** `mode` says whether the command opens the file
(`read`: Import XPPAUT session state, Load diagram, the browser's Load, Import, ...) or saves
one (`write`: Save session, Save diagram, PDF, SVG, ...), so a client
can show an open or a save dialog. The core decides by the selector's title
(`xpp_files_ask_mode` in core/xpp_files.cpp: a title starting with Load,
Read, Import, Open, Select or Library reads, anything else writes;
tests/test_files.cpp lists every title).

## Files

XPP reads and writes in its working directory, the model's folder, and its
files refer to each other by relative name. A client that shows the
browser's own file dialogs (web2, docs/ui-v2.md section 4) copies what the
user picks into that folder and answers the `file` ask with the base name;
for a save it answers with a name, lets the core write, then fetches the
file. core/xpp_files.cpp does the work for both ways in:

- **Browser mode (HTTP, core/xpp_http.cpp)**, token-protected like `/cmd`
  (`?t=TOKEN`, else 403):
  - At most 256 connections at once (each answered on a thread of its
    own; a slow or silent one counts until its thread ends) and 32
    uploads at once (W161, #213): room for 32 tabs' parallel requests,
    and the page uploads its files one at a time. One over either limit
    gets `503 Service Unavailable` (`connection limit reached` or
    `upload limit reached`) and is closed with its body never read; a
    connection over the limit is read for its head alone, on the accept
    thread, for at most a second. The token is checked first, before
    either limit. An upload's body streams on its own; taking a name and
    committing the file are one at a time. `Expect: 100-continue` is
    answered once an upload or command is admitted.
    The whole request head has five seconds from accept, including silent
    preconnects; each receive uses only the time left, so trickling bytes
    cannot renew it (W164, #216). Five seconds gives a loopback browser
    ample scheduling slack. Bodies retain a 30-second timeout per receive
    to allow large uploads and slow disk writes; no minimum rate is imposed.
    Every send has a ten-second timeout. Event streams have no lifetime
    limit, but a blocked write that times out drops the stream, including
    replay, core events and watchdog heartbeats. Event writes hold the
    server lock, so an unresponsive stream can delay the core until that
    send times out, rather than indefinitely.
  - `GET /files` lists the folder: `{"files":[{"name","size","mtime","sha256"}...]}`,
    plain files only (no folders, links or hidden files), sorted by name,
    `mtime` in seconds since 1970, `sha256` in hex.
  - `GET /files/NAME` sends the file (`application/octet-stream`).
  - `PUT /files/NAME` stores the request body as NAME and answers
    `{"name","size","sha256"}`. It needs a `Content-Length` (411 without
    one, chunked bodies included); over 64 MB is refused (413) before a
    byte of the body is read. The body streams into a hidden temporary file
    in the folder, renamed to NAME only once complete: an upload that is
    cut short (400), over the cap or refused leaves nothing, and a file it
    replaces stays as it was until then.
- **`--server`**: the `file` command above, with the same rules.

Nothing lands in the folder while a computation runs (W134): a file a run
reads (a table, a `.par` it loads next) is never replaced under it,
whichever way the copy came. The `file` command's `put` is a data command,
refused during a computation like any other ("Commands during a
command": `session.message` `error` "Not while a computation runs: file was
refused" after it, then `session.state` and `done`, and nothing written). `PUT
/files/NAME` cannot wait in the queue as a line does, so during a
computation (a stopping one too) it is refused with 409 and the same
words, before a byte of its body is read; the core logs the refusal as a
WARN. Both go through core/xpp_files.cpp's one decision, made again
atomically with the rename (`xpp::job::OutsideComputation`): an upload
whose body was still arriving when a computation began is refused at the
end too, and a computation that begins while an upload is being renamed
into place waits for it. Outside a computation an upload goes through at
once, even while a command waits in a prompt (a `file` ask is answered
with the name a client has just uploaded).

A NAME is percent-decoded, then must be a base name: no `/` or `\`, no
`..`, no leading dot (hidden files, `.` and `..`), no leading space and no
trailing dot or space, no control characters, none of `: * ? " < > |`
(which also refuses drive letters), not a Windows device name (`CON`,
`NUL`, `COM1`, ...), at most 255 bytes. Anything else is refused (400, or
`ok` 0). A name that is a symbolic link, a folder or anything but a plain
file is refused too (403). On Windows the open does not follow the final
component: its own handle is checked for reparse points (including
junctions), directories and non-disk files before it is read; exclusive
temporary-file creation uses the same check (W174,
[#226](https://github.com/MuhammadMoustafa/xppautX/issues/226)). Replacing
the name after that open cannot redirect the handle. This does not protect
against hard links, changes to a regular file's contents, or replacement
of an ancestor folder by someone with filesystem write access. The server
listens on 127.0.0.1 only.

Opening or inspecting a model also confines the files it names (includes,
imports, file tables, the animation file, `output` and `logfile`) to the
main model's folder. Relative plain subfolders are allowed; links,
junctions and non-regular files are refused. Path components use the same
name validation, with hidden files permitted.

A path that leaves the folder (`..`, or absolute) is the user's question
(W286, [#346](https://github.com/MuhammadMoustafa/xppautX/issues/346)),
asked while the model loads, before anything is applied: an `ask` of kind
`choice` with `title` "Path outside the model's folder", a `question` that
names the model file, the model's line (and the line as written) and the
path with the text it resolves to, `choices` `["Allow always","Allow once","Refuse"]`
and `keys` `aor`. `a` keeps the pair of the model file's absolute path and the
resolved path in the state (`outside_paths` of `state.json`, at
most 24, newest first, the oldest dropped), so that model and that exact
path are not asked again; a changed path or another model asks again. `o`
allows it for this load, including the conversion and native load of a `.ode`.
Approvals for a `.ode` are kept under its generated `.odex` path, so **Allow
always** also applies when that native file is opened directly (W297,
[#355](https://github.com/MuhammadMoustafa/xppautX/issues/355)). `r`, a cancel, an unknown key or no answer refuses:
the load fails with the model's file and line and nothing is applied.
The suggested answer is **Allow once**; the answering policy is in
[Question answering](#question-answering). A link on the way below the folder's common
ancestor with the path, or a name that is not a plain one, is refused with no
question. The path asked about is the normalised one (`.` and `..` resolved in
the text, never through a link), and that same text is what is opened,
without following a link at its end. Log streams also check the opened
file before truncating it: a final-name link swapped in after approval
fails with the log option's file and source line, leaving the target untouched.
Model files share the archive limits (512 MiB, 4096 files), and file and
formula tables share a 1,000,000-point session budget before allocation or
evaluation. The ancestor-mutation and hard-link limitations above also
apply here (W175, [#227](https://github.com/MuhammadMoustafa/xppautX/issues/227)).

### The animation as data

A client that asked with `{"cmd":"events.subscribe","events":["ani"]}` gets each frame
of the animation (the animation surface) as data, in the animation's own coordinates,
and draws it at any size itself (web2, docs/ui-v2.md T13).
core/aniparse.cpp evaluates a frame in the `.anix` file's coordinates (its
`bounds` box, [0,1] x [0,1] unless the file says otherwise, y up) and
hands each primitive to core/ani_data.cpp, which sends it in unit
coordinates:

    u = (x - xlo) / (xhi - xlo)      v = (y - ylo) / (yhi - ylo)

so (0,0) is the box's bottom left and (1,1) its top right. They are not
clamped: where the `.anix` puts something outside its box the value lies
outside [0,1]. XPP's own window put a primitive at `u*w`, `h - v*h`.

```
{"ev":"animation.frame","pos":0,"rows":601,"t":0,"speed":5,"skip":1,
 "dim":[-0.6,-0.1,0.4,0.6],"w":280,"h":350,
 "prims":[["text",0.05,0.928571,"lecar  ","blue",3,0],["line",0,0.142857,1,0.142857,"foreground",1,"solid"],
          ["circle",0.456,0.185714,0.03,0.0428571,"purple",0,0,"solid"],["dot",0.456,0.185714,2,"red"],...]}
```

| field | meaning |
|---|---|
| `pos`, `rows` | the stored row the frame shows (0-based), of how many |
| `t` | the frame's time (9 digits; `null` when not finite) |
| `speed`, `skip` | ms between two frames of Go, rows per step |
| `dim` | the `bounds` box: `xlo`, `ylo`, `xhi`, `yhi`. A client that keeps its aspect `(xhi-xlo)/(yhi-ylo)` has equal units along x and y |
| `w`, `h` | the core's pixel size of the animation window: what line widths, dots and text sizes are relative to |
| `prims` | the primitives in drawing order, each an array (below); unit coordinates have 6 significant digits, `null` where the `.anix` evaluated to NaN |

| primitive | arguments |
|---|---|
| `line` | `u1`, `v1`, `u2`, `v2`, color, width, dash |
| `rect` | `u1`, `v1`, `u2`, `v2` (two opposite corners, either order), color, width, fill (0/1), dash |
| `circle` | `u`, `v`, `ru`, `rv`, color, width, fill, dash: the centre, and the radius over the box's width (`ru`) and over its height (`rv`); XPP draws it with the mean of the two in pixels, `(ru*w + rv*h)/2` |
| `ellipse` | `u`, `v`, `ru`, `rv`, color, width, fill, dash: the centre and the two radii, as `circle`'s |
| `dot` | `u`, `v`, `r`, color: a filled circle of `r` pixels (a comet's, with a negative thickness) |
| `text` | `u`, `v`, string, color, size (0..4), font (0 roman, 1 symbol: Greek letters): from the baseline's left end |

Colors are the values described under "Colors", or a value on the session's
color scale computed by a formula. Widths are in pixels (0 is a thin line
of one pixel). Dash is `solid`, `dashed`, `dotted` or `dash_dot`, with the
geometry sent in `hello.line_styles`. Each native text carries its own
color, size and font. The `.ani` importer writes the text style that
XPPAUT's preceding commands would have supplied.

A frame goes out when the core draws it: after `step`, `seek`, `reset`, a
`file` that shows the first frame, `grab` and its `mouse`, Fly's frames
during an integration, and Go's. Frames that come faster than 25 a second
(Go, Fly) are thinned: the latest one goes when 40 ms have passed since the
last one sent, and the last frame drawn always goes, at the latest at the
end of the command, before its `session.state` and `done`. After `events.subscribe` with `animation.frame`
the last frame drawn (if any) goes at the end of that command. The comets'
trails are the core's, so a thinned frame loses nothing. A new `.anix` file
forgets the frame of the old one.

### Opening foreign models (W154, #206)

Every open of `.ode`, including startup in all modes, saves and opens
its `.odex`. Names the converter must change use the existing `string`
ask: `value` is the suggestion, Cancel ends the open without writing and
keeps the previous model. If the `.odex` already has different text, the
existing `choice` question **File Exists! Overwrite?** has `keys` `yn`
and choices **Replace** (`y`) and **Open existing .odex** (`n`); Cancel
(`ok:false`) ends the open. Equal text opens unchanged. An unwritable
folder fails at the `.odex` path. No new ask kind is introduced.

The conversion confirmation uses `message.bottom`, as an imported `.set`
does. A bottom message can also carry `help:{chapter,anchor}`; the page
shows its manual link. Conversion supplies `02-ode-files`, `odex`.
Sessions and recordings carrying a `.ode` model fail with a shown error.

### On-demand update check (W13c, #126)

No protocol event or command changes: the page reads the program version
from the first line of hello.about (the text of its first line, `xppautX <version>`). A git-describe suffix
compares its base release tag. Only the page requests GitHub's latest-release
API. The window binds __xppOpenRelease(url); the core bounds and validates
the fixed https://github.com/MuhammadMoustafa/xppautX/releases/tag/ prefix and
a single nonempty tag with a safe alphabet (no further slash) before using the existing system browser opener.
It rejects invalid URLs or an opener failure. No asset is downloaded.
The page reads only tag_name and html_url: the answer is capped at 1 MiB,
the tag at 64 characters, and the URL at 256. Tags must be vX.Y.Z with
safe integer components; the URL must be this repository's tag page for
that tag. API text is rendered as text, never HTML. The native binding also
caps its JSON request and rejects traversal, quoting, escapes, query strings
and fragments before launching the existing browser opener. Its rejection
is an xpp::Error placed at Check for updates:1 and shown by the dialog.

W176 ([#228](https://github.com/MuhammadMoustafa/xppautX/issues/228)):
the native binding rejects download paths and nested tag paths. Unix opener
completion is checked synchronously, including a missing or failing opener.
Closing a pending check aborts its fetch, invalidates its result and permits a fresh check;
an old request cannot clear the new request's pending state. Page errors use
the existing error place/source representation: local version errors name
hello.about line 1; API syntax/field errors retain their actual line and source
when known; transport failures name the API without inventing a line.

### The check at opening and the download (W622, [#693](https://github.com/MuhammadMoustafa/xppautX/issues/693))

The settings gain `check_for_updates` (a boolean, on by default; `settings.get` carries it) and
`last_update_check` (the time the last opening's check began, as `utc_now` writes it, kept by the core only). When the page opens
it sends `update.due` after `events.subscribe`: the core answers `{"due":true}` once a UTC day when the setting is on, and
records the check as begun in the same step (a failed check waits for tomorrow too), and `{"due":false}` otherwise, always in a
recording's replay. Only then does the page ask GitHub for the release list, as Check for updates does; a newer release is a quiet
status-bar notice, and a failure is sent as `update.report_failure` (`reason`), which the core logs at INFO and nothing shows.
`--silent` and `--server` have no page and never check.

`update.download` (`url`, `name`, `size`, `digest`: a file of the release list's `assets`, its `browser_download_url`, `name`,
`size` and `digest`; `version`: the release's tag without the `v`) downloads the file in the core (core/xpp_update.h,
core/xpp_https.h), prepares it as below and answers `{"downloaded":true,"bytes":N,"ready":"restart"|"install"}`. It is a computation: `job.progress` (`n` bytes of `of`) while it runs, and Stop ends
it (`job.stopped`, `downloaded` false, nothing kept). It is refused, before any connection, for a `url` that is not this
project's release download path on github.com (`https://github.com/MuhammadMoustafa/xppautX/releases/download/<tag>/<file>`, one
tag and one file in a plain alphabet), a `name` that is not a plain file name, a `size` of 0 or beyond 512 MiB, and a `digest` that
is not `sha256:` and 64 lowercase hex digits. github.com's answer must be a redirect; its body is never taken. Every redirect is
checked before it is asked for: https, port 443, no user name, and only GitHub's file hosts
(`release-assets.githubusercontent.com`, `objects.githubusercontent.com`), at most three hops. The body is taken from a file host
only, never past `size`, and a download that ends with another size or another sha256 is refused saying which, leaving nothing.
The system's own HTTPS does the work (WinHTTP; libcurl, `libcurl.so.4`, loaded at the first download on Linux, an error naming it
when it is missing; none on macOS yet): certificates are always verified, and a connection that gives no data for 30 seconds ends.
The download is in a folder the program makes for it and removes when the command ends.

How an update is installed follows how xppautX was installed, told from where it runs and its version
(core/xpp_install.h, `hello.update`: `install`, `asset_suffix`, `why`). `install` is one of `portable` (a Linux .tar.gz or
Windows .zip unpacked in a folder xppautX can write), `msi` (Windows, the program in `%ProgramFiles%\xppautX`), `deb` (Linux,
in `/usr/bin`) and `release_page` (a build from a source checkout, macOS, a folder xppautX cannot write: `why` says which; the
page's Update only opens the release page). `asset_suffix` is the end of the name of the release file that fits ("-linux-x64.tar.gz");
the page takes that one from the release list and `update.download` refuses any other. For `portable` the checked archive is
read whole by the core's tar or zip reader (plain relative names, no link, device or extended-header member, sizes bounded by the
archive's and the limits, no name twice), its digest is checked again, and only its one program, `<folder>/xppautX[.exe]`, is
written beside the running one and renamed into place (Windows renames the running program to `.old` first; the next start
removes it): `ready` is `restart`. For `msi` and `deb` the checked file moves to the folder `update` beside the settings with a
four-line record (version, name, size, sha256) and `ready` is `install`. `update.pending` answers `{"pending":true,"version":V}` when
such a file is kept and still is its record (size and sha256 checked again; one that is not is removed and logged), and
`update.discard` removes it (the page does when V is not newer than this program). `update.restart` and `update.install`
ask the leave question Quit asks when left out of `save` (idle), and do nothing if it is cancelled (`{"restarting":false}`). While a
computation runs the page asks that question itself and sends the command with `save` (W689, as `session.quit` does): true saves
the session (and a recording in progress) first, false leaves at once; the core stops the computation, then the command runs in its
turn. `update.restart` then starts the program again, with the session saved or the model open
as its one argument (and `--browser` in the browser), and quits; `update.install` hands the checked kept file to `msiexec /i`
(Windows) or `xdg-open` (Linux: the system's software installer asks for the password; xppautX never runs sudo) and quits. Both
are refused in a recording's replay and with no page (`--server`, `--silent`).

### About links (W224, #278)

hello.about's links open in the system browser. In the desktop window an
anchor would navigate the web view away, so the window binds
`__xppOpenAboutLink(url)` (the page calls it from the link's click and
cancels the navigation); in a browser the anchor opens a new tab and the
binding does not exist. The core opens a URL only when it equals, byte for
byte, the target of one of the About lines' links (xpp_about.h): any other
request, whether another scheme, a file path, a lookalike or an addition
to a listed address, is refused with an xpp::Error placed at About:1.
The native About box (Win32 task dialog, GTK dialog) hands its link clicks to the same check.

### Live integration state (W200)

`{"ev":"job.live_state","time":0.125,"now":[1.25,2.5],"rates":[1,2]}` reports solver doubles
for every ODE/Markov state in `state.ics` order, after an accepted output step
and before transient/Poincare storage filtering. It does not change initial
conditions or the resume state. The JSON front end paces updates at its existing
50 ms input interval; it reports the latest complete vector, never individual
plotted columns. This is display pacing, not a solver step or accuracy option.
`rates` is `state.rates` computed from the rows stored so far (next section), so it
can lag `now` by the rows the run has not stored yet (a transient is not stored).
The final `session.state` still supplies the exact end/stop values. No trajectory
subscription is needed. `XPP_NO_THROTTLE` exposes every accepted output step for
condition-based protocol checks. An output step follows configured `store_every`;
adaptive solver internal substeps are not display steps.

### Recording startup and all-state inspection (W201, W202)

`play open` starts a newly opened recording automatically. Set `autoplay:false`
to open it paused for inspection. `play from` with `step:0, play:false` remains
a paused restart. The `recording.player` feature in `hello.features`, requested by `events.subscribe`,
resends the current recording's complete step list; a page connecting after the
file opened receives its metadata along with the current `state.player`.

`state.rates` and `liveState.rates` contain a number or null for every state in
`state.ics` order. `hello.state_inspection.tail_intervals` gives the window size:
ten most recent stored intervals. Rates are max |Δstate/Δt| from the stored
samples (floats under `storage_precision` single); they are independent of plot columns and use stored times, including
backward time. `rates` is null for a state when fewer than two rows are stored (a model
not yet run: all null), a sample is not finite, two stored times are equal,
or the time direction changes inside the window (forward and backward runs
mixed in one trajectory). Rates can be zero because float32 samples do not
resolve small motion. The unchanged-digits stopping test still uses full solver
doubles; these sampled rates do not certify equilibrium or stability.

For desktop/browser startup, initial autoplay begins after the page subscribes
to the player metadata, so the initial run is visible. Server/silent playback
starts directly. Pause cancels a pending initial start.

Writes into a missing folder ask **Create the folder <folder>?**. A model path outside its folder first asks for outside-path approval, then asks separately to create the folder. No answer refuses; `--yes` accepts and prints the answer, and `--check` asks nothing and creates nothing. Existing folders are not asked again. Links on the way are refused and new folders are private (0700 on POSIX). Permission denied names the folder and the requesting source or command, says it needs administrator rights and to choose another place; the program never elevates itself. The desktop save dialog retries in the writable model folder, or Documents, after this error. (W303, [#361](https://github.com/MuhammadMoustafa/xppautX/issues/361)).

### Reduced ODE Hopf curves (W363, #425)

The `diagram` and `autox.info` curve field `f2` is 3 for an ODE Hopf curve
with nonnegative squared frequency and 13 for its neutral-saddle extension
with negative squared frequency. These points retain their Hopf start type
in `itp` for restarting the same formulation; this does not label the
negative-frequency segment as a Hopf bifurcation. The readout calls code 13
"neutral saddle curve". Run from a grabbed neutral-saddle label extends it.

An ODE Hopf restart solution in a `.snapx` holds `[u(n), v(n), kappa, p2]`
(`2n+2` states). The solution member rejects older `3n+2` Hopf layouts with
the member's file name, header line and source text, before applying the load.
For positive kappa, period is `2*pi/sqrt(kappa)`; at and beyond zero kappa,
`per` retains the last positive-kappa period, as in AUTO-07p, and is not a
period of the neutral saddle.

### autoX start validation (W495, #559)

All front ends use the same checks before continuation. A refused start emits
one placed error and adds no diagram point. An initial steady-state start
checks the largest absolute RHS residual against `newton.state_tolerance` at that equation's
model line; labelled restarts and orbit starts skip this test. The model
parameters must lie within `limits.parameter_min`/`limits.parameter_max` (both axes for a two-parameter run),
the primary parameter on a bound must have `step.initial` directed inward, and two axes
must differ. The start's solver norm must be within `limits.norm_min`/`limits.norm_max` (defaults
0 and 1e100). Incompatible restart kinds name the label and needed kinds.

### Stop diagnostics completed by W498 (#562)

A map with no crossing sends a bottom message naming `poincare_map`,
`poincare_variable`, `poincare_plane` and the actual time interval, with a
suggestion to change the section or integrate longer. A Monte Carlo search
sends one summary of attempted and converged guesses, distinct equilibria,
requested guesses and Newton options. Manifold failures are placed errors,
shown once by the command; an equilibrium already found remains available.
Periodic autoX's no-convergence text includes a tiny reduced-system pivot
and its threshold, as equilibrium autoX does. A short solution in a session
is refused before load, naming its label, file and line.


### Registry navigation (W517, #581)

The page's menu tree, Search commands, argument forms and shortcut labels read
`hello.commands` registry rows (`arguments` is present even when empty).
`label` is the command's name and `menu_path` the slash-separated groups above it in the page menu; `default_keys` is the
shortcut list (one key each). Keymap
binding and pin ids are registry command names such as `run.initial`, not the
old main-window table's ids. `keymap.get/set/reset` own the effective keys.
Each row's keys are its `default_keys` unless the user bound it; "Reset to
defaults" in the editor clears custom bindings and retains pins. Cmd on macOS is shown by the page as Ctrl in keymap files.

A choice argument a row marks `from_extension` (hello's argument member; `plot.export`, `autox.export` and `array_plot.export` `format`,
`animation.export` `output`, `value.import_file` `kind`) may be left out when the command has its file, given or asked for with
`file_picker`: it is then the choice the file's extension names, once the file is known (the choice's name after a dot: `.pdf` for `pdf`;
`.gif` and `.ppm` for the animation's `animated_gif` and `frames`; `.par` and `.ic` for the value file kinds). An extension that names no
choice or two is an error naming the file and listing every extension with its choice, and nothing is written; without a file the choice
is a missing argument as before, and a choice that is given is never replaced. Asked with `file_picker` and left out, the `file` ask
filters by every choice's extension (its `wild`) and offers the name with the first choice's (`lecar.pdf`), so an answer taken as offered
(a browser's download) names one. `recording.open`'s `play` is optional (left out: false).
The page sends no form before the picker for a command whose other arguments are all optional or `from_extension` (web2's `fileOnly`).

For a row with one `file` argument (or a required `path`), `file_picker: true`
explicitly requests the existing file dialog before execution. All other
arguments validate before the dialog; Cancel returns `{"cancelled":true}`.
`file_mode` and `file_wild` in the row describe that picker. A picked write path
still requires the native binding's single-use grant; an HTTP reply cannot
supply it. Direct file arguments retain their basename/path restrictions.

The core has no `menu` ask. Its questions with a keyed list use `choice`
and `choices`; navigation happens on the page. A command form submits one
registry command with typed arguments, omitting optional fields left unset.
File arguments remain base names in the model folder. A `path` is still refused
from HTTP and recordings; the core's file ask authorizes the native picker.

The page's Windows submenu sends `window.show/select/rename/hide/destroy` with
`window` as the exact name. Annotations retain their ids in `marks`; the list,
plot selection and dragging share `annotation.edit/delete/move`, with
`annotation_id` (not the request correlation `id`) and plot coordinates.
