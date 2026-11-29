/* The model's state as the client sees it: the state event (parameters,
   ICs, BCs, delays, the view), the data table, the edits that change
   them (set, default, slide), the data events a client subscribes to, and
   the equations, source and equilibrium windows. */
#include "solver.h"
#include "model.h"
#include "ui_json_internal.h"
#include "command_def.h"
#include "event_registry.h"
#include "event_streams.h"
#include "set_apply.h"
#include "xpp_files.h"
#include "storage.h"
#include "xpp_util.h"
#include "typed_values.h"
#include "session_values.h"
#include "xpp_job.h"
#include "graphics.h"
#include "integrate.h"
#include "browse.h"
#include "autox_nox.h"
#include "derived.h"
#include "expr.h"
#include "xpp_session.h"
#include "plot_data.h"
#include "phase_data.h"
#include "marks_data.h"
#include "ani_data.h"
#include "autox_data.h"
#include "autox_options.h"
#include "numerics_options.h"
#include "model_numerics.h"
#include "axes2.h"
#include <cmath>
#include <strings.h>
#include <stdio.h>
#include <string.h>
#include <math.h>
#include "delay_handle.h"
#include "session.h"
#include "autox_state.h"
#include "many_pops.h"
#include "model_parts.h"
#include "value_undo.h"
#include "json_reader.h"
#include "data_event.h"
#include "struct.h"
#include "xpp_error.h"
#include "xpp_io.h"
#include "xpp_ui.h"
#include <algorithm>
#include <array>
#include <string>
#include <cstddef>
#include <deque>
#include <expected>
#include <memory>
#include <optional>
#include <span>
#include <string_view>
#include <utility>
#include <vector>

/* the core's own globals and functions that have no header of their own */
namespace xpp::json {


/* ---- state ------------------------------------------------------------------ */

/* All state columns belong to storage even when the plot subscribes to only V.
   Sampled differences of the stored values indicate recent motion, never certify settling. */
static void buf_tail_rates(std::string &b, const xpp::Session &s)
{
    BUF_LIT(b, ",\"rates\":[");
    const int rows = s.data_store->rows;
    for (int col = 1; col <= s.model().node + s.model().nmarkov; ++col) {
        if (col > 1) BUF_LIT(b, ",");
        bool valid = rows >= 2;
        double rate = 0;
        int direction = 0;
        for (int row = std::max(1, rows - STATE_TAIL_INTERVALS); valid && row < rows; ++row) {
            const double dt = static_cast<double>(s.data_store->col[0][row]) - s.data_store->col[0][row - 1];
            const double dv = static_cast<double>(s.data_store->col[col][row]) - s.data_store->col[col][row - 1];
            if (!std::isfinite(dt) || !std::isfinite(dv) || dt == 0 || (direction && direction != (dt > 0 ? 1 : -1))) {
                valid = false;
                break;
            }
            direction = dt > 0 ? 1 : -1;
            rate = std::max(rate, std::abs(dv / dt));
        }
        if (valid) buf_num(b, rate, 17);
        else BUF_LIT(b, "null");
    }
    BUF_LIT(b, "]");
}

namespace {

/* the model's named sets for the sections' Sets lists (W323): each one's name, the scopes it holds entries of, and the file
   it comes from when an import brought it (an imported set is read-only in the window) */
void buf_sets(std::string &b, const xpp::Session &s)
{
    const xpp::Model &m = s.model();
    BUF_LIT(b, ",\"sets\":[");
    for (std::size_t i = 0; i < m.intern_sets.size(); ++i) {
        const xpp::Model::InternalSet &set = m.intern_sets[i];
        if (i) BUF_LIT(b, ",");
        BUF_LIT(b, "{\"name\":");
        buf_str(b, set.name.c_str());
        BUF_LIT(b, ",\"scopes\":[");
        const std::vector<std::string_view> scopes = xpp::scopes_held(s, i);
        for (std::size_t k = 0; k < scopes.size(); ++k) {
            if (k) BUF_LIT(b, ",");
            buf_str(b, std::string(scopes[k]).c_str());
        }
        BUF_LIT(b, "]");
        if (!set.place.file.empty() && xpp::files::absolute(set.place.file) != xpp::files::absolute(m.this_file)) {
            BUF_LIT(b, ",\"file\":");
            buf_str(b, set.place.file.c_str());
        }
        BUF_LIT(b, "}");
    }
    BUF_LIT(b, "]");
}

/* the state as an object, as the state event and session.get_state's result carry it. `changed` is measured (xpp_session_changed
   may write the whole state text) unless a command is still running: its flush repeats what the last state measured, and the
   command's end measures it again */
std::string build_state(xpp::Session &s, bool measure_changed)
{
    const xpp::Model &m = s.model();
    std::string b;
    int i;
    BUF_LIT(b, "{\"sliders\":[");
    for (std::size_t slot = 0; slot < s.sliders.size(); ++slot) {
        if (slot) BUF_LIT(b, ",");
        const xpp::XppSlider &slider = s.sliders[slot];
        BUF_LIT(b, "{\"name\":");
        buf_str(b, slider.var.c_str());
        buf_format(b, ",\"lo\":{},\"hi\":{},\"step\":{}}}", slider.lo, slider.hi, slider.step);
    }
    BUF_LIT(b, "],\"pars\":[");

    for (i = 0; i < m.nupar; i++) {
        if (i) BUF_LIT(b, ",");
        BUF_LIT(b, "[");
        buf_str(b, m.upar_names[i]);
        BUF_LIT(b, ",");
        buf_num(b, s.parser.constants[m.upar_con[i]], 16);
        BUF_LIT(b, "]");
    }
    BUF_LIT(b, "],\"ics\":[");
    for (i = 0; i < m.node + m.nmarkov; i++) {
        if (i) BUF_LIT(b, ",");
        BUF_LIT(b, "[");
        buf_str(b, m.uvar_names[i]);
        BUF_LIT(b, ",");
        buf_num(b, s.last_ic[i], 16);
        BUF_LIT(b, "]");
    }
    BUF_LIT(b, "]");
    /* where the last run ended (MyData, what Initialconds/Last starts from) */
    if (s.numerics->inflag) {
        BUF_LIT(b, ",\"now\":[");
        for (i = 0; i < m.node + m.nmarkov; i++) {
            if (i) BUF_LIT(b, ",");
            buf_num(b, s.data_store->current[i], 16);
        }
        BUF_LIT(b, "]");
    }
    buf_tail_rates(b, s);
    BUF_LIT(b, ",\"time\":");
    buf_num(b,s.data_store->current_time,17);
    if(s.integrator->steady_result){
        const auto &result=*s.integrator->steady_result;
        BUF_LIT(b, ",\"steady\":{\"status\":");
        buf_str(b,result.status);
        buf_format(b, ",\"decimals\":{},\"time\":",result.decimals);
        buf_num(b,result.time,17);
        BUF_LIT(b,"}");
    }
    BUF_LIT(b, ",\"bcs\":[");
    for (i = 0; m.bc_defined > 0 && i < m.node; i++) {
        if (i) BUF_LIT(b, ",");
        BUF_LIT(b, "[");
        buf_str(b, s.bcs[i].name.data());
        BUF_LIT(b, ",");
        buf_str(b, s.bcs[i].string.data());
        BUF_LIT(b, "]");
    }
    BUF_LIT(b, "]");
    if (s.delay->flag) {
        BUF_LIT(b, ",\"delays\":[");
        for (i = 0; i < m.node; i++) {
            if (i) BUF_LIT(b, ",");
            BUF_LIT(b, "[");
            buf_str(b, m.uvar_names[i]);
            BUF_LIT(b, ",");
            buf_str(b, s.delay_string[i].c_str());
            BUF_LIT(b, "]");
        }
        BUF_LIT(b, "]");
    }
    /* pixel to plot coordinates of the active window and the autoX diagram,
       for the x,y readout under the mouse (scale_to_real) */
    get_draw_area(s);
    BUF_LIT(b,",\"view\":{\"win\":");buf_str(b,xpp::window_name(s,s.plot_windows->draw_win));
    buf_format(b, ",\"left\":{:d},\"right\":{:d},\"top\":{:d},\"bottom\":{:d},"
               "\"xlo\":{:g},\"xhi\":{:g},\"ylo\":{:g},\"yhi\":{:g},\"three\":{:d}",
               s.drawing->d_left, s.drawing->d_right, s.drawing->d_top, s.drawing->d_bottom, s.plot_windows->current->xlo, s.plot_windows->current->xhi,
               s.plot_windows->current->ylo, s.plot_windows->current->yhi, s.plot_windows->current->ThreeDFlag);
    /* a 3D window's angles (view3d); only then are they set at all */
    if (s.plot_windows->current->ThreeDFlag && isfinite(s.plot_windows->current->Theta) && isfinite(s.plot_windows->current->Phi))
        buf_format(b, ",\"theta\":{:g},\"phi\":{:g}", s.plot_windows->current->Theta, s.plot_windows->current->Phi);
    BUF_LIT(b, ",\"title\":");
    buf_str(b, xpp::plot_title(s));
    BUF_LIT(b, "}");
    if (s.autox_state->bifur.exist)
        buf_format(b, ",\"autox\":{{\"x0\":{:d},\"y0\":{:d},\"wid\":{:d},\"hgt\":{:d},\"xmin\":{:g},\"xmax\":{:g},"
                   "\"ymin\":{:g},\"ymax\":{:g}}}", s.autox_state->bifur.x0, s.autox_state->bifur.y0, s.autox_state->bifur.wid, s.autox_state->bifur.hgt, s.autox_state->axes().xmin, s.autox_state->axes().xmax,
                   s.autox_state->axes().ymin, s.autox_state->axes().ymax);
    buf_format(b,",\"rows\":{},\"win\":",s.data->view.maxrow);buf_str(b,xpp::window_name(s,s.plot_windows->draw_win));
    if (s.numerics->last_seed) buf_format(b, ",\"seed\":{:d}", *s.numerics->last_seed);
    const SavedSession &saved = *s.saved_session;
    if (!saved.file.empty()) {
        BUF_LIT(b, ",\"session\":{\"file\":");
        buf_str(b, saved.file.c_str());
        BUF_LIT(b, "}");
    }
    if (measure_changed) session.changed = xpp_session_changed(s);
    buf_format(b, ",\"changed\":{},\"can_undo\":{},\"can_redo\":{}", session.changed ? "true" : "false",
               s.value_undo->undo.empty() ? "false" : "true", s.value_undo->redo.empty() ? "false" : "true");
    /* the commands that cannot run now and why (W774): the export window greys them */
    BUF_LIT(b, ",\"unavailable\":[");
    bool first_unavailable = true;
    for (const xpp::command::Command *command : xpp::command::rows()) {
        if (!command->requires_session.met || command->requires_session.met(s)) continue;
        const std::string_view reason = command->requires_session.needs;
        if (!first_unavailable) BUF_LIT(b, ",");
        first_unavailable = false;
        BUF_LIT(b, "{\"cmd\":");
        buf_str(b, command->name);
        BUF_LIT(b, ",\"reason\":");
        buf_str(b, reason);
        BUF_LIT(b, "}");
    }
    BUF_LIT(b, "]");
    buf_sets(b, s);
    buf_recording(b);
    buf_player(b);
    BUF_LIT(b, "}");
    return b;
}

void send_state_event(xpp::Session &s, bool measure_changed)
{
    session.state_dirty = 0;
    evaluate_derived(s.parser);
    if (!out_wanted()) return;
    std::string b = build_state(s, measure_changed);
    b.insert(1, "\"ev\":\"" + std::string(xpp::events::SESSION_STATE) + "\",");
    send_buf(b);
}

} // namespace

void send_state(xpp::Session &s) { send_state_event(s, true); }

xpp::Result<std::string> session_get_state(xpp::Session &s)
{
    session.state_dirty = 0;
    evaluate_derived(s.parser);
    return build_state(s, true);
}

void j_state_dirty(void) { session.state_dirty = 1; }

void send_state_if_dirty(void)
{
    /* at a flush (json_io.cpp), from anywhere: the current session */
    if (session.state_dirty) send_state_event(client(), false);
}

/* ---- data table ---------------------------------------------------------------
   The client shows a scrolling table and asks for the block of rows and
   columns it can see; my_table.row0 is the selected row the core's
   data commands (Get, First, Last, Find) use. */

namespace {


void send_data(xpp::Session &s)
{
    std::string b;
    const int maxcol = s.data->view.maxcol;
    session.data_dirty = 0;
    xpp::fit_data_block(s);
    const xpp::DataBlock &block = s.data->block;
    buf_format(b, "{},\"rows\":{:d},\"row0\":{:d},\"start\":{:d},\"end\":{:d},\"cols\":[\"T\"",
               xpp::events::open(xpp::events::DATA_UPDATED), s.data->view.dataflag ? s.data->view.maxrow : 0, s.data->view.row0, s.data->view.istart, s.data->view.iend);
    for (int j = 1; j < maxcol; j++) {
        BUF_LIT(b, ",");
        buf_str(b, browse_column_name(s,j));
    }
    buf_format(b, "],\"from\":{:d},\"col\":{:d},\"data\":", block.from, block.col);
    b += xpp::data_block_rows(s);
    BUF_LIT(b, "}");
    send_buf(b);
}

} // namespace

void j_data_changed(int)
{
    plot_data_changed(session.plot);
    session.state_dirty = 1;
    session.data_dirty = 1;
    aplot_changed();
}

/* the block the client sees, when the data changed */
void data_update(xpp::Session &s)
{
    if (session.data_dirty && s.data->block.count) send_data(s);
}

/* the data events a client subscribed to (events.subscribe) are sent at the end of each command; each is sent at
   once, which is what a client that (re)connects needs. hello.features lists the names (event_streams.h). */
namespace {

std::size_t stream_index(std::string_view name)
{
    return static_cast<std::size_t>(std::ranges::find(xpp::events::STREAMS, name) - xpp::events::STREAMS.begin());
}

/* the subscriptions the session holds, given to the data modules */
void apply_subscriptions(xpp::Session &s)
{
    const auto on = [](std::string_view name) { return session.subscribed[stream_index(name)]; };
    const bool f32 = session.subscribed_f32;
    plot_data_subscribe(session.plot, on(xpp::events::PLOT_SERIES), on(xpp::events::PLOT_SHOWN), f32);
    phase_data_subscribe(session.phase, on(xpp::events::NULLCLINE_CURVES), on(xpp::events::DIRECTION_FIELD_FIELD), f32);
    marks_data_subscribe(session.marks, on(xpp::events::PLOT_MARKS), f32);
    ani_data_subscribe(session.ani, s, on(xpp::events::ANIMATION_FRAME));
    autox_data_subscribe(on(xpp::events::AUTOX_INFO));
    autox_view_subscribe(on(xpp::events::AUTOX_INFO));
    autox_settings_subscribe(s, on(xpp::events::AUTOX_OPTIONS));
    autox_script_subscribe(on(xpp::events::AUTOX_SCRIPT_RUNS));
    session.numerics.subscribe(on(xpp::events::RUN_NUMERICS), s);
    session.windows.subscribe(on(xpp::events::WINDOW_LIST), s);
    if (on(xpp::events::RECORDING_PLAYER)) player_data();
}

xpp::Result<std::string> names_result(std::string_view key, const std::vector<std::string> &names)
{
    std::string list = "[";
    for (std::size_t i = 0; i < names.size(); ++i) {
        if (i) list += ',';
        json_append_string(list, names[i]);
    }
    return xpp::command::ResultObject().raw(key, list + ']').done();
}

} // namespace

xpp::Result<std::string> events_subscribe(xpp::Session &s, const xpp::command::Arguments &args)
{
    if (!s.model().loaded()) return names_result("subscribed", {}); /* no model: no events to send, nothing to subscribe */
    for (const std::string &name : args.list<std::string>("events")) session.subscribed[stream_index(name)] = true;
    if (const std::optional<std::string> encoding = args.optional<std::string>("encoding"))
        session.subscribed_f32 = *encoding == xpp::event_streams::ENCODING_F32;
    const bool diagram = args.optional<bool>("diagram").value_or(session.diagram_subscribed);
    apply_subscriptions(s);
    if (diagram != session.diagram_subscribed) {
        session.diagram_subscribed = diagram;
        if (diagram) auto_redraw_for_client(s);
    }
    std::vector<std::string> now;
    for (std::size_t i = 0; i < xpp::events::STREAMS.size(); ++i)
        if (session.subscribed[i]) now.emplace_back(xpp::events::STREAMS[i]);
    return names_result("subscribed", now);
}

xpp::Result<std::string> events_unsubscribe(xpp::Session &s, const xpp::command::Arguments &args)
{
    const std::vector<std::string> names = args.list<std::string>("events");
    if (!s.model().loaded()) return names_result("unsubscribed", {});
    for (const std::string &name : names) session.subscribed[stream_index(name)] = false;
    apply_subscriptions(s);
    return names_result("unsubscribed", names);
}

/* the equations window: one "dX/dT=..." line per equation (eig_list.c) */
std::vector<std::string> equation_lines(const xpp::Session &s)
{
    const xpp::Model &m = s.model();
    std::vector<std::string> lines;
    for (int i = 0; i < m.neq; i++) {
        const std::string &name = m.uvar_names[i];
        const char *rhs = m.formulas[i].c_str();
        std::string line;
        if (i < m.node && m.eq_type[i] != 1 && !xpp::solver_info(s.numerics->method).traits.discrete) BUF_LIT(line, "d");
        buf_add(line, name.data(), name.size());
        if (i < m.node && m.eq_type[i] == 1) BUF_LIT(line, "(t)");
        else if (i < m.node && xpp::solver_info(s.numerics->method).traits.discrete) BUF_LIT(line, "(n+1)");
        else if (i < m.node) BUF_LIT(line, "/dT");
        BUF_LIT(line, "=");
        buf_add(line, rhs, strlen(rhs));
        lines.push_back(std::move(line));
    }
    return lines;
}

xpp::Result<std::string> session_get_source(xpp::Session &s)
{
    make_txtview(s);
    const std::vector<std::string> equations = equation_lines(s);
    std::string b;
    b += xpp::events::open(xpp::events::SESSION_EQUATIONS);
    BUF_LIT(b, ",\"lines\":");
    buf_str_array(b, equations);
    BUF_LIT(b, "}");
    send_buf(b);
    std::string source;
    for (const std::string &line : s.model().source) source += line + '\n';
    std::string list = "[";
    for (std::size_t i = 0; i < equations.size(); ++i) {
        if (i) list += ',';
        json_append_string(list, equations[i]);
    }
    return xpp::command::ResultObject().text("source", source).raw("equations", list + ']').done();
}
void j_state_dirty_is(int, const char *) { session.state_dirty = 1; }

/* ---- values ---------------------------------------------------------------- */

namespace {

/* one value of a "set", checked and not yet applied */
struct SetValue {
    int type = 0;  /* PARAMBOX, DELAYBOX, BCBOX as in xpp_util.h's list below; 0 for a numerics field */
    int index = -1;
    std::string kind, name, text, field; /* field: as the page keys it */
};

/* a refusal of the value of field `field`: the field is how the page keys
   it (kind:name lower-cased, or kind:index) */
std::unexpected<xpp::Error> refuse(const std::string &field, std::string what)
{
    xpp::Error e{"set", std::move(what), j_command_place(), field};
    return std::unexpected<xpp::Error>(std::move(e));
}

std::string field_key(const std::string &kind, const std::string &name, int index)
{
    std::string n = index >= 0 ? std::to_string(index) : name;
    if (index < 0)
        for (char &c : n)
            if (c >= 'A' && c <= 'Z') c = static_cast<char>(c - 'A' + 'a');
    return kind + ":" + n;
}

/* one value of a "set": {"kind":"bc|delay|num","name":...,"value":number
   or "text":...}. Text is what the user would type in the value's box: an
   expression for BCs and delays; for the numerics (num, W106) a number, or a
   method's name, the field named by its key (numerics_options.h; the run's
   and the boundary value problem's are run.configure's and boundary_value.configure's;
   the parameters' are value.set_parameters'). Checks it all and changes
   nothing: the value, or the error (naming the field) of a kind or name the
   model does not have, no value (a number) or text, or a numerics value
   refused (W131). */
xpp::Result<SetValue> read_value(xpp::Session &s, const char *line)
{
    const xpp::Model &m = s.model();
    SetValue v;
    double z;
    int n;
    get_string(line, "kind", v.kind);
    get_string(line, "name", v.name);
    const char *at = js_find(line, "index");
    double k = -1;
    /* the field as the client keys it: by the index it sent, else the name */
    const bool by_index = at && js_number(at, &k) && k >= 0 && k == static_cast<int>(k);
    const std::string field = field_key(v.kind, v.name, by_index ? static_cast<int>(k) : -1);
    v.field = field;
    if (v.kind == "par") return refuse(field, "set no longer takes parameters: send value.set_parameters (a formula: value.set_by_formula)");
    else if (v.kind == "delay") v.type = 3; /* DELAYBOX */
    else if (v.kind == "bc") v.type = 4;    /* BCBOX */
    else if (v.kind == "ic") return refuse(field, "set no longer takes initial conditions: send initial_conditions.set (a formula: initial_conditions.set_by_formula)");
    else if (v.kind != "num") return refuse("", xpp::format("set takes kind delay, bc or num, not \"{}\"", v.kind));
    else if (const std::string_view command = xpp::command::numerics_command(v.name); !command.empty())
        return refuse(field, xpp::format("set no longer takes the numerics option {}: send {}", v.name, command));
    else v.type = 0;
    if (!get_string(line, "text", v.text)) {
        if (!js_number(js_find(line, "value"), &z))
            return refuse(field, xpp::format("set {} {}: its value is not a number (or its text missing)", v.kind, v.name));
        v.text = xpp::format("{:.16g}", z);
    }
    if (v.type == 0) {
        if(v.name=="nullcline_mesh"||v.name=="max_iterations"||v.name=="newton_tolerance"||v.name=="jacobian_step"||v.name=="search_limit")
            return refuse(field,xpp::format("Unknown command set num {}: use nullcline.set_mesh or equilibrium.configure",v.name));
        std::string why;
        if (xpp::numerics_settings_check(s, v.name, v.text, why) == 0) return v;
        return refuse(field, xpp::format("Numerics: {}", why));
    }
    n = m.node;
    /* BC names are not unique ("0="): those come by index */
    if (at) {
        if (!by_index || !(k < n))
            return refuse(field, xpp::format("set {}: its index is not one of 0 to {}", v.kind, n - 1));
        v.index = static_cast<int>(k);
    }
    if(v.index<0 && v.type!=4){
        v.index=xpp::find_user_name(m,ICBOX,v.name);
        if(v.index>=n)v.index=-1;
    }
    for (int i = 0; v.type == 4 && v.index < 0 && i < n; i++) {
        const char *bc = v.type == 4 ? s.bcs[i].name.data() : nullptr;
        if (bc && xpp::equal_ignoring_case(bc, v.name))
            v.index = i;
    }
    if (v.index < 0) return refuse(field, xpp::format("set: the model has no {} {}", v.kind, v.name));
    return v;
}

} // namespace

/* {"cmd":"set", one value's members (read_value), or "values":[{...}...]
   to set several in one command: every value is checked, then all are
   applied, or none, a refusal naming the field it is about (W131). Never
   runs anything itself (W69). An option (W106): sent during a computation
   it applies when that ends, never to the run in progress (ui_json.cpp
   control_line). */
void apply_set(xpp::Session &s, const char *line)
{
    const char *values = js_find(line, "values");
    std::vector<SetValue> list;
    session.state_dirty = 1;
    if (values) {
        for (int i = 0; js_elem(values, i); i++) {
            const xpp::Result<SetValue> v = read_value(s, js_elem(values, i));
            if (!v) return j_err_msg(v.error());
            list.push_back(*v);
        }
    } else {
        const xpp::Result<SetValue> v = read_value(s, line);
        if (!v) return j_err_msg(v.error());
        list.push_back(*v);
    }
    xpp::push_value_undo(s);
    bool loaded[5] = {};
    for (const SetValue &v : list) {
        if (v.type == 0) {
            std::string why;
            if (xpp::numerics_settings_set(s, v.name, v.text, why) != 0)
                return j_err_msg(xpp::Error{"set", xpp::format("Numerics: {}", why), j_command_place(), v.field});
            continue;
        }
        const xpp::Result<void> r = box_set_value(s, v.type, v.index, v.text, v.field);
        if (!r) return j_err_msg(r.error());
        loaded[v.type] = true;
    }
    for (int type = 1; type <= 4; type++)
        if (loaded[type]) box_values_loaded(s, type);
}

/* a stored row (integrate.c row_stored): the data events' appends, and at
   the start of a run (storage starting again) the state, so a client shows
   the initial conditions the run starts from (Initialconds/Last changed
   them) while it runs, not after */
void j_live_state(xpp::Session &s, const double *values, double time)
{
    if (session.silent) return; /* --silent: no client receives the state, so none is built or timed */
    if (!xpp::every(session.live_state_last, xpp::INPUT_POLL_SECONDS)) return;
    std::string b;
    b += xpp::events::open(xpp::events::JOB_LIVE_STATE);
    BUF_LIT(b, ",\"time\":");
    buf_num(b, time, 17);
    BUF_LIT(b, ",\"now\":[");
    for (int i = 0; i < s.model().node + s.model().nmarkov; ++i) {
        if (i) BUF_LIT(b, ",");
        buf_num(b, values[i], 17);
    }
    BUF_LIT(b, "]");
    buf_tail_rates(b, s);
    BUF_LIT(b, "}");
    send_buf(b);
}

void j_rows_stored(xpp::Session &s, int nrows)
{
    int &last = session.rows_seen;
    if (nrows <= last) {
        session.live_state_last = 0;
        session.state_dirty = 1;
        json_flush();
    }
    last = nrows;
    plot_data_rows_stored(s, nrows);
}

/* ---- equilibria, source ------------------------------------------------------ */


void state_forget(void)
{
    session.state_dirty = 1;
    session.data_dirty = 1;
}

void j_show_eq_box(xpp::Session &s, int cp, int cm, int rp, int rm, int im, double *y, double *ev, int n)
{
    const xpp::Model &m = s.model();
    std::string b;
    int i;
    redraw_ics();

    buf_format(b, "{},\"type\":\"{}\",\"cplus\":{:d},\"cminus\":{:d},"
               "\"im\":{:d},\"rplus\":{:d},\"rminus\":{:d},\"values\":[",
               xpp::events::open(xpp::events::EQUILIBRIUM_FOUND), eq_stability(cp, rp, im), cp, cm, im, rp, rm);
    for (i = 0; i < n; i++) {
        if (i) BUF_LIT(b, ",");
        BUF_LIT(b, "[");
        buf_str(b, m.uvar_names[i]);
        BUF_LIT(b, ",");
        buf_num(b, y[i], 16);
        BUF_LIT(b, "]");
    }
    BUF_LIT(b, "]");
    if (ev) { /* the Jacobian's eigenvalues, (re, im) pairs (gear.c eigen) */
        BUF_LIT(b, ",\"eigenvalues\":[");
        for (i = 0; i < n; i++) {
            if (i) BUF_LIT(b, ",");
            BUF_LIT(b, "[");
            buf_num(b, ev[2 * i], 16);
            BUF_LIT(b, ",");
            buf_num(b, ev[2 * i + 1], 16);
            BUF_LIT(b, "]");
        }
        BUF_LIT(b, "]");
    }
    BUF_LIT(b, "}");
    send_buf(b);
}

void j_make_txtview(xpp::Session &s)
{
    std::string b;
    const xpp::Model &m = s.model();
    b += xpp::events::open(xpp::events::SESSION_SOURCE);
    BUF_LIT(b, ",\"lines\":");
    buf_str_array(b, m.source);
    /* comments; one with an action runs it when picked (source.run_action) */
    BUF_LIT(b, ",\"comments\":[");
    for (std::size_t i = 0; i < m.comments.size(); i++) {
        if (i) BUF_LIT(b, ",");
        BUF_LIT(b, "[");
        buf_str(b, m.comments[i].text);
        buf_format(b, ",{:d}]", m.comments[i].aflag > 0);
    }
    BUF_LIT(b, "]}");
    send_buf(b);
}

} // namespace xpp::json
