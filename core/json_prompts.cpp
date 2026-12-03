#include "mykeydef.h"
/* Prompts: every question the core asks the client (a menu, a string box,
   a form, a file name, a mouse pick, a drag, ...) is an "ask" event with an
   id; the core blocks until the matching {"cmd":"answer","id":N,...}
   arrives (docs/protocol.md). Also the messages, and what a long
   computation does between steps (Esc, progress). */
#include "ui_json_internal.h"
#include "many_pops.h"
#include "xpp_inbox.h"
#include "xpp_job.h"
#include "menus.h"
#include "graphics.h"
#include "autox_nox.h"
#include "xpp_files.h"
#include "json_error.h"
#include "autox_data.h"
#include "autox_options.h"
#include "session.h"
#include "autox_state.h"
#include "json_reader.h"
#include "command_category.h"
#include "event_registry.h"
#include "struct.h"
#include "xpp_error.h"
#include "xpp_io.h"
#include "xpp_log.h"
#include "xpp_mem.h"
#include "xpp_types.h"
#include "xpp_ui.h"
#include <array>
#include <stdio.h>
#include <string.h>
#include <math.h>
#include <cmath>
#include <cstddef>
#include <cstdint>
#include <map>
#include <memory>
#include <optional>
#include <span>
#include <string>
#include <string_view>
#include <utility>
#include <vector>

/* the core's own globals and functions that have no header of their own */
namespace xpp::json {

namespace {


constexpr size_t SCRIPT_ASK_MAX = 399;

} // namespace

/* b holds {"ev":"ask","id":N,"kind":... without the closing brace; send
   it and wait for the answer, which is left in answer[]. Returns 1 when the
   answer says ok (or has no ok member), 0 when cancelled. */
int ask_wait(std::string &b, int id)
{
    xpp::Session &s = client(); /* core code asks with no Session: the client's */
    BUF_LIT(b, "}");
    diag_flush(s, 1);
    autox_data_update(s, 1);
    autox_settings_update(s);
    json_flush();
    if (session.generated) {
        xpp::guard_alloc("asking", [&] { session.ask.script.assign(b, 0, SCRIPT_ASK_MAX); });
    }
    send_buf(b);
    if (session.silent && !session.ask.user) {
        j_command_error("play", "This command requires an image from the interface");
        quit_session();
    }
    /* The internal list advances at an ask; the recording player gives
       its own answer when its time comes (json_player.cpp). */
    if (session.generated) xpp::inbox::generated_advance();
    else if (session.ask.user) player_asked(session.ask.kind);
    for (;;) {
        char *line = read_line(xpp::inbox::From::any, player_wait_ms());
        int lid;
        if (!line) {
            player_fire();
            continue;
        }
        if (handle_async(s, line)) {
            flush_pending();
            out_flush();
            continue;
        }
        /* the window's Quit or close box (W59d), or the page's Save
           session (W110): this question is cancelled, and the quit runs
           once the command is done */
        if (quit_waits(line)) {
            defer_line(line, false);
            if (session.ask.user) record_answer(session.ask.kind, "{}", false);
            return 0;
        }
        /* an id-less answer answers whichever ask is pending: a script
           cannot know the id handed out at run time (docs/protocol.md) */
        lid = get_int(line, "id", -1);
        if (is_cmd(line, "answer") && (lid == -1 || lid == id)) {
            xpp::guard_alloc("taking an answer", [&] { session.ask.answer = line; });
            /* an Abort sent before this answer no longer stops the command */
            if (session.ask.user) xpp::job::resume(read_line_seq());
            const char *ok = js_find(session.ask.answer.c_str(), "ok");
            const bool answered = ok == NULL || get_num(session.ask.answer.c_str(), "ok", 0) != 0;
            /* the user's answer is part of the step a recording is taking
               (a pixels ask is the client's to answer: no step's) */
            if (session.ask.user) record_answer(session.ask.kind, session.ask.answer.c_str(), answered);
            return answered;
        }
        /* for a script this line was supposed to answer this ask, and
           nothing after it can line up */
        if (session.generated) silent_fail("does not answer the open question", line, session.ask.script.c_str());
        /* an option (W106): at once before the command computes, else
           after it (take_setting) */
        if (!session.generated && line_kind(line) == XPP_KIND_OPTION) {
            take_setting(s, line);
            continue;
        }
        /* anything else was sent before the client saw the question (a
           click right behind the command that asks): kept for after the
           command, never lost (W95) */
        defer_line(line, read_line_refused());
    }
}

int ask_begin(std::string &b, const char *kind)
{
    b.clear();
    session.ask.id++;
    session.ask.user = strcmp(kind, "pixels") != 0;
    session.ask.kind = kind;
    buf_format(b, "{},\"job\":{},\"id\":{:d},\"kind\":\"{}\"", xpp::events::open(xpp::events::ASK), xpp::job::number(), session.ask.id, kind);
    return session.ask.id;
}

void send_error(std::string_view ev, const xpp::Error &e)
{
    if (session.silent) {
        xpp::log(XPP_LOG_ERROR, "{}\n", e.text());
        return;
    }
    /* Every error affects the process result, whatever UI is installed. */
    xpp::log_note_error();
    data_emit(error_event(ev, e));
}

void j_err_msg(const xpp::Error &e) { send_error(xpp::events::SESSION_MESSAGE, e); }

xpp::Place j_command_place(void)
{
    xpp::Place place = player_place();
    return place.file.empty() ? session.reading : place;
}

void j_command_error(std::string_view command, std::string what)
{
    j_err_msg(xpp::Error{std::string(command), std::move(what), j_command_place()});
}

void j_ping(void) { send_simple(xpp::events::SESSION_PING); }

void j_bottom_msg(int, std::string_view msg, std::string_view chapter, std::string_view anchor)
{
    std::string b;
    b += xpp::events::open(xpp::events::SESSION_MESSAGE);
    BUF_LIT(b, ",\"bottom\":");
    buf_str(b, msg);
    if (!chapter.empty()) {
        BUF_LIT(b, ",\"help\":{\"chapter\":");
        buf_str(b, chapter);
        BUF_LIT(b, ",\"anchor\":");
        buf_str(b, anchor);
        BUF_LIT(b, "}");
    }
    BUF_LIT(b, "}");
    send_buf(b);
}

namespace {

/* a field's kind as the protocol names it (docs/protocol.md "Asks", `kinds`) */
void buf_kind(std::string &b, int kind)
{
    static constexpr std::array<const char *, 8> names = {"text", "integer", "number", "file", "boolean", "choice", "real", "color"};
    if (kind >= XPP_FIELD_NAME) buf_format(b, "\"name:{:d}\"", kind - XPP_FIELD_NAME);
    else buf_str(b, kind > 0 && kind < static_cast<int>(names.size()) ? names[kind] : "text");
}

/* `kinds`, one per field: kinds[i], or `all` for each when kinds is NULL */
void buf_kinds(std::string &b, const int *kinds, int all, int n)
{
    BUF_LIT(b, ",\"kinds\":[");
    for (int i = 0; i < n; i++) {
        if (i) BUF_LIT(b, ",");
        buf_kind(b, kinds ? kinds[i] : all);
    }
    BUF_LIT(b, "]");
}

} // namespace

int j_dialog(std::string_view title, std::string_view name, std::string &value, std::string_view ok,
             std::string_view cancel, int kind)
{
    std::string b;
    int id = ask_begin(b, "string");
    BUF_LIT(b, ",\"title\":");
    buf_str(b, title);
    BUF_LIT(b, ",\"name\":");
    buf_str(b, name);
    BUF_LIT(b, ",\"value\":");
    buf_str(b, value);
    BUF_LIT(b, ",\"ok\":");
    buf_str(b, ok);
    BUF_LIT(b, ",\"cancel\":");
    buf_str(b, cancel);
    buf_kinds(b, &kind, kind, 1);
    if (!ask_wait(b, id)) return 0;
    get_string(session.ask.answer.c_str(), "value", value); /* whole: no dialog cuts (W76) */
    return 1;
}

int j_new_string(std::string_view name, std::string &value, int kind)
{
    return j_dialog("", name, value, "Ok", "Cancel", kind);
}

int j_choose(std::string_view title, std::string_view q, std::span<const std::string> choices, std::string_view keys,
             char)
{
    std::string b;
    std::string k;
    int id = ask_begin(b, "choice");
    BUF_LIT(b, ",\"title\":");
    buf_str(b, title);
    BUF_LIT(b, ",\"question\":");
    buf_str(b, q);
    BUF_LIT(b, ",\"choices\":");
    buf_str_array(b, choices);
    BUF_LIT(b, ",\"keys\":");
    buf_str(b, keys);
    if (!ask_wait(b, id)) return 0;
    get_string(session.ask.answer.c_str(), "key", k);
    const int index = get_int(session.ask.answer.c_str(), "index", -1);
    if (k.empty() && index >= 0 && static_cast<std::size_t>(index) < choices.size()) return MENU_UNKEYED + index;
    return static_cast<unsigned char>(k[0]);
}

const char *ask_answer(void) { return session.ask.answer.c_str(); }

namespace {

/* string_box: a form of named fields, each of kinds[i]
   (every one `all` when kinds is NULL) */
int form(std::string_view title, const char *const *names, std::span<std::string> values, const int *kinds, int all,
         std::span<const char *const> columns = {}, std::span<const char *const> rows = {},
         std::span<const FormField> typed = {})
{
    std::string b;
    const int n = static_cast<int>(values.size());
    int id = ask_begin(b, "form");
    /* every value whole, however long (W76) */
    std::vector<const char *> shown(values.size());
    for (size_t i = 0; i < values.size(); i++) shown[i] = values[i].c_str();
    BUF_LIT(b, ",\"title\":");
    buf_str(b, title);
    BUF_LIT(b, ",\"names\":");
    buf_str_array(b, names, n);
    BUF_LIT(b, ",\"values\":");
    buf_str_array(b, shown.data(), n);
    buf_kinds(b, kinds, all, n);
    if (!typed.empty()) {
        /* a choice's names and a number's range, one entry per field, null where it has none */
        BUF_LIT(b, ",\"options\":[");
        for (size_t i = 0; i < typed.size(); i++) {
            if (i) BUF_LIT(b, ",");
            if (typed[i].kind == XPP_FIELD_CHOICE) buf_str_array(b, typed[i].choices);
            else BUF_LIT(b, "null");
        }
        BUF_LIT(b, "],\"ranges\":[");
        for (size_t i = 0; i < typed.size(); i++) {
            const FormField &f = typed[i];
            if (i) BUF_LIT(b, ",");
            if (!f.min && !f.max) {
                BUF_LIT(b, "null");
                continue;
            }
            BUF_LIT(b, "{");
            if (f.min) {
                BUF_LIT(b, "\"min\":");
                buf_num(b, *f.min, 17);
            }
            if (f.max) {
                if (f.min) BUF_LIT(b, ",");
                BUF_LIT(b, "\"max\":");
                buf_num(b, *f.max, 17);
            }
            BUF_LIT(b, "}");
        }
        BUF_LIT(b, "]");
    }
    if (!columns.empty()) {
        BUF_LIT(b, ",\"columns\":");
        buf_str_array(b, columns.data(), static_cast<int>(columns.size()));
        BUF_LIT(b, ",\"rows\":");
        buf_str_array(b, rows.data(), static_cast<int>(rows.size()));
    }
    if (!ask_wait(b, id)) return 0;
    const char *arr = js_find(session.ask.answer.c_str(), "values");
    for (int i = 0; i < n; i++) {
        const char *e = js_elem(arr, i);
        if (e) js_string(e, values[i]);
    }
    return 1;
}

} // namespace

int j_typed_form(std::string_view title, std::span<FormField> fields)
{
    std::vector<const char *> names;
    std::vector<std::string> values;
    std::vector<int> kinds;
    for (const FormField &f : fields) {
        names.push_back(f.name.c_str());
        values.push_back(f.value);
        kinds.push_back(f.kind);
    }
    if (!form(title, names.data(), values, kinds.data(), XPP_FIELD_TEXT, {}, {}, fields)) return 0;
    for (size_t i = 0; i < fields.size(); i++) fields[i].value = values[i];
    return 1;
}

/* the file selector lists a folder; an answer with "cd" goes into a folder
   of it (or ".." out) and asks again. The folder it starts in is the one of
   the file of this kind (the pattern) last chosen, else the model's folder
   (Session::file_dialogs); the process's current folder is neither, and a
   cd of the page changes only the folder listed. "mode" says whether the
   command reads the file or writes it, so a client can show an open or a
   save dialog (docs/ui-v2.md section 4). */
int j_file_selector(std::string_view title, std::string &file, std::string_view wild, const char *mode)
{
    xpp::Session &s = client();
    if (!mode) mode = xpp::files::ask_mode(title);
    std::string pattern(wild), cd;
    const auto last = s.file_dialogs.last.find(pattern);
    /* a folder a replay's own dialog chose is its scratch folder: a dialog never starts there (W786) */
    const bool kept = last != s.file_dialogs.last.end() && !xpp::files::is_scratch(last->second, true);
    std::string dir = kept ? last->second
                      : !s.file_dialogs.home.empty()   ? s.file_dialogs.home
                                                       : xpp::files::working_dir();
    bool entered = false;
    for (;;) {
        std::string b;
        std::vector<std::string> dirs, files;
        int id = ask_begin(b, "file");
        BUF_LIT(b, ",\"title\":");
        buf_str(b, title);
        BUF_LIT(b, ",\"mode\":");
        buf_str(b, mode);
        BUF_LIT(b, ",\"file\":");
        buf_str(b, file.c_str());
        BUF_LIT(b, ",\"wild\":");
        buf_str(b, pattern.c_str());
        BUF_LIT(b, ",\"dir\":");
        buf_str(b, std::string_view(dir));
        BUF_LIT(b, ",\"save_dir\":");
        buf_str(b, xpp::files::writable_save_folder(s.file_dialogs.home.empty() ? xpp::files::working_dir() : s.file_dialogs.home));
        if (xpp::files::list_matching(pattern, dir, dirs, files)) {
            BUF_LIT(b, ",\"dirs\":");
            buf_str_array(b, dirs);
            BUF_LIT(b, ",\"files\":");
            buf_str_array(b, files);
        }
        if (!ask_wait(b, id)) return 0;
        if (get_string(session.ask.answer.c_str(), "wild", cd) && !cd.empty()) pattern = cd;
        if (get_string(session.ask.answer.c_str(), "cd", cd) && !cd.empty()) {
            const std::string into = xpp::files::folder_in(dir, cd);
            if (into.empty()) xpp::log(XPP_LOG_WARN, "Can't go to directory {}\n", cd);
            else {
                dir = into;
                entered = true;
            }
            continue;
        }
        if (!js_find(session.ask.answer.c_str(), "file")) continue; /* a new pattern alone lists again */
        get_string(session.ask.answer.c_str(), "file", file); /* a name in the folder or a full path, whole (W88) */
        if (file.empty()) return 0;
        /* a browser save (W786): the page's default name, written into a scratch folder the page fetches once (/download/NAME), never the
           model's folder; no replace question, the folder is new */
        const char *scratch = js_find(session.ask.answer.c_str(), "scratch");
        if (strcmp(mode, "write") == 0 && scratch && std::string_view(scratch).starts_with("true")) {
            if (!xpp::files::name_ok(file)) {
                j_command_error("save", xpp::format("{} is not a plain base name", file));
                return 0;
            }
            const xpp::Result<std::string> made = xpp::files::make_temp_dir(xpp::model_folder(s.model()));
            if (!made) {
                j_command_error("save", made.error().what);
                return 0;
            }
            xpp::files::offer_download(*made, file);
            file = xpp::files::absolute(file, *made);
            return 1;
        }
        if (strcmp(mode, "write") == 0 &&
            !xpp::ok_or_show(read_save_replace(session.ask.answer.c_str(), session.save_replace))) return 0;
        /* Only the native picker's single-use path grant permits a disk path.
           Typed browser/server names stay in the model folder; replay also
           passes the recording file system's write guard. */
        if (strcmp(mode, "write") == 0 &&
            !xpp::inbox::consume_save(id, file) && (entered || !xpp::files::name_ok(file))) {
            j_command_error("save",xpp::format("{} is not a plain base name in the model folder",file));
            return 0;
        }
        /* a name in a folder the page went into is a path in it. During a Play (W786) a save the user makes is a path in the dialog's
           folder too, not the replay's scratch folder a bare name would go to; a replayed step's own name keeps going there, as recorded */
        const bool playing_save = strcmp(mode, "write") == 0 && player_open() && !player_step_running();
        if (entered || playing_save) file = xpp::files::absolute(file, dir);
        const std::string folder = xpp::files::split_path(xpp::files::absolute(file, dir)).first;
        if (!folder.empty()) s.file_dialogs.last[pattern] = folder;
        return 1;
    }
}

namespace {

/* a data coordinate as the nearest pixel of an axis that maps pixel p0 to
   v0 and p1 to v1 (the inverse of scale_to_real) */
int data_to_pixel(double v, double v0, double v1, int p0, int p1)
{
    double p;
    if (!(v1 != v0) || !isfinite(v)) return p0;
    p = p0 + (v - v0) * (p1 - p0) / (v1 - v0);
    if (p > 1e6) p = 1e6;
    if (p < -1e6) p = -1e6;
    return static_cast<int>(lround(p));
}

} // namespace

/* point k (0: x,y; 1: x2,y2) of the answer to a mouse, rubber, drag or grab
   ask in window win: pixels, or data coordinates xd,yd (xd2,yd2) converted
   with the window's current axes to the pixels that map back to them, so
   the command goes on exactly as for a click there (docs/protocol.md) */
void answer_point(xpp::Session &s, unsigned long win, int k, int *x, int *y)
{
    static constexpr std::array<const char *, 2> px = {"x", "x2"}, py = {"y", "y2"}, dx = {"xd", "xd2"}, dy = {"yd", "yd2"};
    const char *jx = js_find(session.ask.answer.c_str(), dx[k]), *jy = js_find(session.ask.answer.c_str(), dy[k]);
    if (!jx || !jy) {
        *x = get_int(session.ask.answer.c_str(), px[k], 0);
        *y = get_int(session.ask.answer.c_str(), py[k], 0);
    } else if (win == WIN_AUTOX) {
        *x = data_to_pixel(get_num(session.ask.answer.c_str(), dx[k], 0), s.autox_state->axes().xmin, s.autox_state->axes().xmax, s.autox_state->bifur.x0, s.autox_state->bifur.x0 + s.autox_state->bifur.wid);
        *y = data_to_pixel(get_num(session.ask.answer.c_str(), dy[k], 0), s.autox_state->axes().ymin, s.autox_state->axes().ymax, s.autox_state->bifur.y0 + s.autox_state->bifur.hgt, s.autox_state->bifur.y0);
    } else {
        get_draw_area(s);
        *x = data_to_pixel(get_num(session.ask.answer.c_str(), dx[k], 0), s.plot_windows->current->xlo, s.plot_windows->current->xhi, s.drawing->d_left, s.drawing->d_right);
        *y = data_to_pixel(get_num(session.ask.answer.c_str(), dy[k], 0), s.plot_windows->current->ylo, s.plot_windows->current->yhi, s.drawing->d_bottom, s.drawing->d_top);
    }
}

/* ---- long loops ------------------------------------------------------------ */

int j_check_abort(void)
{
    /* the session the running job computes in (the seam passes none) */
    xpp::Session &s = client();
    player_controls(s);
    char *line;
    double &last = session.abort_poll_last;
    /* let the client see the picture grow, a few frames a second */
    if (xpp::every(last, xpp::INPUT_POLL_SECONDS)) {
        flush_pending();
        out_flush();
    }
    /* only the control queue, judged by the list of what a computation
       takes (during_run()): a line queued just before it began, a key or a
       set, is kept for after the command like one sent during it, refused
       when its kind is data or computation */
    while ((line = read_line(xpp::inbox::From::control, 0)) != NULL) {
        const xpp::inbox::Verdict take = during_run(line);
        if (take != xpp::inbox::Verdict::control) {
            defer_line(line, take == xpp::inbox::Verdict::refuse);
            continue;
        }
        int r = control_line(s, line);
        if (r != KEY_NONE && r != ANI_PAUSE) return r;
    }
    return KEY_NONE;
}

int j_progress_begin(void) { return 100; }

void j_progress(std::int64_t nit, std::int64_t icount, int)
{
    double &last = session.progress_last;
    std::string b;
    if (!xpp::every(last, xpp::PROGRESS_SECONDS)) return;
    buf_format(b, "{},\"n\":{:d},\"of\":{:d}}}", xpp::events::open(xpp::events::JOB_PROGRESS), icount, nit);
    send_buf(b);
}

} // namespace xpp::json
