/* The protocol front end: an XppUi table that talks line-delimited JSON.

   One JSON object per line in each direction. What the core shows goes out
   as events ("ev"), as data (series, plots, nullclines, marks, the autoX
   diagram, animation frames: the page draws them); keys, parameter edits
   and the answers to prompts come in as commands ("cmd"). A prompt (menu,
   string box, file name, mouse pick, ...) is an "ask" event with an id; the
   core blocks until the matching {"cmd":"answer","id":N,...} arrives.
   See docs/protocol.md.

   This file holds the XppUi table, the command dispatch, the input
   classifier, install and hello; ui_json_internal.h names
   the files that hold the rest. */
#include "model.h"
#include "model_record.h"
#include "options_panels.h"
#include "grobs.h"
#include "ui_json.h"
#include "json_files.h"
#include "model_load.h"
#include "integrate.h"
#include "ui_json_internal.h"
#include "autox_run.h"
#include "autox_evd.h"
#include "image_format.h"
#include "picture.h"
#include "data_formats.h"
#include "export_model.h"
#include "xpp_path.h"
#include "json_error.h"
#include "xpp_log.h"
#include "xpp_inbox.h"
#include "xpp_job.h"
#include "many_pops.h"
#include "command_def.h"
#include "command_registry.h"
#include "mykeydef.h"
#include "userbut.h"
#include "xpp_globals.h"
#include "model_request.h"
#include "xpp_leave.h"
#include "plot_data.h"
#include "phase_data.h"
#include "marks_data.h"
#include "ani_data.h"
#include "autox_data.h"
#include "autox_options.h"
#include "numerics_options.h"
#include "model_numerics.h"
#include <algorithm>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <math.h>
#include <array>
#include <cstring>
#include <deque>
#include <expected>
#include <functional>
#include <iterator>
#include <memory>
#include <mutex>
#include <new>
#include <span>
#include <string_view>
#include <unordered_map>
#include <utility>
#include <vector>
#include "colormap.h"
#include "xpp_files.h"
#include "recx.h"
#include "event_registry.h"
#include "session.h"
#include "xpp_lines.h"
#include "xpp_zip.h"
#include "browse.h"
#include "json_reader.h"
#include "format_version.h"
#include "autox_codes.h"
#include "comline.h"
#include "command_category.h"
#include "data_event.h"
#include "model_features.h"
#include "solver.h"
#include "struct.h"
#include "text_style.h"
#include "xpp_io.h"
#include "xpp_mem.h"
#include "xpp_types.h"
#include "xpp_ui.h"
namespace xpp { namespace settings { struct Read; } }

/* the core's own globals and functions that have no header of their own */

namespace xpp::json {

ProtocolSession session;

xpp::Session &client() { return xpp::client_session(); }

/* --silent returns the logging owner's error count; an interactive
   session's errors were shown as they came, so its end is always 0. */
static int exit_code(void) { return session.silent ? xpp::log_exit_code() : 0; }

namespace {

/* the job.stopped event: {"ev":"job.stopped","at":AT}: where the running job was when it was
   cancelled (docs/protocol.md "stopped"). A script replays the
   interruption from AT. */
void send_stopped(void)
{
    std::string b;
    b += xpp::events::open(xpp::events::JOB_STOPPED);
    BUF_LIT(b, ",\"at\":");
    buf_stopped_at(b);
    BUF_LIT(b, "}");
    send_buf(b);
}

/* "question":Q,"recording":R of one leave question (model_switch.h), in hello's `quit` */
void buf_leave_question(std::string &b, xpp::Leave leave)
{
    BUF_LIT(b, "\"question\":");
    buf_str(b, xpp::leave_question(leave, false));
    BUF_LIT(b, ",\"recording\":");
    buf_str(b, xpp::leave_question(leave, true));
}

} // namespace

void quit_session(void)
{
    if (session.silent && xpp::log_exit_code() == 0 && !player_finished())
        j_command_error("play", "Playback ended before every recorded step and input played");
    exit(exit_code());
}

/* a client's quit command is a normal end (W112): the bye first, as the
   end of a session says it, so a front end that waits on one (browser mode's
   at_exit) knows the exit was meant; a silent error stays exit 1 without it */
void quit_command(void)
{
    if (exit_code() == 0) send_simple(xpp::events::SESSION_BYE);
    quit_session();
}

/* --silent's internal command list must match the command's dialogue. */
void silent_fail(const char *what, const char *line, const char *ask)
{
    std::string why = what;
    if (ask && ask[0]) why += xpp::format("\n  open question: {}}}", ask);
    xpp::Place at = xpp::command_place();
    if (at.source.empty()) at.source = line;
    xpp::log(XPP_LOG_ERROR, "{}\n  line: {}\n", xpp::Error{"silent commands", why, at}.text(), line);
    exit(1);
}

/* the command that stops the running computation: the reader thread acts on it the moment it arrives, in JSON or in server text */
constexpr std::string_view ABORT_COMMAND = "run.stop";
bool is_abort(const char *line) { return xpp::command::name(line) == ABORT_COMMAND; }

/* the parameters' edit: acted on at once under a job that computes nothing (a prompt open, the animation playing),
   as a `set` was, so a slider moves a parameter under the animation */
constexpr std::string_view PARAMETERS_COMMAND = "value.set_parameters";
bool is_parameter_edit(const char *line) { return xpp::command::name(line) == PARAMETERS_COMMAND; }

/* the table's paging, answered at once, even during a computation or a prompt: it only reads (and steers the view) */
constexpr std::string_view PAGE_COMMAND = "data.page";
bool is_page(const char *line) { return xpp::command::name(line) == PAGE_COMMAND; }

/* data.page taken as a control line (a computation or a prompt is running), run now on the core's thread: the
   block's event only, as run.stop has no done of its own while another command's is due; a refusal is said
   by its done, the one thing the client must not miss */
void answer_page(xpp::Session &s, const char *line)
{
    const xpp::Place place = j_command_place();
    xpp::Result<std::string> request = std::string(line);
    if (*skip_ws(line) != '{' && !session.silent && !page_active()) request = xpp::command::tokenize(line, place);
    const xpp::Result<std::string> result = request ? xpp::command::run(s, request->c_str(), place, false) : std::unexpected<xpp::Error>(request.error());
    data_update(s);
    if (result) return;
    xpp::log_note_error();
    std::string event = xpp::command::done(request ? request->c_str() : "{}", result, false);
    send_buf(event);
}

constexpr std::string_view PAUSE_COMMAND = "animation.pause";

/* the registry commands that run at once, at any moment, even during a computation: the state, and the player's controls */
constexpr std::array ASYNC_COMMANDS = {"session.get_state", "recording.play", "recording.pause", "recording.step", "recording.set_speed"};
constexpr std::string_view QUIT_COMMAND = "session.quit";
constexpr std::string_view UPDATE_RESTART_COMMAND = "update.restart";
constexpr std::string_view UPDATE_INSTALL_COMMAND = "update.install";
constexpr std::string_view OPEN_MODEL_COMMAND = "session.open_model";

bool is_async_command(const char *line)
{
    const std::string_view name = xpp::command::name(line);
    return std::ranges::find(ASYNC_COMMANDS, name) != ASYNC_COMMANDS.end();
}

/* session.quit's save, as the line gives it (JSON, or server text's `--save VALUE`); nothing when it is left out */
std::optional<bool> quit_save(const char *line)
{
    std::string_view value;
    if (*skip_ws(line) == '{') {
        const char *given = js_find(line, "save");
        if (!given) return std::nullopt;
        value = js_raw(given);
    } else {
        constexpr std::string_view OPTION = "--save";
        const std::string_view text(line);
        const std::size_t at = text.find(OPTION);
        if (at == std::string_view::npos) return std::nullopt;
        value = text.substr(at + OPTION.size());
        value.remove_prefix(std::min(value.find_first_not_of(" \t"), value.size()));
        value = value.substr(0, value.find_first_of(" \t\r\n"));
    }
    bool save = false;
    if (!xpp::parse_bool(value, save)) return std::nullopt;
    return save;
}

/* a session.quit that stops the running job and then asks or saves, as a command of its own (save left out, or true); and an
   update.restart or update.install given its save (the page's answer to the leave question, W689), which does the same */
bool quit_waits(const char *line)
{
    const std::string_view name = xpp::command::name(line);
    if (name == QUIT_COMMAND) return quit_save(line) != false;
    return (name == UPDATE_RESTART_COMMAND || name == UPDATE_INSTALL_COMMAND) && quit_save(line).has_value();
}

/* a session.quit with save false: it ends the session at once */
bool quits_now(const char *line)
{
    return xpp::command::name(line) == QUIT_COMMAND && quit_save(line) == false;
}

/* commands that make sense at any moment, even while a prompt is open (a
   quit that asks or saves is a command of its own, in the registry) */
int handle_async(xpp::Session &s, const char *line)
{
    if (quits_now(line)) {
        /* read by a computation's own checkpoint, the quit ends the command it cancelled: that command
           says where it stopped, as when the computation sees the cancel first and the quit comes after */
        if (xpp::job::computing()) send_stopped();
        quit_command();
    }
    if (is_page(line)) {
        answer_page(s, line);
        return 1;
    }
    return 0;
}

/* What a running computation (xpp::job::computing(): an integration, a
   range, Sing pts, a boundary value problem, an autoX run) takes: the one
   list (docs/protocol.md "Commands during a command"). On the reader
   thread (classify()) and at the computation's checkpoint (j_check_abort,
   for a line queued just before the computation began); it only parses
   the line and logs, allocation-free (short strings).

   - acted on at the computation's next check (Verdict::control): abort and
     quit, the stop keys (Escape, and '/', which ends a range or a shooting
     for good), and what only reads or steers a view: state, data.page with
     from, ani pause/fast/slow/speed;
   - kept for its turn (Verdict::normal): an answer (the computation's own
     questions), every other command of the view kind (W95: data, a zoom,
     a window picked, a menu that only shows) and of the option kind
     (W106: set, values, auto set, a Numerics item's key, whose dialog
     opens then): it runs after the computation's done, in arrival order
     with the rest, so the run in progress never sees an option and each
     line's done comes in the order the client sent it;
   - refused (Verdict::refuse), with one log line: a command of the data
     or computation kind (a key that computes or saves, a file written):
     never run, it gets an error message, state and done when the core
     takes it, after the computation. A client that enables its actions by
     kind, as the page does (W95), never sends one. */
xpp::inbox::Verdict during_run(const char *line)
{
    std::string c, o; /* Whole words: a longer input must not impersonate a known command. */
    get_string(line, "cmd", c);
    if (is_abort(line) || is_page(line) || quits_now(line) || is_async_command(line)) return xpp::inbox::Verdict::control;
    if (c == "answer") return xpp::inbox::Verdict::normal;
    if (is_steering(line)) return xpp::inbox::Verdict::control;
    const char kind = line_kind(line);
    if (kind == XPP_KIND_VIEW || kind == XPP_KIND_CONTROL || kind == XPP_KIND_OPTION) return xpp::inbox::Verdict::normal;
    xpp::log(XPP_LOG_WARN, "refused during a computation: {}{}{}\n", c.empty() ? "(no cmd)" : c.c_str(),
            o.empty() ? "" : " ", o.c_str());
    return xpp::inbox::Verdict::refuse;
}

/* the lines the command loop keeps count against the inbox's bound (xpp_inbox.h) */
void count_deferred()
{
    size_t bytes = 0;
    for (const DeferredLine &d : session.deferred) bytes += d.line.size();
    xpp::inbox::set_kept(session.deferred.size(), bytes);
}

void defer_line(const char *line, bool refused, bool applied, std::optional<xpp::Result<std::string>> taken)
{
    xpp::guard_alloc("keeping a command", [&] { session.deferred.push_back({line, read_line_seq(), refused, applied, std::move(taken)}); });
    count_deferred();
}

namespace {

/* The input classifier (xpp_inbox.h), on the reader thread: it only parses
   the line, touches xpp_job's atomics and logs a refused line.

   abort and quit go to the control queue always, and cancel the running
   job (and any not yet begun that came before them) at once: the
   computation sees xpp::job::cancelled() at its next check without reading
   input. Quit then exits when the engine takes the line.

   While a computation runs, during_run() decides: what it acts on is a
   control line, an answer or a view command waits its turn, a data or
   computation command is refused. Once it is stopping (cancelled by an abort or Escape), a line
   is for after it and is classified as below: a command sent after an
   abort runs normally.

   Otherwise, while a job runs (a command in its prompts, or finishing),
   key, set, state, data.page with from, and ani pause/fast/slow/speed are
   control lines (the animation's Go acts on them between frames: Escape
   or Pause stop it, a set changes a parameter under it); a prompt takes
   control lines first, and the command loop reads both queues in
   arrival order, so a control line no job consumed runs in its turn, as
   an ordinary command. Sent while no job runs they are normal.

   Everything else is normal: a command sent while a job runs, outside a
   computation, waits for it and runs after the job's done. */
/* The inbox's busy hook (xpp_inbox.h), on the pushing thread: the error
   event for a normal line the full queue refused, naming the command (its
   `cmd`, and its `id` when it has one) and carrying it, cut short, as the
   error's source. It touches no core state: the command's place is the
   line itself, not command_place(), which belongs to the core's thread.
   The client sends it again later (docs/protocol.md "Commands during a
   command"). With a reply the caller wants it (HTTP's 503 body), else it
   goes out as any event. */
void busy(const char *line, std::string *reply)
{
    constexpr size_t SOURCE_SHOWN = 200; /* the refused line is echoed cut short, not all of its megabytes */
    std::string c;
    get_string(line, "cmd", c);
    std::string what = xpp::format("{}: {}{} was refused, the server already holds {} waiting commands; send it again later",
                                   xpp::inbox::BUSY, c.empty() ? "a command" : c,
                                   js_find(line, "id") ? xpp::format(" (id {})", get_int(line, "id", 0)) : "",
                                   xpp::inbox::MAX_PENDING_LINES);
    xpp::Place place;
    place.source.assign(line, std::min(std::strlen(line), SOURCE_SHOWN));
    std::string event = error_event(xpp::events::SESSION_MESSAGE, xpp::Error{"command", std::move(what), std::move(place)});
    if (reply) *reply = std::move(event);
    else {
        out_line(event.data(), event.size());
        out_flush();
    }
}

xpp::inbox::Verdict classify(const char *line, unsigned long seq)
{
    std::string c, o; /* Whole words: a longer input must not impersonate a known command. */
    if (!get_string(line, "cmd", c))
        return xpp::job::computing() && !xpp::job::stopping() ? during_run(line) : xpp::inbox::Verdict::normal;
    /* a quit that asks (W59d), or saves (the page asked, W110), stops a
       computation, then runs as a command of its own, in its turn */
    if (quit_waits(line)) {
        /* the computation only: the quit's own line is not cancelled, or a save it makes would end stopped (W796) */
        if (xpp::job::computing() && !xpp::job::stopping()) xpp::job::cancel(seq - 1);
        return xpp::inbox::Verdict::normal;
    }
    if (is_abort(line) || quits_now(line)) {
        xpp::job::cancel(seq);
        return xpp::inbox::Verdict::control;
    }
    if (xpp::job::computing() && !xpp::job::stopping()) return during_run(line);
    if (!xpp::job::running()) return xpp::inbox::Verdict::normal;
    if (c == "set" || is_async_command(line) || is_page(line) || is_parameter_edit(line))
        return xpp::inbox::Verdict::control;
    if (is_steering(line)) return xpp::inbox::Verdict::control;
    return xpp::inbox::Verdict::normal;
}

} // namespace

/* what steers a view while a job runs, acted on at its next check: the animation's Pause, speed, faster and
   slower (a running Go reads them between frames) */
bool is_steering(const char *line)
{
    constexpr std::array<std::string_view, 4> STEERING_COMMANDS = {PAUSE_COMMAND, "animation.set_speed", "animation.faster", "animation.slower"};
    return std::ranges::find(STEERING_COMMANDS, xpp::command::name(line)) != STEERING_COMMANDS.end();
}

void take_setting(xpp::Session &s, const char *line)
{
    const bool parameters = is_parameter_edit(line);
    const bool now = !xpp::job::computed() && (is_cmd(line, "set") || parameters);
    std::optional<xpp::Result<std::string>> taken;
    if (now) {
        if (parameters) taken = xpp::command::run(s, line, j_command_place(), false);
        else apply_set(s, line);
        if (!taken || *taken) record_setting(line);
    }
    defer_line(line, false, now, std::move(taken));
}

/* the registry request a line makes, as JSON: server text is made into it, JSON is the line */
xpp::Result<std::string> request_of(const char *line, const xpp::Place &place)
{
    const bool text = *skip_ws(line) != '{' && !session.silent && !page_active();
    if (text) return xpp::command::tokenize(line, place);
    return std::string(line);
}

/* whether the registry line may give a path argument: --server's own input may (not the page or --silent's script), so may a replayed
   recording and the one line xpp::inbox::push_open pushed for a path the operating system's own dialog gave */
bool paths_allowed(bool played, const char *line)
{
    if (xpp::inbox::take_own_open(line)) return true;
    /* a recording's steps may open the files it holds: the player serves their reads from the recording, never the disk */
    return played || (!session.silent && !page_active());
}

/* a registry command run at once, during a computation (the state, a player control): its session.state and done are sent
   here, the state first, as at the end of every command (W825: a state answer taken during a run was sent without one) */
void run_now(xpp::Session &s, const char *line)
{
    const xpp::Place place = j_command_place();
    const xpp::Result<std::string> request = request_of(line, place);
    const xpp::Result<std::string> result = request ? xpp::command::run(s, request->c_str(), place, false) : std::unexpected(request.error());
    send_state(s);
    std::string event = xpp::command::done(request ? request->c_str() : "{}", result, false);
    send_buf(event);
}

/* a control line taken by a checkpoint: every kind classify() puts there
   is acted on, none dropped. Returns ESC for abort, the code of a key,
   ANI_PAUSE for the animation's Pause, 64 otherwise. An option: take_setting(). */
int control_line(xpp::Session &s, const char *line)
{
    if (handle_async(s, line)) return KEY_NONE;
    if (is_async_command(line)) {
        run_now(s, line);
        return KEY_NONE;
    }
    if (is_abort(line)) return ESC;

    if (line_kind(line) == XPP_KIND_OPTION) {
        take_setting(s, line);
        return KEY_NONE;
    }
    if (is_steering(line)) {
        /* done now; its own `done` comes with the running command's end, as an option's */
        const xpp::Place place = j_command_place();
        const bool text = *skip_ws(line) != '{' && !session.silent && !page_active();
        const xpp::Result<std::string> request = text ? xpp::command::tokenize(line, place) : xpp::Result<std::string>(line);
        const xpp::Result<std::string> result = request ? xpp::command::run(s, request->c_str(), place, false) : std::unexpected(request.error());
        if (request) record_control(request->c_str());
        std::optional<xpp::Result<std::string>> taken;
        if (result) taken = result;
        defer_line(line, false, taken.has_value(), std::move(taken));
        if (xpp::command::name(line) == PAUSE_COMMAND) return ANI_PAUSE;
    }
    return KEY_NONE;
}

namespace {

constexpr std::string_view JOB_STATE_NAMES[] = {"finished", "stopped", "never_started"};

/* `"jobs":[{"key":[0,5],"state":"stopped","point":12},...]`, the autoX run's branch jobs and how each ended (xpp_job.h) */
void buf_jobs(std::string &b, const std::vector<xpp::job::BranchJob> &jobs)
{
    BUF_LIT(b, ",\"jobs\":[");
    for (std::size_t i = 0; i < jobs.size(); ++i) {
        const xpp::job::BranchJob &job = jobs[i];
        buf_format(b, "{}{{\"key\":", i ? "," : "");
        buf_key(b, job.key);
        buf_format(b, ",\"state\":\"{}\"", JOB_STATE_NAMES[static_cast<std::size_t>(job.state)]);
        if (job.state == xpp::job::JobState::stopped) buf_format(b, ",\"point\":{:d}", job.point);
        BUF_LIT(b, "}");
    }
    BUF_LIT(b, "]");
}

} // namespace

/* The jobs of a recorded run's abort, read whole: "" when they are a list a run of branch jobs can make, else why not (the
   step is refused with it, read_step). An absent `jobs` is a single run's stop, which lists none: jobs stays empty. A
   recorder writes the list only when the run made jobs, so an empty one is refused. The bound is what a run can hold
   (autox_recorded_jobs_limit); a key has an element per generation, so it is no longer than that either. */
std::string read_recorded_jobs(const char *at, std::vector<xpp::job::BranchJob> &jobs)
{
    jobs.clear();
    const char *list = js_find(at, "jobs");
    if (!list) return "";
    if (*skip_ws(list) != '[') return "its jobs is not a list";
    const std::size_t limit = xpp::autox_recorded_jobs_limit();
    const char *cursor = list;
    while (const char *e = js_element(cursor)) {
        if (jobs.size() >= limit) return xpp::format("it lists more jobs than a run of branch jobs makes ({} at most)", limit);
        xpp::job::BranchJob job;
        const char *key = js_find(e, "key");
        std::string state;
        if (!key || *skip_ws(key) != '[') return "a job has no key list";
        if (!get_string(e, "state", state)) return "a job has no state";
        const char *k = key;
        while (const char *element = js_element(k)) {
            int value;
            if (job.key.size() >= limit) return "a job's key is longer than the jobs a run makes";
            if (!xpp::parse_int(js_raw(element), value) || value < 0)
                return xpp::format("a job's key holds {}, not a point number", js_raw(element));
            job.key.push_back(value);
        }
        if (job.key.empty()) return "a job has an empty key";
        const auto named = std::find(std::begin(JOB_STATE_NAMES), std::end(JOB_STATE_NAMES), state);
        if (named == std::end(JOB_STATE_NAMES)) return xpp::format("a job's state \"{}\" is not finished, stopped or never_started", state);
        job.state = static_cast<xpp::job::JobState>(named - std::begin(JOB_STATE_NAMES));
        int point = 0;
        const char *raw = js_find(e, "point");
        if (job.state == xpp::job::JobState::stopped && (!raw || !xpp::parse_int(js_raw(raw), point) || point < 1))
            return "a stopped job has no point (a whole number from 1)";
        if (job.state != xpp::job::JobState::stopped && raw) return "a job that did not stop has a point";
        job.point = point;
        jobs.push_back(std::move(job));
    }
    if (jobs.empty()) return "its jobs list is empty";
    return "";
}

/* where the running job was when it was cancelled, from what the
   computation reported last (xpp_job.h): the stopped event's `at`, and a
   recorded step's `abort` (json_record.cpp) */
void buf_stopped_at(std::string &b)
{
    xpp::job::Progress p = xpp::job::progress();
    if (p.what == xpp::job::Reported::rows) {
        /* t is a stored single-precision number: 9 digits read back exactly */
        buf_format(b, "{{\"what\":\"integrate\",\"rows\":{:d},\"t\":", p.rows);
        buf_num(b, p.t, 9);
        BUF_LIT(b, "}");
    } else if (p.what == xpp::job::Reported::point) {
        buf_format(b, "{{\"what\":\"autox\",\"branch\":{:d},\"point\":{:d}", p.branch, p.point);
        if (!p.jobs.empty()) buf_jobs(b, p.jobs);
        BUF_LIT(b, "}");
    } else if (p.what == xpp::job::Reported::frame) {
        buf_format(b, "{{\"what\":\"ani\",\"frame\":{:d}}}", p.frame);
    } else if (p.what == xpp::job::Reported::bytes) {
        buf_format(b, "{{\"what\":\"download\",\"bytes\":{:d},\"size\":{:d}}}", p.bytes, p.size);
    } else {
        BUF_LIT(b, "{\"what\":\"other\"}");
    }
}

bool arm_recorded_stop(const char *at, int key)
{
    std::string what;
    get_string(at, "what", what);
    if (what == "integrate")
        xpp::job::stop_at_rows(static_cast<long>(get_num(at, "rows", -1)));
    else if (what == "autox") {
        std::vector<xpp::job::BranchJob> jobs;
        if (!read_recorded_jobs(at, jobs).empty()) return false; /* read_step refused the step: nothing is armed */
        if (!jobs.empty()) xpp::job::stop_jobs(std::move(jobs));
        else xpp::job::stop_at_point(get_int(at, "branch", -1), get_int(at, "point", -1));
    }
    else if (what == "ani")
        xpp::job::stop_at_frame(get_int(at, "frame", -1));
    else
        return false; /* an interruption of anything else cannot be placed: the job runs on */
    xpp::job::stop_with_key(key);
    return true;
}

namespace {

void j_exit_program(void)
{
    quit_command();
}

void j_void(void) {}

/* the running command's first computation began (xpp_job.h): the client
   disables what it may not do until the command's done */
void send_computing(void)
{
    std::string b = xpp::events::open(xpp::events::JOB_COMPUTING);
    buf_format(b, ",\"job\":{}}}", xpp::job::number());
    send_buf(b);
}

/* the JSON front end's table: assignments, so C++17 needs no designated
   initializers; fields not set stay null, as in the C initializer */
static QuestionPolicy j_question_policy(bool independent)
{
    return answer_policy(session.silent, !independent && (session.generated || player_place().line > 0));
}

XppUi make_json_ui(void)
{
    XppUi u{};
    u.err_msg = j_err_msg;
    u.command_place = j_command_place;
    u.source_line = [](const std::string &file, int line) -> std::string {
        /* through the client's file system, so a replay shows the line of the recording's copy of the file; a model's files
           are held within the session's budget */
        const xpp::Result<std::string> text = session.files.read("source line", file, xpp::zip::archive_bytes_limit);
        return text ? std::string(xpp::nth_line(*text, line)) : std::string();
    };
    u.save_replace = [](bool independent) -> int {
        if (independent && !xpp::ok_or_show(reset_save_decision())) return SAVE_DECLINE;
        record_save_permission();
        const int decision = player_save_replace(session.save_replace);
        return session.silent && !session.generated && decision == SAVE_ASK ? SAVE_REPLACE : decision;
    };
    u.save_decision = record_save_decision;
    u.write_folders = []() { return &client().write_folders; };
    u.save_result = [](std::string_view file, bool saved) {
        std::string b;
        buf_format(b, "{},\"saved\":{},\"file\":", xpp::events::open(xpp::events::SESSION_SAVED), saved ? "true" : "false");
        buf_str(b, std::string(file).c_str());
        BUF_LIT(b, "}");
        send_buf(b);
    };
    u.ping = j_ping;
    u.bottom_msg = j_bottom_msg;
    u.question_policy = j_question_policy;
    u.new_string = j_new_string;
    u.choose = j_choose;
    u.typed_form = j_typed_form;
    u.file_selector = j_file_selector;
    u.check_abort = j_check_abort;
    u.progress_begin = j_progress_begin;
    u.progress = j_progress;
    u.flush = json_flush;
    u.redraw_params = j_state_dirty;
    u.param_box_set = j_state_dirty_is;
    u.redraw_ics = j_state_dirty;
    u.redraw_all = j_redraw_all;
    u.redraw_bcs = j_state_dirty;
    u.redraw_delays = j_state_dirty;
    u.redraw_graph = j_redraw_graph;
    u.graph_settings_changed = j_graph_settings_changed;
    u.redraw_screens = j_redraw_screens;
    u.clear_screens = j_clear_screens;
    u.clear_draw_window = [](xpp::Session &s) { clr_scrn(s); };
    u.reset_graphics = j_reset_graphics;
    u.data_changed = j_data_changed;
    u.rows_stored = j_rows_stored;
    u.step_computed = j_step_computed;
    u.live_state = j_live_state;
    u.data_redraw = j_data_changed;
    u.create_plot_window = j_create_plot_window;
    u.destroy_plot_window = j_destroy_plot_window;
    u.window_selected = j_window_selected;
    u.window_renamed = j_window_renamed;
    u.autox_closed = j_autox_closed;
    u.tool_window_closed = j_tool_window_closed;
    u.redraw_diagram_for_client = auto_redraw_for_client;
    u.lower_plot_window = j_void;
    u.get_draw_size = j_get_draw_size;
    u.blank_draw_window = j_blank_draw_window;
    u.film_clip = j_film_clip;
    u.reset_film = j_reset_film;
    u.movie_play_back = j_movie_play_back;
    u.movie_autox_play = j_movie_autox_play;
    u.movie_save = j_movie_save;
    u.movie_make_anigif = j_movie_make_anigif;
    u.aplot_make = j_aplot_make;
    u.aplot_redraw = j_aplot_redraw;
    u.aplot_reset_axes = j_aplot_redraw;
    u.aplot_draw_one = j_aplot_draw_one;
    u.aplot_gif = j_aplot_gif;
    u.autox_make_window = j_autox_make_window;
    u.autox_refresh = j_autox_refresh;
    u.autox_check_abort = j_autox_check_abort;
    u.autox_grab_event = j_autox_grab_event;
    u.autox_show_hint = j_autox_show_hint;
    u.autox_diagram = j_autox_diagram;
    u.autox_points_held = j_autox_points_held;
    u.autox_jobs = j_autox_jobs;
    u.autox_joined = j_autox_joined;
    u.autox_summary = j_autox_summary;
    u.autox_live_drop = j_autox_live_drop;
    u.new_vcr = j_new_vcr;
    u.ani_show = j_ani_show;
    u.ani_on_the_fly = j_ani_on_the_fly;
    u.ani_slider = j_ani_slider;
    u.ani_go = j_ani_go;
    u.init_txtview = j_void;
    u.show_eq_box = j_show_eq_box;
    u.make_txtview = j_make_txtview;
    u.play_recording = j_play_recording;
    u.recording = j_recording;
    u.save_recording = j_save_recording;
    u.front_end_command = front_end_command;
    u.exit_program = j_exit_program;
    return u;
}

const XppUi json_ui = make_json_ui();

/* the model's folder for a client that cannot reach it (xpp_files.h) */
void file_command(xpp::Session &, const char *line)
{
    std::string o;
    get_string(line, "op", o);
    try {
        /* a replay's put stays where its writes may go (a file of the model folder the command names is no Sink) */
        auto result = xpp::files::command(o, js_find(line, "name"), js_find(line, "data"),
                                          [](std::string_view name) { return session.files.write_allowed(name, true); });
        if (result.error) {
            /* A replayed command belongs to its recording step; name still identifies the requested file. */
            const xpp::Place step = player_place();
            if (!step.file.empty()) result.error->place = step;
            else if (result.error->place.file.empty()) result.error->place = xpp::command_place();
            if (session.silent) {
                xpp::show_error(*result.error);
                return;
            }
            xpp::log_note_error();
        }
        data_emit(file_event(o, result));
    } catch (const std::bad_alloc &) {
        xpp::out_of_memory("in a file command");
    }
}

/* The protocol's commands (docs/protocol.md "Commands"): the one table of
   what handle_line runs and of each command's kind (menus.h XPP_KIND_*,
   W95), which hello sends and during_run() judges by. An entry with an op
   is for lines with that "op"; the entry after it with none for the
   command's other lines. A key's kind is its menu item's (0 here). A step
   is the user's own action, what a recording records and the page keeps as
   the command a missing file runs again (hello.commands' "step"); the rest
   are the client's own requests (state, the data events, the data table's
   paging, the model's folder), the answers and aborts that belong to the
   step they come in, and the recording's and player's own. */
constexpr bool STEP = true, NOT_STEP = false;

struct CommandInfo {
    const char *cmd;
    const char *op;
    char kind;
    bool step;
    void (*run)(xpp::Session &s, const char *line);
};

constexpr char C = XPP_KIND_CONTROL, V = XPP_KIND_VIEW, S = XPP_KIND_OPTION, D = XPP_KIND_DATA;

const CommandInfo commands[] = {
    {"answer", nullptr, C, NOT_STEP,
     [](xpp::Session &, const char *line) {
         /* Reaching the main dispatch means no ask was pending. */
         if (session.generated) silent_fail("answers a question that was never asked", line, NULL);
         else if (!player_place().file.empty()) j_command_error("play", "Answers a question that was never asked");
     }},
    {"file", "put", D, NOT_STEP, file_command},
    {"file", nullptr, V, NOT_STEP, file_command}, /* list, get */
    {"set", nullptr, S, STEP, apply_set},
};

/* the table's entry for `line`, NULL for an unknown command; allocation-free */
const CommandInfo *command_of(const char *line)
{
    std::string c, o; /* at most 15 bytes */
    if (!get_string(line, "cmd", c)) return nullptr;
    get_string(line, "op", o);
    for (const CommandInfo &e : commands)
        if (c == e.cmd && (!e.op || o == e.op)) return &e;
    return nullptr;
}

/* hello's "commands": the table, a key's kind left to its menu */
/* hello's "point_types": each point type's name, label and mark, the one table of core/autox_codes.h (Pending is run-time only) */
void buf_point_types(std::string &b)
{
    BUF_LIT(b, ",\"point_types\":[");
    bool first = true;
    for (const xpp::AutoxPointName &p : xpp::autox_point_names) {
        if (p.kind == xpp::AutoxPointKind::Pending) continue;
        buf_format(b, "{}{{\"name\":", first ? "" : ",");
        buf_str(b, p.name);
        BUF_LIT(b, ",\"label\":");
        buf_str(b, p.label);
        BUF_LIT(b, ",\"mark\":");
        buf_str(b, p.mark);
        BUF_LIT(b, "}");
        first = false;
    }
    BUF_LIT(b, "]");
}

/* hello's "file_formats": every format's name as written, the data formats then the picture formats: a choice that is a
   format is labelled by its name, lowercase (csv, csv.gz, pdf), so the page shows what a file or a command says */
void buf_file_formats(std::string &b)
{
    std::vector<std::string> names;
    for (const xpp::DataFormat &f : xpp::data_formats()) names.emplace_back(f.id);
    for (int i = 0; i < xpp::n_image_formats; ++i) names.emplace_back(xpp::image_formats[i].extension);
    BUF_LIT(b, ",\"file_formats\":");
    buf_str_array(b, names);
}

void buf_commands(std::string &b)
{
    BUF_LIT(b, ",\"commands\":[");
    bool first = true;
    for (const CommandInfo &e : commands) {
        if (!first) BUF_LIT(b, ",");
        first = false;
        BUF_LIT(b, "{\"cmd\":");
        buf_str(b, e.cmd);
        if (e.op) {
            BUF_LIT(b, ",\"op\":");
            buf_str(b, e.op);
        }
        /* a key's kind is its menu item's: "" here */
        if (e.kind) buf_format(b, ",\"kind\":\"{}\"", e.kind);
        else BUF_LIT(b, ",\"kind\":\"\"");
        buf_format(b, ",\"step\":{}}}", e.step);
    }
    xpp::command::append_commands(b);
    BUF_LIT(b, "]");
}

} // namespace

bool line_is_step(const char *line)
{
    const CommandInfo *e = command_of(line);
    return xpp::command::is_step(line) || (e && e->step);
}

char line_kind(const char *line)
{
    if (const char kind = xpp::command::kind(line)) return kind;
    const CommandInfo *e = command_of(line);
    if (!e) return 0;
    if (e->kind) return e->kind;
    return XPP_KIND_COMPUTE; /* Raw keys are resolved when executed; the page sends registry commands. */
}

xpp::Result<> reset_save_decision()
{
    session.save_replace = SAVE_ASK;
    return read_save_replace(session.reading.source.c_str(), session.save_replace);
}

namespace {

/* the commands a session with no model runs (the start screen, W232):
   Open model (the registry's session.open_model, or File > Open model's
   key), leaving, answering Open model's questions, the user's settings
   (the keymap) and what the page asks for before a model is there (the
   event subscriptions, help, the stop). Every other command needs a model
   and says so. */
bool runs_without_model(const char *line)
{
    const std::string_view name = xpp::command::name(line);
    if (name == xpp::command::HELP_COMMAND || name == OPEN_MODEL_COMMAND || name == QUIT_COMMAND || name.starts_with("keymap.")
        || name.starts_with("events.") || name.starts_with("update.") || is_abort(line)) /* W622: the check at opening runs on the start screen too */
        return true;
    if (is_cmd(line, "answer")) return true;
    /* the user's own settings (the page's theme, panels): the row says it runs with no model; its handler refuses the model's part */
    const xpp::command::Command *row = xpp::command::find(name);
    return row && row->without_model;
}

/* a line that names no registry command: the protocol's own `set`, `file` and `answer`, or a line that is no command at
   all. Whatever it could not do is its result's error, which its `done` carries as a registry command's does. */
xpp::Result<std::string> run_protocol_command(xpp::Session &s, const char *line, bool applied, bool refused)
{
    const xpp::Place place = j_command_place();
    const xpp::Result<> permission = reset_save_decision();
    std::string input_error;
    const char *wrong_at = nullptr;
    const char *wrong = js_problem(line, wrong_at);
    std::string cmd;
    get_string(line, "cmd", cmd);
    const std::string what = cmd.empty() ? std::string("command") : cmd;
    try {
        const ArgumentCheck check;
        if (wrong) return xpp::fail("command", xpp::format("the command line {} (at character {})", wrong, wrong_at - line + 1), place);
        if (get_string(line, "input_error", input_error)) return xpp::fail("input", input_error, place);
        if (!permission) return std::unexpected(permission.error());
        if (applied) return std::string("{}");
        if (refused) return xpp::fail("command", xpp::format("{}: {} was refused", xpp::job::REFUSED_WHILE_COMPUTING, cmd), place);
        if (!s.model().loaded() && !runs_without_model(line)) return xpp::fail("command", xpp::command::NO_MODEL_OPEN, place);
        if (handle_async(s, line)) return std::string("{}");
        const CommandInfo *e = command_of(line);
        if (!e) return xpp::fail("command", xpp::format("Unknown command {}", cmd), place);
        record_begin(line);
        e->run(s, line);
        /* an evaluation's failure no caller took (W387: user functions
           nested too deep in the flow, a plot, a formula) is shown once,
           and the next command starts clean */
        if (s.parser.step_error) xpp::show_error(xpp::take_step_error(s).error());
        return std::string("{}");
    } catch (const BadArgument &bad) {
        return xpp::fail(what, xpp::format("{}: {} must be {}, not {}", what,
                                           bad.key.empty() ? std::string("an element") : xpp::format("argument \"{}\"", bad.key), bad.expected, bad.given), place);
    }
}

/* one command, run as a job (xpp_job.h) numbered by its line's sequence
   number: an abort cancels it from the reader thread. A line refused
   during a computation (during_run) only says so, and ends as any does;
   a set applied already, under a job that computed nothing
   (control_line), only ends. The Session the command ended in: the one
   it ran in, or the model's it loaded in that one's place. */
xpp::Session &handle_line(const char *line, unsigned long seq, bool refused, bool applied = false,
                          const xpp::Result<std::string> *taken = nullptr)
{
    xpp::job::begin(seq);
    const bool played = player_begin(line);
    /* A live command is a one-line source; recordings retain their step's
       own Place through player_place. This also locates bad save names. */
    session.reading=xpp::Place{"command",1,0,line};
    /* the session this command runs in, the client's in the session list
       (session.h): chosen here, once, and passed down (W47d); only a model
       loaded in its place below replaces it */
    xpp::Session *s = &xpp::client_session();
    const bool text = *skip_ws(line) != '{' && !session.silent && !page_active();
    const bool registered=text || !xpp::command::name(line).empty();
    xpp::Result<std::string> request=std::string(line),result=std::string{};
    if (registered) {
        const xpp::Place place=j_command_place();
        request=request_of(line,place);
        if(request && applied && taken) {
            /* done when it was taken (take_setting): it only ends here, with the result it had */
            result=*taken;
        } else if(request) {
            record_begin(request->c_str());
            const auto permission=reset_save_decision();
            /* --silent's own commands replace the output files they write, as its key lines' "replace":1 said */
            if(session.generated)session.save_replace=SAVE_REPLACE;
            if(refused)result=xpp::fail("command",xpp::format("{}: {} was refused",xpp::job::REFUSED_WHILE_COMPUTING,xpp::command::name(request->c_str())),place);
            else result=!permission?std::unexpected<xpp::Error>(permission.error()):!s->model().loaded() && !runs_without_model(request->c_str()) ?
                xpp::fail("command",xpp::command::NO_MODEL_OPEN,place) : xpp::command::run(*s,request->c_str(),place,paths_allowed(played,line));
        } else result=std::unexpected<xpp::Error>(request.error());
        if(!result) {
            if(session.silent)xpp::log(XPP_LOG_ERROR,"{}\n",result.error().text());
            else xpp::log_note_error();
        }
    } else {
        result = run_protocol_command(*s, line, applied, refused);
        if (!result) {
            if (session.silent) xpp::log(XPP_LOG_ERROR, "{}\n", result.error().text());
            else xpp::log_note_error();
        }
    }
    /* File > Open model or Reload asked for another model: loaded now,
       when nothing of this one's Session is in use any more */
    if (std::optional<xpp::ModelRequest> req = xpp::take_model_request(*s)) {
        /* Every recorded model switch keeps silent outputs in the launch folder. */
        if (session.silent && !session.generated) req->dir = session.output_folder;
        xpp::Session *before = s;
        const xpp::Result<xpp::Session *> switched = switch_model(*s, *req);
        if (switched) s = *switched;
        player_model_switched(s != before);
        /* a model that does not load is the command's error (a registry command's done carries it), shown once; the registry command that
           opened one answers for it */
        if (!switched) {
            if (result) result = std::unexpected(switched.error());
            else xpp::show_error(switched.error());
            if (!result) {
                if (session.silent) xpp::log(XPP_LOG_ERROR, "{}\n", result.error().text());
                else xpp::log_note_error();
            }
        } else if (result && xpp::command::name(request->c_str()) == OPEN_MODEL_COMMAND) result = xpp::command::opened_model_result(*s);
    }
    const bool stopped=xpp::job::cancelled();
    if (!s->model().loaded()) {
        /* still the start screen (a cancelled Open model): nothing of a model to send */
        json_flush();
        xpp::job::end();
        std::string event=xpp::command::done(request?request->c_str():"{}",result,stopped,xpp::job::number());
        send_buf(event);
        return *s;
    }
    aplot_update(*s);
    data_update(*s);
    plot_data_update(*s);
    phase_data_update(*s);
    marks_data_update(*s);
    ani_data_update(*s);
    diag_flush(*s, 1);
    autox_data_update(*s, 1);
    autox_view_update(*s);
    xpp::split_upkeep(*s);
    session.windows.update(*s);
    autox_settings_update(*s);
    autox_script_update(*s);
    session.numerics.update(*s);
    json_flush();
    /* a cancelled job says where it stopped; a replayed one must have
       stopped where the recorded session did */
    if (xpp::job::cancelled()) send_stopped();
    if (xpp::job::stop_armed()) player_stop_missed();
    record_end(*s, xpp::job::cancelled(), registered && !result && !xpp::job::computed());
    player_step_end();
    /* the command is finished; the client may send the next one */
    xpp::job::end();
    send_state(*s);
    std::string event=xpp::command::done(request?request->c_str():"{}",result,stopped,xpp::job::number());
    send_buf(event);
    /* Make the next command of a silent model's internal list. */
    if (session.generated) xpp::inbox::generated_advance();
    return *s;
}

} // namespace

} // namespace xpp::json

/* ---- ui_json.h ---- */

namespace xpp {

using namespace json;

xpp::Session &json_ui_handle(const char *line) { return handle_line(line, 0, false); }

void json_ui_loop(void)
{
    DeferredLine next;
    for (;;) {
        /* what the last command's prompts or computation kept for after
           it comes first (defer_line), then the input in arrival order;
           a copy: the command's own prompts read further lines */
        if (!session.deferred.empty()) {
            next = std::move(session.deferred.front());
            session.deferred.pop_front();
            count_deferred();
        } else {
            /* a recording playing acts when its time comes (json_player.cpp) */
            char *line = read_line(xpp::inbox::From::arrival, player_wait_ms());
            if (!line) {
                player_fire();
                continue;
            }
            xpp::guard_alloc("taking a command", [&] { next.line = line; });
            next.seq = read_line_seq();
            next.refused = read_line_refused();
            next.applied = false;
            next.taken.reset();
        }
        /* an abort did its work when it arrived (classify()): it is no
           command of its own, and gets no state or done; in a script,
           where nothing ran for it to stop, the next line follows */
        if (!is_abort(next.line.c_str()))
            handle_line(next.line.c_str(), next.seq, next.refused, next.applied, next.taken ? &*next.taken : nullptr);
        else if (session.generated) xpp::inbox::generated_advance();
    }
}

namespace {

/* the front end: the XppUi table, the data modules' output, the input
   classifier, and the protocol on stdio unless silent (--silent: its
   events go nowhere, and what the core says goes to the log, as with no
   interface at all: xpp_ui.cpp's headless messages) */
void install(bool silent)
{
    if (!silent && !page_active()) { /* browser mode has taken stdout and stderr */
        open_protocol_stdout();
        if (!start_stdin()) {
            xpp::log(XPP_LOG_ERROR, "xppautX: cannot start the input thread\n");
            exit(1);
        }
    }
    session.plot.emit_line = data_emit;
    session.phase.emit_line = data_emit;
    session.marks.emit_line = data_emit;
    session.ani.emit_line = data_emit;
    session.autoxinfo.init(data_emit);
    session.autoxoptions.init(data_emit);
    session.autoxview.init(data_emit);
    session.autoxscript.init(data_emit);
    session.windows.init(data_emit);
    session.numerics.init(data_emit);
    xpp::inbox::set_hooks(classify, busy);
    xpp::job::set_compute_hook(send_computing);
    XppUi ui = json_ui;
    if (silent) {
        /* NULL keeps the headless entry (set_ui) */
        ui.err_msg = nullptr;
    }
    set_ui(&ui);
}

} // namespace

FileSystem &json_ui_files(FileSystem &disk)
{
    json::session.files.wrap(disk);
    return json::session.files;
}

void json_ui_install(HelloInfo hello, bool silent)
{
    session.hello = std::move(hello);
    session.silent = silent;
    if (silent) session.output_folder = xpp::files::working_dir();
    install(silent);
}

int json_ui_silent(FileSystem &fs, const ModelLoader &loader, CommandLine cl, const settings::Read *read_settings, HelloInfo hello)
{
    session.hello = std::move(hello);
    /* the model loads as with no interface at all: a model that does not
       load exits 1, its reason logged */
    const xpp::Loaded loaded = loader.load(fs, std::move(cl), 1, nullptr, {}, read_settings);
    if (!loaded) exit(1);
    xpp::Session &s = **loaded;
    loader.batch_start(s);
    session.generated = true;
    session.silent = true;
    xpp::inbox::start_generated(silent_script(s));
    install(true);
    xpp::inbox::generated_advance(); /* its first line */
    json_ui_loop(); /* exits when the script ends */
    return 0;
}

void json_ui_start_screen()
{
    program.interactive = 1;
    send_hello(client());
    json_flush();
    /* nothing is asked: the user opens a model when they choose (maintainer, 2026-11-09) */
}

void json_ui_load_error(const xpp::Error &e)
{
    /* a script whose model does not load fails, as an error message does */
    xpp::json::send_error(xpp::events::SESSION_ERROR, e);
}

} // namespace xpp

namespace xpp::json {

/* the first events a client sees, and again for a model loaded in place
   of the one before (json_model.cpp) */
void send_hello(xpp::Session &s)
{
    const xpp::Model &m = s.model();
    std::string b;
    int i;
    const std::string file = xpp::model_title(m);
    const std::string title_text =
        !m.loaded() ? std::string("xppautX")
        : file.size() < 60
            ? xpp::format("XPP Ver {:g}.{:g} >> {}", program.version_major, program.version_minor, file)
            : xpp::format("XPP Version {:g}.{:g}", program.version_major, program.version_minor);
    const char *title = title_text.c_str();
    b += xpp::events::open(xpp::events::HELLO);
    BUF_LIT(b, ",\"protocol\":" JSON_UI_STR(XPP_FORMAT_VERSION) ",\"features\":");
    {
        std::vector<std::string> features(xpp::events::STREAMS.begin(), xpp::events::STREAMS.end());
        buf_str_array(b, features);
    }
    BUF_LIT(b, ",\"title\":");
    buf_str(b, title);
    BUF_LIT(b, ",\"file\":");
    buf_str(b, m.this_file);
    buf_format(b, ",\"steady\":{{\"max_decimals\":{},\"default_decimals\":{},\"default_hold\":{}}}",
        xpp::MAX_STEADY_DECIMALS,xpp::DEFAULT_STEADY_DECIMALS,xpp::DEFAULT_STEADY_HOLD);
    buf_format(b, ",\"continue\":{{\"grid_tolerance\":{}}}", xpp::CONTINUE_GRID_TOLERANCE);
    buf_format(b, ",\"state_inspection\":{{\"tail_intervals\":{}}}", STATE_TAIL_INTERVALS);
    BUF_LIT(b, ",\"output_stem\":");
    buf_str(b, xpp::files::output_stem(m.this_file));
    BUF_LIT(b, ",\"output_names\":{");
    /* the defaults of the save buttons (csv, curves) and of every File > Export > Several… format (`<command>.<format>`): each extension
       is its owner's (the data format's, the language's, the picture and movie formats' in xpp_path.h, the info command's own wild); a second
       kind with the same extension takes its own `what`, so no two names meet */
    struct DefaultName { std::string key, ext, what; };
    std::vector<DefaultName> names = {{"csv", ".csv", ""}, {"curves", ".csv", "curves"}};
    if (const xpp::command::Command *info = xpp::command::find("session.export_info")) names.push_back({"session.export_info", std::string(info->file_wild).substr(1), ""});
    for (const xpp::DataFormat &format : xpp::data_formats()) names.push_back({"data.export." + std::string(format.id), format.extension, ""});
    for (const std::string_view language : xpp::language_names)
        names.push_back({"model.export." + std::string(language), std::string(xpp::language_named(language)->extension), language == "python" ? "" : std::string(language)});
    for (const std::string_view format : xpp::picture_format_names) names.push_back({"plot.export." + std::string(format), "." + std::string(format), ""});
    names.push_back({"array_plot.export.pdf", ".pdf", "array"});
    names.push_back({"array_plot.export.gif", std::string(xpp::GIF_EXTENSION), "array"});
    names.push_back({"animation.export.animated_gif", std::string(xpp::GIF_EXTENSION), "animation"});
    names.push_back({"animation.export.frames", std::string(xpp::PPM_EXTENSION), "animation-frames"});
    names.push_back({"kinescope.export.animated_gif", std::string(xpp::GIF_EXTENSION), "kinescope"});
    names.push_back({"kinescope.export.frames", std::string(xpp::GIF_EXTENSION), "kinescope-frames"});
    for (const DefaultName &name : names) {
        if (&name != &names.front()) BUF_LIT(b, ",");
        buf_str(b, name.key); BUF_LIT(b, ":");
        buf_str(b, xpp::files::output_name(m.this_file, name.ext, name.what));
    }
    BUF_LIT(b,"}");
    BUF_LIT(b, ",\"about\":");
    BUF_LIT(b, "[");
    bool first_line = true;
    for (const AboutLine &line : session.hello.about) {
        if (!first_line) BUF_LIT(b, ",");
        first_line = false;
        BUF_LIT(b, "[");
        for (std::size_t k = 0; k < line.parts.size(); ++k) {
            if (k) BUF_LIT(b, ",");
            BUF_LIT(b, "{\"text\":");
            buf_str(b, line.parts[k].text);
            if (!line.parts[k].url.empty()) {
                BUF_LIT(b, ",\"url\":");
                buf_str(b, line.parts[k].url);
            }
            BUF_LIT(b, "}");
        }
        BUF_LIT(b, "]");
    }
    BUF_LIT(b, "]");
    /* how a newer release is installed over this program, and which release file fits (xpp_install.h) */
    const UpdateHow update = session.hello.update();
    BUF_LIT(b, ",\"update\":{\"install\":");
    buf_str(b, update.install);
    BUF_LIT(b, ",\"asset_suffix\":");
    buf_str(b, update.asset_suffix);
    BUF_LIT(b, ",\"why\":");
    buf_str(b, update.why);
    BUF_LIT(b, "}");
    /* File > Quit's question, as the core asks it (model_switch.h): the
       page asks the same itself while a computation runs (W110) */
    BUF_LIT(b, ",\"quit\":{");
    buf_leave_question(b, xpp::Leave::quit);
    BUF_LIT(b, ",\"restart\":{");
    buf_leave_question(b, xpp::Leave::restart);
    BUF_LIT(b, "},\"install\":{");
    buf_leave_question(b, xpp::Leave::install);
    BUF_LIT(b, "},\"choices\":[");
    buf_str(b, xpp::LEAVE_SAVE);
    BUF_LIT(b, ",");
    buf_str(b, xpp::LEAVE_DONT_SAVE);
    BUF_LIT(b, "],\"keys\":");
    buf_str(b, xpp::LEAVE_KEYS);
    BUF_LIT(b, "}");
    BUF_LIT(b, ",\"keymap\":");
    const std::string keymap = hello_keymap(m);
    buf_add(b, keymap.data(), keymap.size());
    BUF_LIT(b, ",\"settings\":");
    const std::string settings_json = hello_settings(m);
    buf_add(b, settings_json.data(), settings_json.size());
    /* a session with no model: what the start screen shows (xpp_recent.h) */
    if (!m.loaded()) {
        BUF_LIT(b, ",\"start\":");
        const std::string start = session.hello.start();
        buf_add(b, start.data(), start.size());
    }
    /* the limits the page keeps to and the windows' numbers in `window`
       events (plot windows are 1 to plots) */
    buf_format(b, ",\"limits\":{{\"upload\":{},\"data_rows\":{},\"data_cols\":{}}}", XPP_FILES_CAP,
               DATA_MAX_ROWS, DATA_MAX_COLS);
    BUF_LIT(b, ",\"upload_error\":");
    buf_str(b, xpp::files::status_text(XPP_FILES_TOO_LARGE));
    buf_format(b, ",\"player_speed\":{{\"min\":{},\"max\":{}}}", recx::player_speed_min, recx::player_speed_max);
    buf_format(b, ",\"text\":{{\"max_length\":{},\"size_max\":{},\"default_size\":{}}}", xpp::LABEL_TEXT_MAX, xpp::LABEL_SIZE_MAX,
               xpp::LABEL_SIZE_DEFAULT);
    BUF_LIT(b, ",\"text_styles\":");
    buf_str_array(b, xpp::text_style_names.data(), static_cast<int>(xpp::text_style_names.size()));
    BUF_LIT(b, ",\"colormaps\":");
    {
        std::vector<std::string> names(xpp::colormap_names.begin(), xpp::colormap_names.end());
        buf_str_array(b, names);
    }
    const std::string line_styles = xpp::line_styles_json();
    const std::string glyphs = xpp::annotation_glyphs_json();
    BUF_LIT(b, ",\"annotation_glyphs\":");
    buf_add(b, glyphs.data(), glyphs.size());
    BUF_LIT(b, ",\"line_styles\":");
    buf_add(b, line_styles.data(), line_styles.size());
    BUF_LIT(b,",\"window_names\":{\"main\":");buf_str(b,s.plot_windows->graph[0].name);
    BUF_LIT(b,",\"autox\":");buf_str(b,xpp::window_name(s,WIN_AUTOX));
    BUF_LIT(b,",\"ani\":");buf_str(b,xpp::window_name(s,WIN_ANI));
    BUF_LIT(b,",\"aplot\":");buf_str(b,xpp::window_name(s,WIN_APLOT));BUF_LIT(b,",\"data\":");buf_str(b,std::string(xpp::DATA_WINDOW));BUF_LIT(b,"}");
    BUF_LIT(b, ",\"options\":");
    const xpp::Session fresh(s.model()); /* the defaults the panels show are a fresh session's */
    b += xpp::options_table_json(fresh);
    BUF_LIT(b, ",\"model_features\":");
    b += xpp::model_features_json(s.model(), s.tables);
    buf_commands(b);
    buf_point_types(b);
    buf_file_formats(b);
    BUF_LIT(b, ",\"menu_separator\":");
    buf_str(b, std::string(xpp::command::MENU_SEPARATOR));
    BUF_LIT(b, ",\"autox_run\":");
    b += xpp::autox_run_table_json();
    /* The names accepted by a registry model_name of NameSet::any. */
    std::vector<std::string> model_names;
    model_names.reserve(m.record->names.size());
    for (const auto &[key, name] : m.record->names) model_names.push_back(name.written);
    std::ranges::sort(model_names);
    BUF_LIT(b, ",\"model_names\":[");
    for (std::size_t index = 0; index < model_names.size(); ++index) {
        if (index) BUF_LIT(b, ",");
        buf_str(b, model_names[index]);
    }
    BUF_LIT(b, "]");
    /* the lists a form field *n picks from */
    BUF_LIT(b, ",\"lists\":[[\"T\"");
    for (i = 0; i < m.neq; i++) {
        BUF_LIT(b, ",");
        buf_str(b, m.uvar_names[i]);
    }
    BUF_LIT(b, "],[");
    for (i = 0; i < m.node + m.nmarkov; i++) {
        if (i) BUF_LIT(b, ",");
        buf_str(b, m.uvar_names[i]);
    }
    BUF_LIT(b, "],[");
    for (i = 0; i < m.nupar; i++) {
        if (i) BUF_LIT(b, ",");
        buf_str(b, m.upar_names[i]);
    }
    BUF_LIT(b, "],[");
    for (i = 0; i < m.node + m.nmarkov + m.nupar; i++) {
        if (i) BUF_LIT(b, ",");
        buf_str(b, i < m.node + m.nmarkov ? m.uvar_names[i] : m.upar_names[i - m.node - m.nmarkov]);
    }
    BUF_LIT(b, "],[\"2 Box\",\"3 Diamond\",\"4 Triangle\",\"5 Plus\",\"6 X\",\"7 Circle\"],[");
    for (const xpp::SolverInfo &solver : xpp::solvers()) {
        if (solver.id) BUF_LIT(b, ",");
        buf_str(b, xpp::format("{} {}", static_cast<int>(solver.id), solver.name).c_str());
    }
    BUF_LIT(b, "]]");
    /* the model's buttons, a label and the command each runs (button.run, by index) */
    BUF_LIT(b, ",\"userbuttons\":[");
    for (const xpp::UserButton &button : s.user_buttons) {
        if (&button != s.user_buttons.data()) BUF_LIT(b, ",");
        BUF_LIT(b, "{\"label\":");
        buf_str(b, button.label);
        BUF_LIT(b, ",\"command\":");
        buf_str(b, button.command);
        /* what the button sends when the command has arguments (the page runs it as a menu item does), else the page opens the command's form */
        if (const xpp::Result<xpp::command::CommandValue> value = xpp::command::read_value(button.command, xpp::Place{}); value && value->has_arguments) {
            BUF_LIT(b, ",\"run\":");
            b.append(value->run);
        }
        BUF_LIT(b, "}");
    }
    /* the model file's values, what `default` restores, in state's order */
    BUF_LIT(b, "],\"defaults\":{\"pars\":[");
    for (i = 0; i < m.nupar; i++) {
        if (i) BUF_LIT(b, ",");
        buf_num(b, m.default_val[i], 16);
    }
    BUF_LIT(b, "],\"ics\":[");
    for (i = 0; i < m.node + m.nmarkov; i++) {
        if (i) BUF_LIT(b, ",");
        buf_num(b, m.default_ic[i], 16);
    }
    BUF_LIT(b, "]}}");
    send_buf(b);
    /* the start screen has no plot window and no state */
    if (m.loaded()) {
        send_main_window(s,title);
        send_state(s);
    }
}

} // namespace xpp::json
