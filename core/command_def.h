#pragma once

/* The command registry's vocabulary (W308, W353, W530): what a command
   row (Command) and its arguments (Argument) are made of, and the validated
   arguments a handler receives (Arguments). A resource's rows live in its
   own file (commands_window.cpp), each file giving one table
   (`std::span<const Command>`) that command_registry.cpp joins; the
   validator (command_validate.cpp), the server text tokenizer
   (command_text.cpp) and help/hello (command_registry.cpp) read the same
   rows. A handler never reads the JSON line: it asks Arguments. */
#include "colormap.h"
#include "json_number.h"
#include "model_features.h"
#include "xpp_error.h"
#include "xpp_text.h"
#include <array>
#include <cstddef>
#include <optional>
#include <span>
#include <string>
#include <string_view>
#include <utility>
#include <variant>
#include <vector>
#include <expected>

namespace xpp { struct Session; class FileSystem; enum class CommandCategory; }
namespace xpp::command {

/* Registry requests describe small operations; bulk data uses /files. */
inline constexpr std::size_t MAX_COMMAND_BYTES = 16384;
/* Room for descriptive command names and opaque client correlation ids. */
inline constexpr std::size_t MAX_TEXT_BYTES = 1024;
/* A formula is a model's expression, as long as a model line: only the command's own size bounds it. */
inline constexpr std::size_t MAX_EXPRESSION_BYTES = MAX_COMMAND_BYTES;
/* The most items a list or map argument takes unless its row says fewer or more. */
inline constexpr std::size_t MAX_ITEMS = 256;
/* The largest whole number a JSON number carries exactly (2^53 - 1): an
   integer argument's bounds unless its row narrows them. */
inline constexpr long long MAX_INTEGER = 9007199254740991LL;
inline constexpr const char *COMMAND_KEY = "cmd";
inline constexpr const char *ID_KEY = "id";
/* The save decision every command takes (docs/protocol.md "Saving data"): 1 replaces an existing file it writes, -1 declines,
   0 or left out asks. Read by reset_save_decision for every command line, so validation skips it as an argument. */
inline constexpr const char *REPLACE_KEY = "replace";
/* Explicitly request the existing authorized file dialog before executing a file command. */
inline constexpr const char *FILE_PICKER_KEY = "file_picker";
inline constexpr const char *PICKER_FILE = "selected_file";
/* the one command whose server text form takes its argument by position (`help NAME`) */
inline constexpr std::string_view HELP_COMMAND = "help";
/* what `help` is asked for to describe the events instead of the commands */
inline constexpr std::string_view EVENTS_TOPIC = "events";

/* integer and real are finite numbers; text, expression, name, file, path
   and color are JSON strings (max_length bytes at most); window and
   new_name are W353's: an open graph or view, and a name a window may take;
   list and map hold one level of `element` values (real_pair is exactly two finite reals, for search bounds; text_list is a list of
   texts, for a map's values (a command's keys: keymap.set's bindings), as real_pair is a pair: still one level, never a list of lists; no recursive containers). A map's keys are names
   of its `names` kind, or any text. */
enum class Type { text, integer, real, boolean, choice, expression, model_name, file, path, color,
                  list, map, window, new_name, real_pair, text_list };
/* what a name argument may name in the model, matched as the model does
   (any case): a parameter, a variable (one with an initial condition),
   either, or any name the model defines. `none` for a map whose keys are
   plain text. `column`: a column of the stored data (what a plot axis takes): T, a variable, an
   auxiliary or a column the data table added. */
enum class NameSet { none, parameter, variable, either, any, column };

/* One end of a number's range: nothing, a constant, or a quantity of the
   session (a run's end time, the autoX threads' maximum) that a callback
   reads when the command is checked. hello names the quantity; a check
   with no session (a recording's shape check) skips it. */
struct Bound {
    std::optional<double> value = std::nullopt;
    const char *quantity = nullptr;
    double (*of)(const Session &) = nullptr;
};
constexpr Bound constant(double value) { return Bound{value, nullptr, nullptr}; }
constexpr Bound session_quantity(const char *name, double (*of)(const Session &))
{
    return Bound{std::nullopt, name, of};
}

/* the file filter that takes any file: a command's file_wild unless it names its own */
inline constexpr std::string_view ANY_FILE = "*";

/* the error of a command that needs a model while none is open (the start screen, W232) */
inline constexpr const char *NO_MODEL_OPEN = "No model is open: open one first (Open model)";

struct Argument {
    const char *name;
    Type type;
    bool required;
    std::size_t max_length = MAX_TEXT_BYTES;
    std::span<const char *const> choices = {};
    /* integer and real, and a list's or map's numbers */
    Bound min = {};
    Bound max = {};
    /* a model_name, a list of names, or a map's keys */
    NameSet names = NameSet::none;
    /* a list's or map's values: any scalar type above */
    Type element = Type::text;
    std::size_t max_items = MAX_ITEMS;
    /* a text that may hold line breaks and tabs (a recording's note); any other control character is refused */
    bool multiline = false;
    /* the .odex key, inside the command's `panel` group, of the option row this argument sets (W616): the page shows the row in the
       group's panel and leaves the argument out of the form; the argument stays for scripts, which may still give it */
    const char *option = "";
    /* what the argument is, in one line: the help under its field in a form; "" for none */
    const char *description = "";
    /* a choice the file's extension settles (W873): left out, it is the choice whose name, with a dot before it, ends the file's name (".pdf" for
       pdf); `extensions` lists the extension of each choice, in the order of `choices`, where the names are not the extensions (".par" for
       parameters). An extension that names no choice or two is an error that lists them. Needs the command's one file argument. */
    bool from_extension = false;
    std::span<const char *const> extensions = {};
};
/* the choice argument `arg` taken from the file's extension when left out */
constexpr Argument by_extension(Argument arg, std::span<const char *const> extensions = {})
{
    arg.from_extension = true;
    arg.extensions = extensions;
    return arg;
}
/* the argument set by the option row with `key` */
constexpr Argument set_by(Argument arg, const char *key)
{
    arg.option = key;
    return arg;
}
/* Arguments that go together: exactly one of them, at most one, or all or
   none. A grouped argument is not `required`. */
enum class GroupRule { exactly_one, at_most_one, together };
struct Group {
    GroupRule rule;
    std::span<const char *const> arguments;
};
struct ResultField {
    const char *name;
    const char *type;
};

/* A value an argument takes: a scalar, a list of scalars, or a map of
   scalars by name, in the order written. */
using Scalar = std::variant<bool, long long, double, std::string, Color, std::array<double, 2>, std::vector<std::string>>;
using Entry = std::pair<std::string, Scalar>;
using Value = std::variant<Scalar, std::vector<Scalar>, std::vector<Entry>>;

/* The validated arguments of one command, typed by their rows (never the
   JSON). T is bool, long long (integer), double (real), std::string (text,
   choice, expression, name, file, path, window, new_name) or Color. A
   required argument is always there; one a row marks optional is asked with
   optional() or has(). Asking for a name the command did not give, or in a
   type its row does not declare, is the handler's bug and throws. */
class Arguments {
public:
    bool has(std::string_view name) const { return find(name) != nullptr; }
    template <class T> const T &get(std::string_view name) const
    {
        return std::get<T>(std::get<Scalar>(need(name)));
    }
    template <class T> std::optional<T> optional(std::string_view name) const
    {
        const Value *value = find(name);
        if (!value) return std::nullopt;
        return std::get<T>(std::get<Scalar>(*value));
    }
    /* a list's items (empty when not given) */
    template <class T> std::vector<T> list(std::string_view name) const
    {
        std::vector<T> items;
        if (const Value *value = find(name))
            for (const Scalar &item : std::get<std::vector<Scalar>>(*value)) items.push_back(std::get<T>(item));
        return items;
    }
    /* a map's entries (empty when not given) */
    template <class T> std::vector<std::pair<std::string, T>> map(std::string_view name) const
    {
        std::vector<std::pair<std::string, T>> entries;
        if (const Value *value = find(name))
            for (const Entry &entry : std::get<std::vector<Entry>>(*value))
                entries.emplace_back(entry.first, std::get<T>(entry.second));
        return entries;
    }
    /* the validator's: store what the row's type made of the argument */
    void add(std::string name, Value value)
    {
        for (auto &[given, old] : given_)
            if (given == name) { old = std::move(value); return; }
        given_.emplace_back(std::move(name), std::move(value));
    }

private:
    const Value *find(std::string_view name) const
    {
        for (const auto &[given, value] : given_)
            if (given == name) return &value;
        return nullptr;
    }
    const Value &need(std::string_view name) const;
    std::vector<std::pair<std::string, Value>> given_;
};

/* a list of names as the C strings a row's choices are, made from the one list each choice has elsewhere (line_style.h,
   grobs.h, colormap.h, numerics_options.h) so no name is written twice */
template <std::size_t N> constexpr std::array<const char *, N> c_names(const std::array<std::string_view, N> &names)
{
    std::array<const char *, N> out{};
    for (std::size_t i = 0; i < N; ++i) out[i] = names[i].data();
    return out;
}

/* a row's arguments made of two lists (a command that takes another's, then its own) */
template <std::size_t A, std::size_t B> constexpr std::array<Argument, A + B> join(const std::array<Argument, A> &a, const std::array<Argument, B> &b)
{
    std::array<Argument, A + B> out{};
    for (std::size_t i = 0; i < A; ++i) out[i] = a[i];
    for (std::size_t i = 0; i < B; ++i) out[A + i] = b[i];
    return out;
}

/* what a session must hold for a command to run: met tells it, needs says why in words (the refusal, the greyed item, the state's list) */
struct SessionNeed {
    bool (*met)(const xpp::Session &s) = nullptr;
    std::string_view needs;
};

struct Command;
/* A handler runs after validation: the session, its row, the typed
   arguments and the command's place (for the errors it returns). */
using Handler = Result<std::string> (*)(Session &, const Command &, const Arguments &, const Place &);
struct Command {
    const char *name;
    std::span<const Argument> arguments;
    char kind;
    CommandCategory category;
    /* the command's name inside its menu, in plain words (sentence case, no mnemonic letters, no listed choices), unique within its menu_path and
       short: what is clear under the menu's own words (`Graph PDF` under File › Export). A row with no menu_path has no menu: its label is its name.
       Everywhere else a command is shown by full_name(), derived */
    const char *label;
    /* the menu groups above the label, slash-separated (`File/Sets`), its first one a menu of the bar; the label does not repeat them */
    const char *menu_path;
    const char *description;
    std::span<const ResultField> results;
    std::span<const char *const> events;
    bool step;
    Handler execute;
    std::span<const Group> groups = {};
    /* One key each (a single key or a modifier combination), Ctrl means Cmd on macOS. Empty for most commands: the
       user binds any command in the keymap editor. */
    std::span<const char *const> default_keys = {};
    /* File dialogs are presentation of the row; write dialogs use the existing single-use native save grant. */
    const char *file_mode = "read";
    const char *file_wild = ANY_FILE.data();
    /* the option group whose generated panel (options_panels.h) the page opens in place of this command's own form: the command stays
       the one scripts and recordings send; "" for a command with a form of its own */
    const char *panel = "";
    /* the text of the action in the command's form (a footer button named for what it does: "Save set"); "" takes the default, "Apply" for
       an option and the label for the rest (command_registry.cpp), never Run or OK */
    const char *action = "";
    /* the model feature the command is for (model_features.h): a model without it does not show the command in its menu, Search commands
       lists it greyed with the reason, and running it is an error saying so */
    Feature needs = Feature::none;
    /* a thing of the session the command needs (an animation loaded, captured frames, an open array plot): a session without it refuses the
       command with `needs`, the menus grey its item with it and the state event names it (SessionNeed; met null for none) */
    SessionNeed requires_session = {};
    /* the name of one of the row's choice arguments, "" for none: the menu shows the row as a submenu named by its label with an item per value
       of that choice (its label derived from the value), and an item runs the command with that value, so File > Export > Model as holds Python,
       Python numpy and Python numba (W767); the palette lists each item and the arguments stay the ones scripts and recordings send */
    const char *menu_choice = "";
    /* one other argument an item of that submenu sends with it, as its name and value ("target", "table": File > Export > Data as holds
       the table's formats, and the table is not asked); "" for none. Scripts, recordings and clients still send the argument themselves */
    const char *menu_fixed_argument = "", *menu_fixed_value = "";
    /* the command run with none of its arguments picks a point on the diagram (autoX's Grab): the page sends such a row at once, its form
       left out, the arguments staying the ones scripts send; false for every other row */
    bool pick = false;
    /* the row runs with no model open (the start screen, W232): the user's own settings, which are not a model's. The row's
       handler refuses what does need one (a model folder's file), so the gate in ui_json.cpp only asks the row, never the arguments */
    bool without_model = false;
};

/* The one file picked for a command; optional paths (Open model) have their own startup picker. */
const Argument *picker_argument(const Command &command);
/* The command's name outside its menu (palette, status line, keymap, recordings, file dialogs): the menu path and the label, `File › Export › Graph PDF`;
   a row with no menu is its label. Derived here only, never written apart: the label is what is clear inside the menu. */
std::string full_name(const Command &command);
/* between a menu path's groups and its label in a full name; the page's menu paths (the manual's, the palette's) read the same */
inline constexpr std::string_view MENU_SEPARATOR = " \u203a ";

/* A command's result object, built member by member in the order its row
   declares them: `ResultObject().integer("rows", 3).text("status", "ok").done()`. */
class ResultObject {
public:
    ResultObject &boolean(std::string_view name, bool value) { return raw(name, value ? "true" : "false"); }
    ResultObject &integer(std::string_view name, long long value) { return raw(name, std::to_string(value)); }
    ResultObject &real(std::string_view name, double value)
    {
        std::string text;
        json::json_append_number_shortest(text, value);
        return raw(name, text);
    }
    ResultObject &text(std::string_view name, std::string_view value)
    {
        std::string quoted;
        json_append_string(quoted, value);
        return raw(name, quoted);
    }
    /* a member that is already JSON (an object, a list) */
    ResultObject &raw(std::string_view name, std::string_view json)
    {
        if (text_.size() > 1) text_ += ',';
        json_append_string(text_, name);
        text_ += ':';
        text_ += json;
        return *this;
    }
    std::string done() { return text_ + '}'; }

private:
    std::string text_ = "{";
};

/* The result of a command that only does something, or finds a whole number: its error, else its one member
   (`{"undone":true}`, `{"first_row":10}`). */
inline Result<std::string> performed(const Result<> &done, const char *name)
{
    if (!done) return std::unexpected<Error>(done.error());
    return ResultObject().boolean(name, true).done();
}
inline Result<std::string> found(const Result<int> &value, const char *name)
{
    if (!value) return std::unexpected<Error>(value.error());
    return ResultObject().integer(name, *value).done();
}

/* Every resource's table, joined in command_registry.cpp's TABLES: a card
   that moves a resource's commands adds its file's function there. */
std::span<const Command> window_commands();
std::span<const Command> annotation_commands();
std::span<const Command> run_commands();
std::span<const Command> initial_conditions_commands();
std::span<const Command> boundary_value_commands();
std::span<const Command> autox_commands();
std::span<const Command> plot_commands();
std::span<const Command> analysis_commands();
std::span<const Command> table_commands();
std::span<const Command> data_commands();
std::span<const Command> set_commands();
std::span<const Command> value_commands();
std::span<const Command> session_commands();
/* the model resource (xpp_model_commands.cpp: the program's application, which carries a load out), the settings resource
   (xpp_settings_commands.cpp: the application, with the settings it keeps) and the update resource (xpp_update_commands.cpp): defined above
   the registry, so handed to it once at the start (install_application_commands, xpp_batch.h), where each stands in `help`'s order */
std::span<const Command> model_commands();
std::span<const Command> recording_commands();
std::span<const Command> keymap_commands();
std::span<const Command> options_commands();
std::span<const Command> events_commands();
std::span<const Command> tool_commands();
std::span<const Command> update_commands();
std::span<const Command> settings_commands();
void install_application(std::span<const Command> model, std::span<const Command> settings, std::span<const Command> update);

/* the handler of a command the front end answers itself (xpp::ui.front_end_command): the row names the command, its arguments and its result */
Result<std::string> front_end(Session &s, const Command &command, const Arguments &args, const Place &place);
/* what session.open_model answers once the model it asked for is loaded: the model, its variables and its parameters */
std::string opened_model_result(const Session &s);

/* A command whose arguments are numerics options (run.configure, boundary_value.configure): every argument given is the
   option `key_prefix` + its name, all checked together and set all or nothing; the result holds each one's
   value now. */
Result<std::string> configure_numerics(Session &s, const Command &command, const Arguments &args, const Place &place,
                                       std::string_view key_prefix);
/* boundary_value.configure's arguments are the options' keys without this prefix */
inline constexpr std::string_view BVP_KEY_PREFIX = "bvp_";
/* the registry command that sets the numerics option `key`, "" when none does (`set` takes the others) */
std::string_view numerics_command(std::string_view key);
std::span<const Command> equilibrium_commands();
std::span<const Command> nullcline_commands();
std::span<const Command> direction_field_commands();
std::span<const Command> kinescope_commands();
std::span<const Command> animation_commands();
std::span<const Command> array_plot_commands();

/* the bytes of the file a command just wrote (the one the user named, in the model's folder) */
Result<unsigned long long> file_size(FileSystem &fs, std::string_view file, const Command &command, const Place &place);

/* Check the line's arguments against the row and give them typed, or the
   first fault (all or nothing: a handler runs only on success). session
   is null for a recording's shape check, which skips what needs the model
   or the session. paths_allowed: the line came from --server's own input,
   the only origin a `path` argument may come from. */
Result<Arguments> validate(Session *session, const Command &command, const char *line, const Place &place,
                           bool paths_allowed);
/* The registry's row of that name, null when there is none. */
const Command *find(std::string_view name);
/* The registry rows in hello order, for the keymap as well as navigation. */
std::vector<const Command *> rows();
/* hello and help name a type this way. */
const char *type_name(Type type);
/* The row in the server text form: the `--name value` words after the command's name into the one JSON object the validator reads. */
Result<std::string> tokenize_command(const Command &command, const char *words, const Place &place);
/* A command value (W772): a command with fixed argument values, written as the server text form, the name and then `--argument value`
   words in the row's own order, single values only (`model.export --language python`; no arguments is the bare name). What a key
   binding, a pin and a model's button name, one spelling each. `run` is the command as the JSON a client sends, the file asked for
   by the picker when the command needs one and the value gives none (as a menu item does). */
struct CommandValue {
    const Command *command;
    std::string run;
    bool has_arguments;
};
/* The value in `text`, checked as the command checks its arguments (no model, no path, no list or map), all or nothing; the error is
   at `place`. A value not written as above is refused with the spelling to write. */
Result<CommandValue> read_value(std::string_view text, const Place &place);
/* The row as hello and help describe it, a JSON object appended to out. */
void append_command(std::string &out, const Command &command);
/* Whether the client id is text of at most MAX_TEXT_BYTES. */
bool valid_id(const char *value);

} // namespace xpp::command
