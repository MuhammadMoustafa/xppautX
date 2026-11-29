#pragma once

#include <cstring>
#include <map>
#include <set>
#include <string>
#include <string_view>
#include <vector>
#include "xpp_types.h"
#include "plot_state.h"
#include "colormap.h"
#include "line_style.h"
#include "text_style.h"

namespace xpp {
struct Session; /* session.h */

/* What a plot window shows on top of its curves, as data for a front end
   that draws it itself: the "marks" event (docs/protocol.md "The plot as
   data", docs/ui-v2.md event 6):

   - the equilibria Sing pts marked on the plot (equilibria.cpp's mark_equilibrium),
     with the stability its symbol says;
   - Text,etc's text labels, arrows, pointers and markers (grobs.cpp);
   - Graphic stuff/Freeze's frozen curves (graf_par.c).

   As phase_data.h does for nullclines, each window's record is what the
   core drew in it since it was last blanked: the drawing code reports what
   it draws, the front end reports a blanked window. Labels, graphic
   objects and frozen curves are kept by their id (labels, graphic objects) or slot (frozen_curves.curve[]),
   so drawing one again changes nothing, and at the end of a command a slot
   no longer in use (deleted) or moved to another window is left out; their
   content is read from the slot then. Events go out only to a client that
   subscribed, at the end of a command, one per window whose content
   changed since the one it last got.

   marks_data.cpp; nothing escapes it. */


typedef void (*MarksDataEmit)(std::string_view line);

/* what a window's event says, kept for what a client was sent (marks_data.cpp builds and compares it) */
namespace marks_sent {

struct Label {
    int id; /* the annotation's id: the page names the label by it */
    float x, y;
    std::string text, source; /* as drawn, and as written (its \{expr}s unfilled) */
    int size, font;
    TextStyle style;
    Color color;
    bool operator==(const Label &o) const
    {
        return id == o.id && x == o.x && y == o.y && text == o.text && source == o.source && size == o.size && font == o.font
               && style == o.style && color == o.color;
    }
};

struct Grob {
    int id;
    int type;
    Color color;
    float xs, ys, xe, ye;
    double size;
    bool operator==(const Grob &o) const
    {
        return id == o.id && type == o.type && color == o.color && xs == o.xs && ys == o.ys && xe == o.xe && ye == o.ye
               && size == o.size;
    }
};

/* a frozen curve's values stay those of its generation: they are read
   from frozen_curves.curve[slot] when sent */
struct Frozen {
    int slot;
    unsigned long gen;
    Color color;
    LineStyle style;
    int len;
    std::string key, name;
    bool operator==(const Frozen &o) const
    {
        return slot == o.slot && gen == o.gen && color == o.color && style == o.style && len == o.len && key == o.key
               && name == o.name;
    }
};

/* what a window's event says */
struct Content {
    std::vector<MarksShown::Equilibrium> eqs;
    std::vector<Label> labels;
    std::vector<Grob> grobs;
    std::vector<Frozen> frozen;
    bool operator==(const Content &o) const
    {
        return eqs == o.eqs && labels == o.labels && grobs == o.grobs && frozen == o.frozen;
    }
};

} // namespace marks_sent

/* What the protocol client got of one window: its last event's content. */
struct MarksClientWindow {
    marks_sent::Content sent;
    bool valid = false; /* the client got `sent` */
};
/* The protocol client's: its sink, whether it subscribed, and what each window's
   last event it got said. The front end owns it (Session::client), so it outlives a load; nothing is
   recorded or sent while the Session has none, or its emit_line is unset. */
struct MarksClient {
    MarksDataEmit emit_line = nullptr;
    bool marks_on = false, values_f32 = false;
    std::vector<MarksClientWindow> windows;
};


/* {"cmd":"data"}: for the client, whether "marks" is wanted from now on (sent for every
   window at the next update) and whether values go as base64 float32 */
void marks_data_subscribe(MarksClient &client, int on, int f32);

/* plot window pop was blanked: it shows none of its marks any more */
void marks_data_cleared(Session &s, int pop);

/* the end of a command on s: the events of every window whose marks
   changed */
void marks_data_update(Session &s);

/* the "annotations" event: every text, arrow, pointer and marker of plot
   window w, drawn or not, as the "marks" event gives them (text, arrows, markers) */
std::string annotations_json(Session &s, XppWinId w);

/* plot window w of s shows the label with this id as `text` (its \{expr} filled in) */
void marks_data_label(Session &s, XppWinId w, int id, std::string_view text);

/* plot window w of s shows graphic object with this id */
void marks_data_grob(Session &s, XppWinId w, int id);

/* plot window w of s shows frozen curve frozen_curves.curve[slot]; frozen_new:
   s's curve was just made (a new curve, even in a slot used before), in the
   window it names */
void marks_data_frozen(Session &s, XppWinId w, int slot);
void marks_data_frozen_new(Session &s, int slot);

} // namespace xpp
