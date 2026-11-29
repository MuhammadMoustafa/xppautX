#pragma once

#include <string>
#include <string_view>

#include <vector>

#include "line_style.h"
#include "plot_state.h"
#include "display_state.h"

namespace xpp {
struct Session; /* session.h */

/* The plot windows as data, for a front end that draws them itself
   (docs/protocol.md "The plot as data", docs/ui-v2.md events 1-3):

   - "plots": every plot window (win, title, 2D/3D, axes, labels, 3D box and
     angles, curves) and which one is active;
   - "series": a window's curves as numbers, one event per window, and while
     an integration runs "append" parts for the active window.

   Each is sent only to a client that subscribed, at the end of a command
   and only when what it says changed. The events go out through the
   sink of the PlotClient the front end keeps (Session::client; ui_json.cpp: after
   the pending drawing, one line each).

   plot_data.cpp; nothing escapes it. */

typedef void (*PlotDataEmit)(std::string_view line);

/* what a window's series shows: equal signatures, the same event */
struct SeriesSig : xpp::PlotCurves {
    unsigned long win, version;
    std::string name;
    int rows;
    std::string xlabel, ylabel, zlabel; /* a label change alone sends the series again */
    bool operator==(const SeriesSig &) const = default;
};

/* what the client holds of each window (graph index): its last full
   series, the columns of it, and how many of its first rows still equal
   storage (appends continue from there) */
struct PlotSent {
    bool valid = false;
    SeriesSig sig;
    std::vector<int> cols;
    int held = 0;
};

/* The protocol client's: its sink, the events it subscribed to and what it was sent
   of them. The front end owns it (Session::client), so it outlives a load (a Session's
   earlier runs and zoom are the Session's plot_display) and the data's version it is told
   never repeats while it is connected; nothing is sent while the Session has none. */
struct PlotClient {
    PlotDataEmit emit_line = nullptr;
    bool series_on = false, plots_on = false, series_f32 = false;
    unsigned long data_version = 0; /* counts data changes */
    std::vector<PlotSent> sent{1};
    int rows_seen = 0;     /* storage rows when last seen: fewer next time means it started again */
    std::vector<int> appended; /* the graph indices that got appends in this command */
    double last_append = 0; /* when the last append went (xpp::every) */
    std::string plots_sent;
    bool plots_valid = false;
};

/* the style as the protocol's events carry it, the members of an object: "draw":"line","dash":"solid","width":1,
   "marker":"circle","marker_size":3 */
std::string line_style_json(const LineStyle &style);

/* {"cmd":"data"}: which events the client wants from now on (each is sent at
   the next plot_data_update(), whatever changed) and whether values go as
   base64 float32 (f32) or JSON numbers */
void plot_data_subscribe(PlotClient &client, int series, int plots, int f32);

/* the "f32" the client last asked for in its "data" command: for value
   arrays other events send outside the subscription list above (the aplot
   event's "values", docs/ui-v2.md T12) */
int plot_data_want_f32(const PlotClient &client);

/* the stored data changed (xpp_ui.h data_changed) */
void plot_data_changed(PlotClient &client);

/* the Erase (redraw 0) or Redraw (1) command on the session s: an "erase"
   or "redraw" event for each window it blanked or drew again, to a client
   that asked for series (docs/protocol.md "The plot as data"). Only these
   commands: other blanks (a slider's rerun, a resize, a zoom) keep what
   the client shows. */
void plot_data_picture(Session &s, int redraw);

/* the integrator stored row nrows-1 of s (xpp_ui.h rows_stored): appends,
   at most about one a display frame (60 a second) */
void plot_data_rows_stored(Session &s, int nrows);

/* the end of a command on s: plots, then the series of every window that
   changed */
void plot_data_update(Session &s);

} // namespace xpp
