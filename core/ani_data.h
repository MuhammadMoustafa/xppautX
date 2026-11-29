#pragma once

#include <chrono>
#include <string>
#include <string_view>

#include "ani_state.h"


namespace xpp {
struct Session; /* session.h */

/* The animation as data: the "ani" "frame" event (docs/protocol.md "The
   animation as data", docs/ui-v2.md event 10), for a front end that draws
   the frames itself.

   aniparse.cpp reports every primitive of the frame it draws, in unit
   coordinates of the animation's `dimension` box (u 0 at xlo, 1 at xhi; v
   0 at ylo, 1 at yhi: y up, as the .ani language has it), not clamped: a
   primitive the .ani puts outside the box lies outside [0,1]. Colors are
   colors (colormap.h), said in the event as the color type's text.
   Line widths and a comet's dots are in pixels.

   The finished frame goes to a client that subscribed at once, or when
   frames come faster than 25 a second (Go, Fly) the latest one waits for
   the next that may go, and for the end of the command at the latest.

   ani_data.cpp; nothing escapes it. */

typedef void (*AniDataEmit)(std::string_view line);

/* The protocol client's: its sink, whether it subscribed, and whether and when it
   got the last frame. The front end owns it (Session::client), so it outlives a load;
   nothing is recorded or sent while the Session has none, or its emit_line is unset. */
struct AniClient {
    AniDataEmit emit_line = nullptr;
    bool subscribed = false;
    bool unsent = false; /* the Session's frame has not gone to the client */
    std::chrono::steady_clock::time_point last_sent;
    bool sent_once = false;
};

/* {"cmd":"data"} with or without "ani": the last frame s drew goes at the
   end of that command */
void ani_data_subscribe(AniClient &client, const Session &s, int on);

/* the end of a command on s: the frame that has not gone yet */
void ani_data_update(const Session &s);

/* another animation was loaded in s (or another model): the frame drawn so
   far is not one of it */
void ani_data_forget(Session &s);

/* a frame of s's animation, primitive by primitive */
void ani_data_begin(Session &s);
void ani_data_line(Session &s, double u1, double v1, double u2, double v2, const Color &color, double thick);
/* corners in either order */
void ani_data_rect(Session &s, double u1, double v1, double u2, double v2, const Color &color, double thick, int fill);
/* radius r of the .ani along u (r / (xhi-xlo)) and along v (r / (yhi-ylo)) */
void ani_data_circle(Session &s, double u, double v, double ru, double rv, const Color &color, double thick, int fill);
void ani_data_ellipse(Session &s, double u, double v, double ru, double rv, const Color &color, double thick, int fill);
/* a filled circle of r pixels */
void ani_data_dot(Session &s, double u, double v, int r, const Color &color);
/* text from its baseline's left end; size 0..4, font 0 roman, 1 symbol */
void ani_data_text(Session &s, double u, double v, std::string_view text, const Color &color, int size, int font);

typedef struct {
    int pos, rows;      /* the stored row drawn (vcr.pos), of how many */
    double t;           /* the time of the frame */
    int speed, skip;    /* ms between frames of Go, rows per step */
    double xlo, ylo, xhi, yhi; /* the dimension box */
    int w, h;           /* the core's pixel size of the window (vcr.wid, vcr.hgt) */
} AniDataFrame;

void ani_data_end(Session &s, const AniDataFrame *f);

} // namespace xpp
