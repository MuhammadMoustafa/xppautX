# Using the interface

xppautX is one responsive page, served by the program itself and shown in
its own window or in your browser. It is the same XPPAUT numerics underneath
([The main commands](05-commands.md), [Numerical parameters](06-numerical-parameters.md)),
with the commands in a menu bar grouped by task. This chapter covers the page: its layout,
panels, plots, dialogs and files. What differs from XPPAUT, area by area, is in
[xppautx-vs-xppaut.md](../xppautx-vs-xppaut.md).

## Starting xppautX

    xppautX examples/ode/lecar.ode      # the page in a window of its own
    xppautX --browser model.ode         # in your browser: prints http://127.0.0.1:8765/?t=... and opens it
    xppautX --port 9000 model.ode       # another port
    xppautX --browser --no-open model.ode  # print the address, open it yourself
    xppautX --verbose | --debug model.ode  # raise the log level (see "The log", below)
    xppautX --version                   # which release this is

Everything runs on your machine: the page is served on 127.0.0.1 only,
at an address with a one-time token. Closing the window quits xppautX,
after asking whether to save the session first (see [Starting it](01-introduction.md#starting-it) for its menu bar). In
browser mode, closing the tab ends xppautX a few seconds later (a reload
does not), and `File` `Quit` in the page ends it at once, with exit code 0;
`Ctrl+C` in the terminal also works. A model that stopped on an error keeps
its page open to show what it printed, and ends the same way once the page
is closed. The VS Code extension
(docs/vscode-extension.md) shows the same page in a panel and starts the
program for you.

xppautX also has two front-end-free modes, for scripting and automated
checks rather than interactive use:

- **`xppautX model.ode --silent`**: no interface at all; loads the model,
  does whatever the ODE file's `@` options or further
  command-line flags
  ([Quick reference](16-quick-reference.md#command-line-arguments)) tell
  it to (typically: integrate) and writes `output.dat`, then exits. It
  runs these as the commands the page sends (run.initial, Save data,
  ...), so a run from the shell and the same run in the page do the same
  thing. This is what to use from a shell script or a test.
- **`xppautX --server model.ode`**: the same JSON protocol web2 speaks
  over HTTP, instead over stdin/stdout, for a process that wants to drive
  xppautX directly (docs/protocol.md is the contract). `xppautX run.recx --silent`
  plays a recording without an interface, from its saved snapshot, and
  reproduces each recorded interruption at its exact row or autoX point
  (docs/protocol.md "Playing a recording without an interface").
  Plain-name output files remain in the launch folder. Existing files ask
  the terminal for confirmation within 60 seconds; EOF or timeout stops
  playback with exit 1. `--yes` replaces them without asking.

The window (browser mode, opening the page) is the default when none of
`--browser`, `--server` or `--silent` is given. `--no-open` is only a way
of `--browser`: alone, it is a usage error.

## The page layout

The page has a title bar (the model's name, the theme, Values, Data, Model and Help), the **menu bar** below it (File, Run, Analysis, Plot, Data,
autoX, Windows and Help; "Commands", in the next chapter), the plot, the **Values** panel beside it, and
a **status bar** along the bottom that shows "Working…" with a progress
bar and one **Stop** control whenever a command is running (in any view;
there is no per-view Abort button — see "Long-running commands" below).
A notice (a file saved or downloaded) appears in its own strip between the work area and that status bar, so it covers no control; on a phone with the Values sheet open it waits beneath the sheet until the sheet closes.
The bar keeps a fixed height and, at its right end, a fixed-width slot
for the progress bar and Stop/"Stopping…", reserved whether or not a run is going, so a
command starting or ending never resizes the bar or shifts the plot
above it.

One menu of the bar is open at a time. Opening another closes the first; while one is open, pointing at another title opens that one. Left and Right move between the titles (opening the next menu when one is open), Up and Down move through the open menu's entries, and Escape closes the menu and returns the focus to its title.

What XPP prints appears under **Messages**, a button in the status bar that opens the list above it
("The log", below); a problem it reports (an
illegal formula, a value out of bounds, a file it cannot read) shows as a
dialog with an OK button (Enter or Escape closes it; errors that arrive
together are lines of one dialog; each also stays in Messages), while a
warning only flashes the status bar. An error about a line of a file
(a parameter file, an XPPAUT set file, a model you open from the File menu)
names the file and the line under its text in the dialog, with the line
as you wrote it, and reads `file:line: what went wrong` in Messages and
in the terminal alike. One status message is shown at a
time; starting the next command clears it. If the model cannot be loaded
at all, the program keeps serving the page so you can read what it
printed, and the top of the page says where the problem is: the file
(the model's, or a file it includes), the line number with the line as
you wrote it (and, in an `.odex` model, a caret under the column), and
what is wrong, such as a formula that stops making sense and where.
Correct the line and start XPP again.

**Making room for the plot.** The plot comes first on every screen. Above it are the run controls (one or two
rows; the status bar says Ready, Running and has the one Stop) and, in the plot's own header, its legend, **Freeze**,
**Fit**, a **⋯** (Reset zoom, use this view, CSV and sets) and the window row: the graph's name, New window, Window
options and Capture. From 48 rem (768 px) the **dock** is a right column below the header, beside the tabs and the plot;
it can be hidden with its **×** or the title bar's button and resized at its edge, including with the keyboard, and its
size and visibility are remembered by this browser. Below 48 rem (a phone) the title bar is one row: the menu bar is a **drawer**
behind its **Menu** button (Escape, a click outside it, or a choice closes it; Search commands is at its top),
Data, Model and Help are in the menu bar (Windows and Help), and the dock is a full-screen sheet with the same tabs and the same ×,
opened by the title bar's Values button or by Data, Model or Help.

**Cut text.** A read-only number is shown with six significant digits, and with an exponent
below 0.0001 and from 1000000 (`1.23457e+8`); a name that does not fit its place is cut with an ellipsis and never wraps. Text that
was cut says so: a muted **…** (in a number, before the exponent) and a dotted underline. Point at it, or move the focus to it, and a
one-line tip shows the whole value or name beside a clipboard icon; a click or tap (or Enter) copies it,
and the number turns green and the icon a green tick. This is one display for the Values panel, the Table, a plot's
hover readout, autoX's info strip and readout, the array plot, the equilibrium tables, the sliders, and for names in Values,
legends and window names (a legend entry or a window tab keeps its click for its own job, so it has the tip only).
An axis title too long for its side of the plot is cut the same way on the plot, and its whole text is in the tip when you point at it or focus it; a click still opens the axis dialog.
Input boxes are never shortened.

## Tabs instead of windows

Two sets of tabs replace XPPAUT's windows (see [xppautx-vs-xppaut.md](../xppautx-vs-xppaut.md)).

**The views** are the tabs above the plot: one for each graph and each autoX view, by its name, and a **＋** at the
end for a new graph or a new autoX view. A graph's **×** closes it; the first graph is **main**: always first, with no × (its tooltip says it is always open), and it stays. An autoX view's **×** is "done
with it": a running continuation is stopped first, then the view closes, and closing the last view closes autoX. The title bar
names the view in front. A view's tab is moved by dragging it onto another tab of its kind (a bar shows the side it lands on), by Ctrl+Shift+PageUp and Ctrl+Shift+PageDown on the selected tab (a browser keeps those two keys for its own tabs: use the window, or the menu), or by Move left and Move right in its right-click menu (a long press on a phone). The main graph stays first, and graphs and autoX views keep their two groups. A session file keeps the order. Two views can be side by side: a tab's right-click menu has Split right and Split down, which show that graph in a second group beside or below the first (the ◫ at the end of a strip splits the graph shown there to the right), and a tab dragged over the right or bottom half of the plots shades that half and splits on drop. Each group has its own strip over its plot, the group that holds the selected view has the accent outline, and the bar between them is dragged, or moved with the arrow keys, to resize them. A tab dragged onto the other strip, or Move to first group in its menu, changes its group; the split ends with the last graph of the second group. The main graph stays in the first group. Graphs and autoX views both split: a bifurcation diagram can sit beside a phase plane, a view in a group has autoX's buttons behind an "autoX options" disclosure in its plot bar and the point's info under the plot (the script, output and status strip are in the autoX panel shown whole, with no split). Move left and Move right, and the keys, move a tab within its own strip. Both plots draw live while a run goes on. Below 48 rem (a phone) there is one strip with every tab and one plot; the split is kept and comes back on a wider screen. A session file keeps the split. A view is renamed on its tab: double click it, or choose Rename in its right-click menu (or press F2 on the focused tab), type the name and press Enter; Escape cancels. Choosing another tab leaves autoX open with its diagram and any run in progress. A view comes
forward by itself when XPP waits for a click or a key in it (grabbing a point in autoX, for example).

**The dock** is the right column's tabs: **Values**, **Table**, **Model** (the equations, the ODE source and the last equilibrium) and **Help**,
one open at a time under the header, so the plot and the menu bar stay whole beside it. Its **×** hides it; the header's Table, Model and Help
buttons (and the matching menu entries) show it on their tab. The animation and the array plot open as panels over the page.

**A view in a window of its own.** A view tab's right-click menu (a graph, an autoX view) has **Pop out**, and the dock has a
Pop out button (⇱) for the tab it shows; it opens that one view alone in a window of its own, live, from the same session: what a run
draws or a value changes is seen in both, and a command given in the window runs as from the main one. In the app the window is
a second window of the operating system, which you resize and snap beside the main one; in a browser it is another browser tab
at the page's own address. The view's tab then says so (a ⧉ mark and slanted words), and its place in the main window says
where it went; choosing the tab brings the window to the front. The window's **Pop in** (or its close button, the tab's menu, or Pop in where the view was)
closes it and puts the view back in its tab, and closing the main window closes the others. The Table is one view of the session, so
it is in one place at a time: popping it out takes it out of the dock. A browser may ask to allow pop-ups for the page the
first time. A window of the app that does not close this way (a page that did not load) closes with its close button.

Keys go to the view you are looking at: with the autoX tab in front, `a`,
`n`, `r`, `g`, `d`, `c`, `u`, `p` and `f` are autoX's own keys, as they are
in XPPAUT's autoX window. `Window/Bottom` (raise a plot window) does
nothing: tabs replace stacking, and there is nothing to iconify or
resize — a tab always fills the space it has.

The equilibrium box, which upstream XPP keeps as its own small window,
appears at the top of the right-hand panel, next to the initial
conditions it can import into (`Initial conds` `shoot`, see
[The main commands](05-commands.md)).

## The values panel

In place of the separate parameter, initial-data, delay and boundary
value windows, one **values panel** holds them all, always visible
in the dock's first tab (a sheet on a phone):

- **Parameters** and **State** are always visible. State has two
  columns: **Initial**, the initial conditions you edit, and **Now**, the
  last point of the latest run (read only). `Go` runs from Initial;
  `Run from last state` (`run.last`) copies Now into Initial, then runs;
  **Run from last state** in the permanent toolbar performs that same Last
  action: it copies Now into Initial and runs. **Continue** (Alt+Enter) extends the
  existing trajectory by a duration or to a chosen end time instead. There is no
  copy-without-running action.
- Parameters and Numerics list their fields across the column, as many to a row as fit, in the model's order; a name column is as wide as the longest name in its list (up to 8 rem), and a narrow column keeps one field to a row.
- A value is set when you leave the field (Tab, Enter or a click
  elsewhere): the field shows it, and the next computation uses it. The
  values are *options*: you can edit them while a computation runs too,
  and the edit is taken at once but applied when that computation ends —
  the run in progress keeps the values it started with, the next one
  uses yours. There is nothing pending to send: the value shown is the
  value. There is no `Ok`/`Cancel` for the whole box, as in
  XPPAUT; `Escape` puts back the value that was there. Each changed
  field has a reset button whose tooltip shows the ODE file's value, and
  there is no undo: reset (one field, or the section's **Restore defaults**) is the way back.
- A parameter or initial condition takes a number or a `%formula`,
  exactly as XPPAUT's boxes did (see "Formulas as values", below):
  `%2*pi`; a boundary condition or delay takes an expression. Anything
  else (letters in a parameter box) is refused, not sent: see "What a box
  accepts", below.
- **Load** imports a parameter file (`.par`) XPPAUT wrote, by name (nothing of ours writes one: a set in the model file holds parameters, and **Load values from file** reads sets and defaults of an `.odex` by scope): its count must match
  the model and every parameter must appear exactly once, in any order.
  An unknown, duplicate or missing name reports the file, line and name;
  nothing changes on an error. Initial-condition files (`.ic`) keep one
  value per differential equation in model order; too few or too many
  values report the file and line and change nothing.
- **The sets row** is under the heading of Parameters, States and Numerics, of each graph's plot options, of autoX's
  panel and of the Range and Histogram dialogs, and acts on that section's kind only (a graph's on its own graph; in a
  graph's toolbar the row is folded into one **Sets ▾** drop-down, where the list of sets is called **Apply**):
  **Sets** lists the named sets that hold the section's kind (a set an import brought is marked with its file) and a pick
  applies only that part of it; **Save** writes the section's current values into the model file as a *New set…*, in place
  of that kind in one of the sets the model file itself writes (*Replace parameters in set …*, which says what it replaces
  and keeps the set's other parts), *As defaults…* (the `par` or `init` lines, or the group in the `options` block) or
  *Export…* into another `.odex`; (when the panel is narrower than 24 rem, **Load from file…** and **Restore defaults** are behind a **⋯**) **Load from file…** offers the parts of an `.odex` (its defaults and each set) or of an
  XPPAUT file (`.par`, `.ic`, `.set`) that hold the kind and loads the one you choose; **Restore defaults** puts the
  section's values back from the model file, as XPPAUT's Default button did (an option returns to the
  built-in value with the model's `options` block over it), through the core's `set.restore_defaults` command
  (scope `parameters`, `initial`, `integration`, ...), which redoes the tables once. A field's own reset is the same
  command for that field. **File > Sets** has the same operations for everything or one section (it asks the scope,
  *all* by default, and for plot options the graph), and Rename, Delete and Import XPPAUT session state.
- The core reads a number in a box, a script's answer or a `set` the same
  way everywhere: all of the text must be one number (or a `%formula`),
  so `1O0` (a letter O) or `5x` is refused, with an error naming the
  field, and nothing changes. A `set` of several values is all or
  nothing: if one is refused none is applied, and the error shows on
  that value's field.
- **The checkboxes** next to the variables pick what **x vs t**,
  **Phase** and **Array** plot, like XPPAUT's `xvst`, `pp` and `arry`.
- **Sliders** sit in the Parameters section, with **Add slider**, any number of them (XPPAUT's main
  window had three), including the ones an ODE file sets with `@ s1=...`;
  each is added or edited with a dialog (searchable variable, min, max,
  step/precision), not the small binding window upstream describes.
  Dragging one changes the value as it moves (during a run too, for the
  next run); nothing runs until you run it.
- **Buttons the ODE file defines** (`@ but=name:keys`) appear below Parameters.
- **Boundary conditions** and **Delay initial data** are collapsed
  sections; boundary conditions appear only when the ODE file defines
  them (`b` or `bndry` lines, `boundary` in `.odex`), and delays only for
  delay equations.
- **Numerics** holds the main numerical parameters of the Numerics menu
  ([Numerical parameters](06-numerical-parameters.md)): Total time, Start
  time, Transient time, Dt, the nullcline mesh, the equilibrium (Sing pt)
  controls, Store every N steps, Bounds, the Method (a list), the Jacobian (a list:
  difference or exact) and the method's tolerances and
  step limits, the maximal delay (delay equations only) and the boundary
  value controls. A field the current method does not use is greyed. They
  are options like the others: editable during a run, for the next one.
  A value the program does not take is refused on the field with its
  reason (`Dt must be a number other than 0`).
- **Table** opens the Table ([The Data Table](07-data-table.md)),
  **Equations** lists the equations (XPPAUT's equation listing).

Slider definitions (name, Min, Max and Step) are part of the session and
return when you open its `.snapx`. Open model replaces them with the new
model's `@ s1`, `slo1`, `shi1` presets (likewise 2 and 3). Current and frozen
nullclines also return from a saved session.

Sections can be collapsed and their state saved to and loaded from a settings file.

## Plots and axes

Each plot window (a phase plane in xy mode, a time plot in
aligned mode) is a tab, starting at the window's own axes
(`Viewaxes`), keeping its own zoom while tabs switch, and all done
without a round trip to the core: drag a box to zoom, the wheel zooms
about the pointer, Shift+drag or the middle button pans, pinch and
one-finger drag on touch, a double click (or `0`) goes back to the
window's axes, the nearest point is named
under the mouse, on a tap, or by stepping with `[` `]` from the keyboard,
curves can be hidden from the legend, and CSV export (written by xppautX
itself, then offered as a download) what is shown. The zoom shown and
the earlier runs (drawn lighter until Erase, with a legend toggle) are
held by the core's window and sent as data, so a saved session
(File > Save session) keeps the zoom and the toggle; the earlier runs
themselves are not saved. There is no zoom
history: "Reset zoom" and the **Fit** button
below are the way back. "Use this view" makes the client's current zoom
the window's axes, so PDF/SVG export and Restore agree with
what's on screen.

A **Fit** button sits in the plot's own top-right corner, over the chart
itself, so it stays in reach after a scroll or a zoom that loses the data
— not just in the toolbar above the plot, which keeps its own Fit too. It
does what `Window` `Fit` does: sets the window's axes to the data's
extent. 3D plots have the same corner button, since `Window` `Fit` fits
their box the same way.

There is no fixed count limit on curves in one graph, frozen curves, or
plot windows: they grow as you add them, within available memory. The ICs
**xvst** button plots every checked variable; **pp** takes two or three
axes and reports an error for a larger selection. Curve colors repeat
through the plot palette. Session files and recording snapshots preserve
these counts and deleted slots. Closing a plot removes its frozen curves
along with its labels and markers.

Nullclines, direction fields, equilibria (Sing pts), Text/etc labels and
markers, and frozen curves all draw on the same plot from data the core
sends (docs/ui-v2.md sections 2 and 3), not as separate drawing
operations, so they scale and theme with the rest of the page.

3D plots are XPP's curves-in-a-box, projected and rotated in the browser
with the window's angles; rotate by dragging or the keys that rotated
XPPAUT's window.

## The autoX view

See [autoX interface](09-autox.md#the-autox-view).

## The animation view

See [Creating Animations](10-animations.md#the-animation-view).

## Dialogs and prompts

Every dialog and every question the core asks is one shell: a title with the description under it, a ? that opens the manual's section,
and a × (Escape and a click outside do the same, so there is no Cancel button); the footer holds the one action, named for what it does
("Apply", "Save", "Add slider"; never Run or OK) beside a count of the fields left to fix. A form is about 36 rem wide, a list or a table 52
rem; below 48 rem a dialog is a full-screen sheet with the title and × on top and the action at the bottom. A field's label is left of it in a
wide dialog and above it in a narrow one. Every field shows its current value and an options form sends only the fields you changed. The control
comes from the kind of the value: a number box with its range beside it, a segmented control for up to three short choices and a dropdown for
more, a switch for a yes/no, a picker (that also takes a dropped file) for a file, a swatch with its field for a color, monospace text for a
formula. An error shows once you leave the field or press the action, says the rule and the value ("Must be a number above 0; got -0.05"),
and the action is never disabled: pressed with errors it moves the focus to the first. A required field is marked with an asterisk.

Every XPPAUT pop-up menu, string box, form, yes/no and file selector is now
a dialog: `role=dialog`, focus moves to its first field, Tab cycles
inside it, Escape cancels, and focus returns to where it was. A form
field that picked from a fixed list (`*n` in the protocol) is now a
proper select; a mouse-driven prompt (pick a point, drag a box, drag the
plot) is a mode of the plot itself, with an instruction bar and Cancel,
answered by clicking, tapping or the keyboard (arrows move a crosshair or
corner, Enter picks or fixes it) — never in raw pixels, so the same
prompt works with a mouse, a trackpad or touch.

## What a box accepts

Every box checks what you type as you type it, by what it asks for:

| the box asks for | it takes | for example |
|---|---|---|
| a whole number | digits, with a sign | autoX's Max steps and Mesh intervals, a range's Steps, the animation's frame skip |
| a number | `1e-3`, `-0.5`, `.5` | a window's limits, slider Min, Max and Step, autoX's Step size, Mark values |
| a number or %formula | a number, or `%` and a formula | parameters, initial conditions, Numerics' Total, Dt, ... |
| an expression | a formula, its brackets matched | boundary conditions, delays, a column's formula, the calculator |
| a name | one of the model's names (it suggests them) | Xi vs t, the data table's Replace and Tabulate |
| a file name | a name only: no folder, no leading dot, none of `\ / : * ? " < > \|` | Save's file name, the frames' base name |
| text | anything | labels, search boxes |

Some also have a range (autoX's Collocation points from 2 to 7, a Step above 0). A keystroke, a
paste or a drop that would leave a box with text it never takes, and that
is not on the way to text it does (a stray letter in a number box, say,
or a second decimal point), is refused outright: the box's text does not
change, and a brief message under it names what was wrong (typing
`0.05abc` into a number box types `0.05` and no more; pasting `0.05abc`
over a box leaves it as it was and names the pasted text and where in it
the trouble starts). The box is not marked invalid for this, since its
actual text is still fine.

A box that is left with text that is not what it takes once you leave it
or press Enter — a half-typed number (`-`, `1e-`, a lone `%`) has a red
border and says what is missing ("`1e-` needs an exponent's digits"); a
`%formula` XPP itself refuses once you leave the field (an unknown name,
say) is marked the same way, with XPP's own message. Such a text is never
sent: Enter does nothing, a dialog's OK is disabled, and leaving the box
keeps the text there, still marked, until you correct it or press Escape,
which puts back the value that was there — always the box's own key
first, wherever the focus is: even a panel that closes on Escape (the
values panel as a narrow-screen sheet, say) lets a marked box inside it
drop its own text on the first Escape before a second one closes the
panel. Nothing is silently changed back. The core's own asks say what
each field wants (the protocol's `kinds`); a field they do not describe
takes any text, as before.

**A field's help.** In every option panel, in Settings and in every command form, a field with something to explain has a small ? after its label. Its help is hidden; click or tap the ? to show it under the field, and again to hide it. Several may be open at once, and Escape does not close them. A note about the field's value (its range, or a choice that is not available and why) stays shown.

**Escape, in order.** Each press does one thing, the innermost first: it closes an open menu (the menu bar's, then the plot's ⋯ or the Messages list), then the command drawer; then it cancels a pick or a grab; then a question the program asks is answered as cancelled (a dialog keeps its own Escape: it closes the dialog, and only that); then it closes the topmost open panel, the last one opened (Data, Text, Help, Array plot, Values, Animation, and autoX when nothing runs); and only when none of these is open does it stop a running command. So during a run the first Escape closes a panel and the next one stops the run; in the autoX view, where a continuation is watched, Escape stops it at once. A field with an edit to drop keeps its Escape for the drop (above).

## Long-running commands

There is no per-view Abort button (upstream's Escape-to-abort still
works from the keyboard). The status bar's **Stop** is the one control
for whatever is running, in any view; it exists only while something
runs and turns into a disabled "Stopping…" until the run's next `done`
point. A view's own close (×) means "done with it": it stops a running
job first, then closes; **Stop** itself keeps the view and whatever
partial result it has (an interrupted autoX branch ending on its last
point, ready to Grab and continue).

While a computation runs (an integration, a range, an equilibrium search, a
boundary value problem, an autoX run), the status bar says what
by its full name (`Run › Run from initial… Esc stops`). What you can do meanwhile depends on what an
action is; every button and menu item has one of five kinds:

| Kind | Examples | During a computation |
|---|---|---|
| Control | Stop (Escape), Quit, answering a question | works |
| View | zoom, pan, the legend, switching plot windows, New window, Window/zoom, Viewaxes, Xi vs t, Help, opening or closing a panel, a menu with anything in it that is a view (Nullcline, Dir.field, Kinescope, Graphic stuff) | works; one the program itself carries out (a menu item, New window) runs as soon as the computation ends |
| Option | the values panel's fields and sliders (parameters, initial and boundary conditions, delays, Numerics), Parameters, the Numerics menu's items, File > Sets > Apply set, File > Sets > Restore defaults, autoX's Parameter, Numerics and Mark values | works: taken at once, applied when the computation ends (the run in progress keeps its values); a menu item's dialog opens then |
| Data | Load of values' XPPAUT files, Import XPPAUT session state, every file written, Save session, autoX's Save and Load diagram, autoX's Grab | disabled |
| Computation | Integrate and Initialconds, Continue, Range, autoX's Run, Nullclines, Dir.field and Flow, Sing pts (equilibria), Stochastic, a model's own buttons | disabled |

A disabled control says so in its tooltip ("Not while a computation
runs: available when it ends"), and a key of those kinds typed during a
computation does nothing and is not kept to act afterwards; Escape is
Stop. Menus still open: only their items that would save, load or
compute are greyed out. Nothing is disabled merely because the program
is busy for a moment otherwise (catching up with a zoom or a window you
picked): a click then is carried out in its turn, never lost. While the
program asks you something, only answering or cancelling that question
applies. Typing ahead into menus still works: I then G typed quickly
integrates, because the G answers the menu the I opens. Options stay
usable during a run: an edit is sent at once and shown as the value,
and it applies when the run ends, never to the run in progress; so do
autoX's Parameter, Numerics and Mark values forms (for the next autoX
run).

## Saving pictures and files

The desktop's operating-system save dialog asks before replacing an
existing file. Accepting that dialog authorizes only the chosen path for
that prompt; the core does not ask again. Frozen nullcline destinations
ask separately before replacement. Values Save and the table and plot Export menus
use this same desktop picker. A recording keeps the dialog's answer, so replay uses
the same decision even if the file now exists.

In a browser, every export and save is a download under its default name. The core writes it into a scratch folder of the
model, never the model's folder, and the page takes it from there, so there is no copy to replace and no replace question. The core's scratch copy is removed once the browser has the file.
Recordings keep each core decision too, so replay does not gain a question
or turn No into a write when the destination's existence changes.
No keeps the destination as it was and delivers nothing. A failed save
shows one error and keeps the old file. An empty export says
**“Nothing to save”** before asking for a name.
This also applies to autoX's Save diagram and the session written
beside an imported XPPAUT `.set`. Declining the last keeps the imported values
applied, without changing the session file. Scripts can put `replace:1` on
the saving command to authorize it, or `replace:-1` to decline it.

Files (PDF/SVG, GIF, `.dat`, tables, kinescope frames) are
written next to the ODE file, by the program, exactly as XPPAUT does. The
browser never silently downloads anything on its own.

- **Open** (Import XPPAUT session state, Load diagram, the browser's Load, ...): a command of the
  File menu (or a key, a pin or Search commands) that opens, saves or loads a file opens the file picker at once, with no form in
  front: what else it needs comes from the file you pick (the Graph, Diagram and Array plot exports take pdf, svg or gif from the
  extension of the name; Import values file takes parameters from `.par` and initial conditions from `.ic`; an animation's export takes
  a GIF from `.gif` and its frames from `.ppm`; a name whose extension names none or two of them is refused, listing them), from the
  active window, from the value in force (Save session as keeps the data table unless Settings says otherwise) or from the menu item
  you clicked (File > Export > Graph as > PDF). Load a named part of a file picks the file first and then lists its sets. In a browser
  the picker opens from your click itself; where it cannot, the page shows a prompt whose "Choose file…" opens the browser's own file picker, showing
  the files of the kind the command reads (`*.set`, ...); picked files are uploaded into
  xppautX's working directory (the model's folder) so relative names in
  `#include`, tables and diagrams keep resolving as they always have.
  Every copy into the folder works the same way, the Values panel's Load
  of a `.par` or `.ic` included: a name that already exists with
  different content asks to Replace, Keep both, or Cancel (Cancel copies
  and reads nothing), and a file with the same content is not copied
  again. Nothing is copied while a computation runs: the copy is refused
  with "Not while a computation runs", so a run never has a file it
  reads replaced under it.
- **Save** (Save session, Save diagram, PDF/SVG, ...): in the desktop window, the window's own Save dialog, with the name suggested, and xppautX writes the file where it is chosen. In a browser the save is the browser's own (the picker under the default name where it can pick, else a download under that name); xppautX writes the file into a scratch folder and the page takes it from there, so the model's folder gets no copy. Cancelling the browser's dialog writes nothing.
- **Missing companions**: when xppautX reports it cannot open a file, the
  notification offers "Add file…", which uploads it under that name and
  repeats the command (a different file already there under that name
  asks to Replace or Cancel).

In the desktop window (not the browser), every Open and Save shows the
operating system's own file dialog instead: it starts in the model's
folder with the suggested name, lists the files of the kind the command
reads or writes (All files is one choice away, for the tables a `.set`
uses), and xppautX reads or writes the file right where you picked it,
with nothing copied into the model's folder. Cancel there cancels the
command. A save onto an existing file asks "File Exists! Overwrite?" in
the page, as before, rather than in the dialog. File > Open model… uses
the same dialog.

Two differences from XPPAUT worth knowing:

- Pictures saved as GIF or PPM (kinescope, animation frames, array plots)
  are written by xppautX itself, but from pixels the browser drew, not a
  copy of XPPAUT's pixmap, and their colors are rounded to 216 shades (the
  GIF format takes 256 colors, and a browser smooths its lines).
- Kinescope frames live in the page as data (not bitmaps): reloading the
  page loses them.

## No compiler needed

Everything in xppautX works without a compiler. A model that called a
compiled C library (`export`, `dll_lib`/`dll_fun`, a network's
`import`) no longer loads: those statements were removed.

The title bar's Help button (or F1) opens this manual in the page's Help view. Its About button shows the version, the author, links to the author's email, GitHub and LinkedIn, the source and where to report a problem, and the credit to XPPAUT and its author (Help > About xppautX in the menu bar opens it too; a link opens in the system's default browser, from the page and from the desktop window).

## The log

What xppautX prints — including autoX's table (`Output`, in the autoX
view) — goes to **Messages** at the bottom of the page, quiet by default
(warnings and errors); `--verbose`/`--debug` raise the level.
The terminal that started it gets only what the page cannot show: the
warnings and errors, since the page may be closed, and the browser's
address; with `--verbose` or `--debug`, or when the settings send the log to a file (`log_to_file`, `.xppautx/xppautx.log` in the model's folder), everything
(the file gets all of it either way). The
core never prints to stdout or stderr directly, so nothing bypasses
Messages.

**A model's folder** may hold a `.xppautx` folder (made only when something needs it; it holds no `.gitignore`, so if the model is in a git repository, add `.xppautx/tmp/` and `.xppautx/*.log` to yours): its `settings.json` has the same keys as yours and is put on top of them, key by key, for that model (never the update check; a bad one is reported with its file and line, and none of it is used), `xppautx.log` is the log when `log_to_file` is on (a fresh one at each start when no other xppautX uses the folder, appended to otherwise), and `tmp/` holds autoX's scratch files while the program runs. A model in a folder you cannot write to gets an error naming the folder where `.xppautx` is needed.

**File > Settings** opens the Settings window: the groups of `settings.json` at the side (General, Colors, Keymap, Page, Updates; a list on a phone), each setting with where its value comes from (default, user or folder). A **User / Folder** switch at the top picks the file shown and changed: the user's `settings.json`, or the model's own `.xppautx/settings.json` (the Folder button names the model's folder; it goes on top of the user's, key by key, and holds every setting but the update check). A change is saved as you make it, in place, keeping the file's comments; the ↺ beside a value takes it out of the file shown, so it is the one below (the user's, the default). The file shown is named at the bottom, with an **Open file** button that opens it in the system's own program for `.json` files (off until the file exists: change a value to make it). Help > Keyboard shortcuts opens the same window at Keymap, which lists the pins and then the keys; the keymap is the user's, so it is not shown in the Folder view. The window is the one place for these settings: there is no second form. It also holds the eight colors the program draws with: the continuation diagram's stable and unstable
equilibria and periodic orbits, the x and y nullclines, and the stable and unstable manifolds of a saddle. They are the user's, one
list for every model, kept in `settings.json`, and apply to what is drawn or computed after they are changed (a diagram point keeps
the color of its kind when it was stored).

## Formulas as values

You can enter a formula instead of a plain number in the values panel and
in the prompts that ask for one number (the "number or %formula" boxes
above: Numerics' Total, Dt, ...): the first character must be `%`, e.g.
`%2*pi` or `%sin(1.5)`; it is evaluated and converted to a number when
the field takes effect. A form's number fields (a window's limits, autoX's
Numerics) take plain numbers only.


## Output filenames

Every output uses a file dialog, including array plots, animation GIFs,
kinescope frames, eigenvector manifolds and periodic-orbit data. Cancel
writes nothing. Options forms contain options; file names are asked
separately and kept whole. A bad name is an error.

Defaults use the model's base: `lecar.csv`, `lecar.pdf`, `lecar.svg`,
`lecar.gif`, `lecar.dat`, `lecar.csv`, `lecar.snapx`. Another output of the
same type adds its purpose, such as `lecar-curves.csv`, `lecar-array.pdf`
or `lecar-eigen1-stable.dat`. Kinescope and animation PPM sequences ask
once, then number the frames `_0000`, `_0001`, etc. before its extension (the
run file rule); an existing file still needs its own replacement decision. Kinescope
Make Anigif saves all captured frames into one GIF. The browser delivers
every committed output, capturing its bytes before answering the next
export prompt even when both picker destinations use the same basename. Browser saves are downloads under the default name; the desktop window's save dialog names the file and its folder, starting in the model's folder; the desktop's save dialog can choose a destination on disk.

### Check for updates

xppautX also looks for a newer release when the window or the browser page opens, at most once a day, unless
the **Check for updates** switch of Settings is off (`check_for_updates` in `settings.json`). A newer release shows as a
quiet notice in the status bar, "xppautX X.Y.Z is available", never a dialog; clicking it opens the dialog below. A check
that fails shows nothing and is told in the log at INFO. `--silent` and `--server` never check.

Help > Check for updates (in the window's Help menu or the page's Help view)
asks GitHub for the latest xppautX release whenever you choose it. A newer release shows its version and
**Update** (or **Open the release page** where xppautX cannot install it, with the reason) and **Close**. The release page
opens in your system browser (a new tab in browser mode). Nothing downloads by itself: **Update** downloads the file that
fits how xppautX was installed, with the status bar's progress and **Stop**, checks it against the size and sha256 digest of
GitHub's release list, and then:

- a portable copy (the Linux .tar.gz, the Windows .zip, in a folder xppautX can write) has its program swapped in from the
  archive; the notice becomes "Restart to use version X" with **Restart now** and **Later** (Later: the next start runs it);
- an .msi (Windows) or a .deb (Linux) is kept beside the settings and offered as "Install X and restart" with **Install and
  restart** and **Later**; it is checked again before it is offered at the next start and before the installer starts. The
  installer asks for permission itself (Windows' installer, the system's software installer); xppautX never uses sudo and
  quits so the program can be replaced. The Windows installer starts xppautX again when it is done, reopening the session or
  model you had (an .msi you run yourself starts nothing);
- a build from a source checkout, macOS and a folder xppautX cannot write only open the release page, saying why.

Restart now and Install and restart ask the question Quit asks (save the session first, don't save, cancel). During a computation
the same question comes up with the run going on: Save session stops the run, saves the session and then restarts or installs;
Don't save stops the run and then restarts or installs at once; Cancel leaves the run alone. After a restart xppautX reopens the
session saved or the model it had open. A current or newer installed version says “xppautX X.Y.Z is the latest”; an unavailable network, invalid answer
or unversioned development build shows why the check failed. A pre-release build (a beta) is told of the
highest newer version including pre-releases, by SemVer precedence (a beta
is lower than the release of its own numbers); a release build is never
offered a beta. Development
builds described from a release tag compare that base version.
Closing a pending check lets you immediately try again. Failures show their
actual source: the program version or the API answer, with its line when
known. The desktop binding accepts only a release tag page, and reports a
failed system browser opener.

Writes into a missing folder ask **Create the folder <folder>?**. A model path outside its folder first asks for outside-path approval, then asks separately to create the folder. No answer refuses; `--yes` accepts and prints the answer, and `--check` asks nothing and creates nothing. Existing folders are not asked again. Links on the way are refused and new folders are private (0700 on POSIX). Permission denied names the folder and the requesting source or command, says it needs administrator rights and to choose another place; the program never elevates itself. The desktop save dialog retries in the writable model folder, or Documents, after this error..
