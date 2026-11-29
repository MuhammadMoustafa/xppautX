/* The model the front end serves: its set-up after a load, at the start
   (xppautx_main.cpp) and after File > Open model or Reload (W61,
   model_switch.h), whose load runs here once the command that asked for
   it has returned (handle_line). The page sees a new hello, as it does on
   a reconnection, after the windows of the model before went. */
#include "ui_json.h"
#include "ui_json_internal.h"
#include "model_request.h"
#include "many_pops.h"
#include "xpp_files.h"
#include "xpp_globals.h"
#include "xpp_session.h"
#include "autox_nox.h"
#include "colormap.h"
#include "browse.h"
#include "aniparse.h"
#include "graphics.h"
#include "graf_par.h"
#include "nullcline.h"
#include "plot_data.h"
#include "phase_data.h"
#include "marks_data.h"
#include "ani_data.h"
#include "autox_data.h"
#include "session.h"
#include "model.h"
#include "arrayplot.h"
#include "autox_state.h"
#include "event_registry.h"
#include "struct.h"
#include "xpp_error.h"
#include "xpp_types.h"
#include "xpp_ui.h"
#include <vector>
#include <memory>
#include <optional>
#include <string>
#include <utility>

namespace xpp::json {

namespace {

/* init_grafs() without the window: graph 0 is client window 1 */
void init_main_graph(xpp::Session &s)
{
    int i;
    for (i = 0; i < static_cast<int>(s.frozen_curves->curve.size()); i++) s.frozen_curves->curve[i].use = 0;
    init_all_graph(s);
    get_draw_area(s);
}

/* the model just loaded: the front end's set-up (what main.c did after
   opening its window), then Reload's kept values, hello, and the
   animation */
void start_model(xpp::Session &s, const xpp::KeptValues *kept)
{
    if (session.hello.page_title) session.hello.page_title(xpp::model_title(s.model()).c_str());
    program.interactive = 1;
    color_table.enabled = 1;                    /* init_X on a color display */
    init_main_graph(s);
    init_data(s);
    ani_zero(s);
    set_extra_graphs(s);
    set_colorization_stuff(s);
    default_window(s);
    if (kept) xpp::restore_values(s, *kept);
    send_hello(s);
    if (s.animation->options.use_file) {
        /* The shared load already validated and installed this animation. The
           model offers it: its window starts hidden, listed and shown on request
           (Discussion #594, question 13). */
        new_vcr(s);
        xpp::set_window_hidden(s, {xpp::WindowKind::animation, 0}, true);
    }
}

/* the windows besides the main one the page has of the current model */
std::vector<std::pair<std::string,std::string>> shown_windows(const xpp::Session &s)
{
    std::vector<std::pair<std::string,std::string>> w;
    for (int i = 1; i < static_cast<int>(s.plot_windows->graph.size()); i++)
        if (s.plot_windows->graph[i].Use) w.emplace_back(s.plot_windows->graph[i].name,"graph");
    if (s.autox_state->bifur.exist) w.emplace_back(xpp::window_name(s,WIN_AUTOX),"diagram");
    if (s.animation->vcr.iexist) w.emplace_back(xpp::window_name(s,WIN_ANI),"animation");
    if (s.array_plot->plot.alive) w.emplace_back(xpp::window_name(s,WIN_APLOT),"array_plot");
    return w;
}

} // namespace

xpp::Result<xpp::Session *> switch_model(xpp::Session &before, const xpp::ModelRequest &req)
{
    const auto shown = shown_windows(before);
    xpp::KeptValues kept;
    if (req.keep_values) kept = xpp::keep_values(before);
    xpp::Result<xpp::Session *> loaded = session.hello.load_requested(before, req);
    if (!loaded) return loaded; /* the model before goes on */
    /* before is gone: the new model's session from here on */
    xpp::Session &s = **loaded;
    session.attach_client(s);
    s.file_dialogs.home = req.home.empty() ? xpp::files::working_dir() : req.home;
    for (const auto &[name,kind] : shown) send_window(xpp::events::WINDOW_DESTROYED, name, 0, 0,"",kind);
    /* what the data modules and this front end recorded of the model before */
    for (int i = 0; i < static_cast<int>(s.plot_windows->graph.size()); i++) {
        phase_data_cleared(s, i);
        marks_data_cleared(s, i);
    }
    ani_data_forget(s);
    autox_data_forget(xpp::autox_parts(s));
    diag_forget();
    plot_data_changed(session.plot);
    state_forget();
    renew_autox_dir(*s.model().fs, xpp::autox_parts(s));
    start_model(s, req.keep_values ? &kept : nullptr);
    if (req.restore) xpp_saved_restore(s, *req.restore); /* an autoX or session file */
    redraw_graph(s);
    auto_redraw_for_client(s);
    return &s;
}

} // namespace xpp::json

namespace xpp {
void json_ui_start_model(Session &s)
{
    json::session.attach_client(s);
    json::start_model(s, nullptr);
}
} // namespace xpp
