#pragma once

#include <cstdint>
#include <string_view>
#include <vector>
#include <vector>
#include "colormap.h"
#include "plot_state.h"

namespace xpp {
struct Session; /* session.h */

/* What a phase plane shows besides its curves, as data for a front end that
   draws it itself (docs/protocol.md "The plot as data", docs/ui-v2.md
   events 4 and 5):

   - "nullclines": a window's x- and y-nullclines as segment lists
     [x1,y1,x2,y2,...] in plot coordinates, their colors, and the frozen
     nullclines drawn with them;
   - "dfield": a window's direction field as a grid of [x,y,ux,uy] (the unit
     direction in plot coordinates) with each arrow's speed, and the
     trajectories Dir.field/flow's Flow drew there.

   Each window's record is what the core drew in it since the window was
   last blanked: nullcline.c and integrate.c report what they draw (the
   window is plot_windows.active), the front end reports a blanked window. So an
   Erase or a redraw that no longer draws them clears them, a redraw that
   draws them again changes nothing, and the events say exactly what
   XPP's window shows. Events go out only to a client that subscribed,
   at the end of a command, one per window whose record changed since the
   one it last got.

   phase_data.cpp; nothing escapes it. */


typedef void (*PhaseDataEmit)(std::string_view line);

/* what the client got of one record of a window: the generation of the
   record it looked at last (looked: one of this Session's), and the
   fingerprint of the record it got (valid: it got one) */
struct Got {
    unsigned long seen = 0;
    bool looked = false;
    bool valid = false;
    std::uint64_t sent = 0;
};

/* what the client got of a window's two records */
struct PhaseClientWindow {
    Got nc, df;
};

/* The protocol client's: its sink, the events it subscribed to and what it got of
   each window's records. The front end owns it (Session::client), so it outlives a load; nothing is
   recorded or sent while the Session has none, or its emit_line is unset. */
struct PhaseClient {
    PhaseDataEmit emit_line = nullptr;
    bool nullclines_on = false, dfield_on = false, values_f32 = false;
    std::vector<PhaseClientWindow> windows;
};

/* {"cmd":"data"}: the events wanted from now on (each is sent for every
   window at the next update) and whether values go as base64 float32 */
void phase_data_subscribe(PhaseClient &client, int nullclines, int dfield, int f32);

/* plot window pop was blanked: it shows none of this any more */
void phase_data_cleared(Session &s, int pop);

/* Flow: flow_start before the trajectories, flow_next before each one,
   flow_stop after; in between the integrator reports each segment it draws
   with phase_data_flow_step (below) */
void phase_data_flow_start(Session &s);
void phase_data_flow_next(Session &s);
void phase_data_flow_stop(Session &s);

/* the end of a command on s: the events of every window whose record
   changed */
void phase_data_update(Session &s);

/* The recorders below record into *s.phase_shown's record of the active
   plot window of s, the one drawn in. */

/* that window now shows these nullclines (nx and ny segments of 4 floats,
   of the variables ix and iy, 1-based) in these colors */
void phase_data_nullclines(Session &s, const float *xn, int nx, const float *yn, int ny, int ix, int iy,
                           const Color &xcolor, const Color &ycolor);

/* its frozen nullclines: begin (none), then each set drawn */
void phase_data_frozen_begin(Session &s);
void phase_data_frozen(Session &s, const float *xn, int nx, const float *yn, int ny);

/* its direction field: begin with the grid (n points a side, spacing du,
   dv in plot units), then each arrow at (x, y) with the vector field's
   components (fx, fy) there. scaled: 1 every arrow has one length (Scaled
   Dir.Fld), 0 the length follows the speed (Direct field) */
void phase_data_dfield_begin(Session &s, int n, double du, double dv, int scaled, const Color &color);
void phase_data_arrow(Session &s, double x, double y, double fx, double fy);

/* between flow_start and flow_stop, each segment of Flow the integrator
   draws (a no-op otherwise): ncurves segments from (ox[i], oy[i]) to
   (x[i], y[i]) in color color[i] */
void phase_data_flow_step(Session &s, int ncurves, const float *ox, const float *oy, const float *x,
                          const float *y, const Color *color);

} // namespace xpp
