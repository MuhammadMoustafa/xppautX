/* The browser front end's HTTP server, inside xppautX (xpp_http.h).
   Serve the compiled-in page (web2/dist),
   stream protocol events to it (Server-Sent Events), take its commands by
   POST, and replay what a page that (re)connects needs to draw.

   Threads: the core runs on the main thread and calls http::emit; one
   thread accepts connections, each answered on a thread of its own (see
   handle()), which pushes the page's commands into the inbox (xpp_inbox.h),
   where the core takes them; one thread copies what xppaut prints to the
   terminal and into the page's log. The
   model's folder is served as /files (xpp_files.h: listing, reading, and
   uploads streamed to a temporary file). This file includes no core header
   but those small APIs (xpp_inbox.h, xpp_files.h, xpp_log.h, xpp_io.h,
   xpp_mem.h) and xpp_http_internal.h, whose primitives (sockets, the log
   pipe, the browser) are once per platform (xpp_http_win.cpp,
   xpp_http_posix.cpp, xpp_http_linux.cpp, xpp_http_mac.cpp): the socket and
   Windows headers are theirs, so none of their names can clash with core
   names. */
#include "xpp_http.h"
#include "xpp_http_internal.h"
#include <cerrno>
#include <cstdint>
#include <cstdlib>
#include "event_registry.h"
#include "xpp_assets.h"
#include "xpp_inbox.h"
#include "xpp_files.h"
#include "json_files.h"
#include "xpp_io.h"
#include "xpp_log.h"
#include "xpp_mem.h"
#include "xpp_process.h"
#include <algorithm>
#include <array>
#include <cctype>
#include <chrono>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <ctime>
#include <memory>
#include <optional>
#include <pthread.h>
#include <thread>
#include <string>
#include <string_view>
#include <vector>
#include <sys/types.h>
#include <expected>
#include <iterator>
#include <span>
namespace xpp { namespace files { struct Put; } }

/* No exception may leave a thread: a failed allocation ends the program
   with xpp::out_of_memory_now (not out_of_memory: at_exit would wait on
   the lock this thread may hold). */

namespace xpp::http {

namespace {

constexpr const char *BAD_TOKEN = "bad token"; /* one response for every protected route with a rejected token */
constexpr int MAX_CLIENTS = 16; /* bound simultaneous event streams and their socket storage */
constexpr int MAX_WINDOWS = 32; /* bound window events retained for reconnecting pages */
constexpr size_t LOG_KEEP = 100000; /* bound printed text retained for reconnecting pages */
constexpr size_t CHUNK = 65536; /* bound each socket send and file transfer step */

/* a window's create event, replayed to a page that (re)connects */
struct WindowLine {
    std::string win; /* the window's name */
    std::string line; /* empty: a free slot */
};

/* The pages whose numbered commands are remembered (serve_cmd): one per
   open tab or window, more than MAX_CLIENTS streams can hold, so a page is
   only forgotten once it has long stopped sending. */
constexpr int MAX_PAGES = 32;
constexpr int MAX_CONNECTION_THREADS = 256; /* room for MAX_CLIENTS streams and six parallel requests per MAX_PAGES tab, plus spare sockets */
constexpr int MAX_UPLOADS = 32; /* one per MAX_PAGES tab: the page uploads its picked files sequentially */
constexpr size_t PAGE_ID_MAX = 64; /* web2's ids are 32 hex digits */

/* the last command a page numbered that reached the inbox */
struct PageCommands {
    std::string page;              /* its p=; empty: a free slot */
    unsigned long long last = 0;   /* its n= */
    unsigned long long used = 0;   /* Server::page_clock when it last sent: the oldest is forgotten first */
};

/* What the threads share, under `lock` unless said otherwise. Never
   destroyed: the connection, log and watchdog threads still run while
   exit() destroys statics (after at_exit), so it must outlive them. */
struct Server {
    std::string token;    /* set once before the threads start */
    std::string page_url; /* likewise */
    /* event streams and what a new one gets first (an empty line: none) */
    std::array<sock_t, MAX_CLIENTS> clients{};
    int nclients = 0;
    int nconnections = 0, nuploads = 0;
    std::string sticky_hello, sticky_state, sticky_ask, exit_event;
    std::string sticky_computing; /* the running command computes: until its own done */
    std::string sticky_job;       /* the number of the job the two above belong to (their `job` field) */
    std::string load_error; /* the error event of a model that did not load */
    std::string release_tag_prefix; /* start()'s links, set once before the threads start */
    bool (*is_about_link)(std::string_view) = nullptr;
    std::array<WindowLine, MAX_WINDOWS> windows;
    std::string log_text; /* the last LOG_KEEP bytes printed */
    std::array<PageCommands, MAX_PAGES> pages;
    unsigned long long page_clock = 0;
};
Server &srv = *new Server;

bool serving; /* http::active() */
pthread_mutex_t lock = PTHREAD_MUTEX_INITIALIZER;
/* Every write to an event stream holds stream_lock, never `lock` (W903): a page that reads slowly holds up the writers (the core at an
   event, the heartbeat, the first events of a new page), never a command or the watchdog, and a Stop waits for no page's reading. The
   order is stream_lock, then `lock`; a stream joins or leaves srv.clients with both. */
pthread_mutex_t stream_lock = PTHREAD_MUTEX_INITIALIZER;
/* Non-command routes and upload admission/commit are serialized; upload
   bodies use independent xpp::files::Put writers outside this mutex. */
pthread_mutex_t serve_lock = PTHREAD_MUTEX_INITIALIZER;

/* Admission and release use the server's existing counter lock. A thread
   adopts the connection slot reserved before pthread_create. */
struct RequestSlot {
    int *counter = nullptr;
    explicit RequestSlot(int *reserved = nullptr) : counter(reserved) {}
    RequestSlot(const RequestSlot &) = delete;
    RequestSlot &operator=(const RequestSlot &) = delete;
    bool acquire(int &count, int limit)
    {
        pthread_mutex_lock(&lock);
        if (count < limit) { count++; counter = &count; }
        pthread_mutex_unlock(&lock);
        return counter != nullptr;
    }
    ~RequestSlot()
    {
        if (!counter) return;
        pthread_mutex_lock(&lock);
        --*counter;
        pthread_mutex_unlock(&lock);
    }
};
pthread_t watchdog_thread;
pthread_t http_thread, log_thread;
bool saw_bye;
/* at_exit's wait after an error ends when this is set (http::release) */
bool released;
pthread_cond_t released_cond = PTHREAD_COND_INITIALIZER;

/* stream `s` is gone (stream_lock and the lock are held) */
void drop_client(sock_t s)
{
    for (int i = 0; i < srv.nclients; i++) {
        if (srv.clients[i] != s) continue;
        close_socket(s);
        srv.clients[i] = srv.clients[--srv.nclients];
        return;
    }
}

bool send_all(sock_t s, std::string_view data)
{
    const char *p = data.data();
    size_t n = data.size();
    while (n > 0) {
        const long r = send_some(s, p, n);
        if (r <= 0) return false;
        p += r;
        n -= static_cast<size_t>(r);
    }
    return true;
}

/* an event as one Server-Sent Event: its frame and the line in one gathered
   write (no copy of the line, and a small event goes out in one packet) */
bool send_event(sock_t s, std::string_view line)
{
    std::array<std::string_view, 3> part = {"data: ", line, "\n\n"};
    std::size_t k = 0;
    while (k < part.size()) {
        const long sent = send_gather(s, std::span<const std::string_view>(part).subspan(k));
        if (sent <= 0) return false;
        std::size_t r = static_cast<std::size_t>(sent);
        /* a partial write: on from where it stopped */
        while (k < part.size() && r >= part[k].size()) r -= part[k++].size();
        if (k < part.size()) part[k].remove_prefix(r);
    }
    return true;
}

/* Closing the page used to leave the program running with its port held and
   nothing to talk to, which for `xppautX model.ode` is a process the user
   never sees again. The watchdog ends it once the last page has been gone a
   while. A closed tab is not noticed until a write to it fails, and an idle
   session writes nothing, so it also sends an SSE comment as a heartbeat.

   The wait matters: a reload or a navigation drops the connection for a
   moment and the page comes back, and serve_events() then pushes a redraw.
   Only a session that has had a page at all can time out, so a slow browser
   start is not mistaken for a closed one. */
constexpr int ALONE_SECONDS = 10;

/* A page that says it is leaving (POST /leave, from web2's pagehide) is
   waited for only this long: a reload comes back within it (its new event
   stream cancels the wait), a closed tab does not. */
constexpr long LEAVE_MS = 2000;
constexpr long TICK_MS = 100;       /* the watchdog's poll */
constexpr long HEARTBEAT_MS = 2000; /* between its comments to the streams */

int had_client;
time_t alone_since;
long long leave_at; /* steady_clock ms of the last /leave, 0: none pending (the lock) */

long long now_ms()
{
    return std::chrono::duration_cast<std::chrono::milliseconds>(
        std::chrono::steady_clock::now().time_since_epoch()).count() + 1;
}

/* `write` to every stream, one that fails dropped, the lock not held while writing (stream_lock is held, so no stream joins meanwhile) */
template <class Write>
void write_streams(Write write)
{
    std::array<sock_t, MAX_CLIENTS> streams;
    pthread_mutex_lock(&lock);
    const int n = srv.nclients;
    std::copy_n(srv.clients.begin(), n, streams.begin());
    pthread_mutex_unlock(&lock);
    for (int i = 0; i < n; i++) {
        if (write(streams[i])) continue;
        pthread_mutex_lock(&lock);
        drop_client(streams[i]);
        pthread_mutex_unlock(&lock);
    }
}

/* a comment on every stream: one that is gone fails the write and is dropped
   (the first write to a closed peer can still succeed; the next fails) */
void heartbeat()
{
    pthread_mutex_lock(&stream_lock);
    write_streams([](sock_t c) { return send_all(c, ":\n\n"); }); /* a comment: the page ignores it */
    pthread_mutex_unlock(&stream_lock);
}

[[noreturn]] void end_program()
{
    /* exit() would run at_exit(), which tells the page the program is
       going and waits on the same lock from this thread: it hangs, and
       there is no page left to tell anyway. Flush what the core wrote,
       then go. */
    std::fflush(nullptr);
    end_process();
}

void *watchdog_main(void *)
{
    long long next_beat = now_ms() + HEARTBEAT_MS;
    for (;;) {
        std::this_thread::sleep_for(std::chrono::milliseconds(TICK_MS));
        pthread_mutex_lock(&lock);
        const long long now = now_ms();
        const bool beat = now >= next_beat, leaving = leave_at && now - leave_at >= LEAVE_MS;
        if (beat) next_beat = now + HEARTBEAT_MS;
        pthread_mutex_unlock(&lock);
        if (beat || leaving) heartbeat();
        if (leaving) heartbeat(); /* the page's closed stream fails on the second write */
        pthread_mutex_lock(&lock);
        if (beat) {
            if (srv.nclients > 0) alone_since = 0;
            else if (had_client && !alone_since) alone_since = time(nullptr);
            if (had_client && srv.nclients == 0 && alone_since
                && time(nullptr) - alone_since >= ALONE_SECONDS) {
                pthread_mutex_unlock(&lock);
                end_program();
            }
        }
        if (leaving) {
            if (srv.nclients == 0) {
                pthread_mutex_unlock(&lock);
                end_program();
            }
            leave_at = 0; /* another page is still connected */
        }
        pthread_mutex_unlock(&lock);
    }
    return nullptr;
}

/* the value of "key":"..." or "key":number in a flat event line (the
   events put these keys first, before any user text) */
std::optional<std::string_view> field(std::string_view line, std::string_view key)
{
    std::string pat = xpp::format("\"{}\":", key);
    size_t p = line.find(pat);
    if (p == std::string_view::npos) return std::nullopt;
    p += pat.size();
    if (p < line.size() && line[p] == '"') p++;
    size_t e = p;
    while (e < line.size() && line[e] != '"' && line[e] != ',' && line[e] != '}') e++;
    return line.substr(p, e - p);
}

/* the window table's side of a window.created or window.destroyed event (the lock is held) */
void track_window(std::string_view line, bool created, std::string_view win)
{
    int slot = -1;
    for (int i = 0; i < MAX_WINDOWS; i++)
        if (!srv.windows[i].line.empty() && srv.windows[i].win == win) slot = i;
    if (created) {
        for (int i = 0; slot < 0 && i < MAX_WINDOWS; i++)
            if (srv.windows[i].line.empty()) slot = i;
        if (slot >= 0) {
            srv.windows[slot].win = win;
            srv.windows[slot].line = line;
        }
    } else if (slot >= 0) {
        srv.windows[slot].line.clear();
    }
}

void emit_event(std::string_view line)
{
    pthread_mutex_lock(&stream_lock);
    pthread_mutex_lock(&lock);
    if (std::optional<std::string_view> ev = field(line.substr(0, 40), "ev")) {
        if (*ev == xpp::events::HELLO) srv.sticky_hello = line;
        else if (*ev == xpp::events::SESSION_STATE) srv.sticky_state = line;
        else if (*ev == xpp::events::ASK || *ev == xpp::events::JOB_COMPUTING) {
            (*ev == xpp::events::ASK ? srv.sticky_ask : srv.sticky_computing) = line;
            if (const std::optional<std::string_view> job = field(line, "job")) srv.sticky_job = *job;
        } else if (*ev == xpp::events::DONE) {
            /* only the done that ends the job those belong to: a control command's done, answered while it runs, has no job */
            if (const std::optional<std::string_view> job = field(line, "job"); job && *job == srv.sticky_job) {
                srv.sticky_ask.clear();
                srv.sticky_computing.clear();
                srv.sticky_job.clear();
            }
        }
        else if (*ev == xpp::events::SESSION_BYE) saw_bye = true;
        else if (*ev == xpp::events::SESSION_ERROR) srv.load_error = line;
        else if (*ev == xpp::events::WINDOW_CREATED || *ev == xpp::events::WINDOW_DESTROYED) {
            if (std::optional<std::string_view> win = field(line, "win")) track_window(line, *ev == xpp::events::WINDOW_CREATED, *win);
        }
    }
    pthread_mutex_unlock(&lock);
    write_streams([line](sock_t c) { return send_event(c, line); });
    pthread_mutex_unlock(&stream_lock);
}

/* a command from the page, into the inbox. Trailing blanks go and an empty
   body is ignored; a body of several lines gives several lines (a CR before
   a newline dropped), as when the core split this text itself. Called with
   the lock held: the inbox's locks nest inside it, never the other way.
   False when the inbox refused a line as busy (it stops there; *reply is
   the error event for it). */
bool push_command(std::string_view s, std::string &reply)
{
    while (!s.empty() && (s.back() == '\n' || s.back() == '\r' || s.back() == ' ')) s.remove_suffix(1);
    while (!s.empty()) {
        size_t nl = s.find('\n');
        std::string_view one = s.substr(0, nl);
        if (!one.empty() && one.back() == '\r') one.remove_suffix(1);
        if (!xpp::inbox::push(one, &reply)) return false;
        if (nl == std::string_view::npos) break;
        s.remove_prefix(nl + 1);
    }
    return true;
}

/* ---- what xppaut prints ----------------------------------------------------------- */

/* the session.log event for printed text */
std::string log_event(std::string_view text)
{
    std::string line = xpp::events::open(xpp::events::SESSION_LOG) + ",\"text\":";
    xpp::json_append_string(line, text);
    line += '}';
    return line;
}

void *log_main(void *arg)
{
    int fd = *static_cast<int *>(arg);
    constexpr size_t LOG_READ_CHUNK = 4096; /* bound each log pipe read and its emitted event */
    std::array<char, LOG_READ_CHUNK> chunk;
    xpp::guard_nothrow("in the HTTP server", [&] {
        for (;;) {
            long r = read_fd(fd, chunk.data(), chunk.size());
            if (r <= 0) break;
            std::string_view got(chunk.data(), static_cast<size_t>(r));
            pthread_mutex_lock(&lock);
            srv.log_text += got;
            size_t len = srv.log_text.size();
            if (len > LOG_KEEP) { /* keep the last lines */
                size_t cut = len - LOG_KEEP;
                while (cut < len && srv.log_text[cut - 1] != '\n') cut++;
                srv.log_text.erase(0, cut);
            }
            pthread_mutex_unlock(&lock);
            emit_event(log_event(got));
        }
    });
    return nullptr;
}

/* ---- HTTP ---------------------------------------------------------------------------- */

void reply(sock_t s, const char *status, const char *type, std::string_view body)
{
    std::string head = xpp::format("HTTP/1.1 {}\r\nContent-Type: {}\r\nContent-Length: {}\r\nCache-Control: no-store\r\n"
                                   "X-Content-Type-Options: nosniff\r\nConnection: close\r\n\r\n",
                                   status, type, body.size());
    if (send_all(s, head) && !body.empty()) send_all(s, body);
}

void reply_text(sock_t s, const char *status, const char *text) { reply(s, status, "text/plain", text); }

/* Limit refusals never drain the body. */
void refuse_connection(sock_t s, const char *reason)
{
    reply_text(s, "503 Service Unavailable", reason);
    end_sending(s);
    close_socket(s);
}

/* the query's t= is the token, compared in full and in constant time */
bool token_ok(std::string_view target)
{
    const std::string &token = srv.token;
    size_t n = token.size();
    for (size_t q = target.find('?'); q != std::string_view::npos; q = target.find('&', q + 1)) {
        std::string_view v = target.substr(q + 1);
        unsigned diff = 0;
        if (!v.starts_with("t=")) continue;
        v.remove_prefix(2);
        if (n == 0 || std::min(v.find('&'), v.size()) != n) continue;
        for (size_t i = 0; i < n; i++) diff |= static_cast<unsigned char>(v[i] ^ token[i]);
        if (!diff) return true;
    }
    return false;
}

/* the value of the query's first `key`=; nullopt when it has none */
std::optional<std::string_view> query_value(std::string_view target, std::string_view key)
{
    for (size_t q = target.find('?'); q != std::string_view::npos; q = target.find('&', q + 1)) {
        std::string_view v = target.substr(q + 1);
        if (!v.starts_with(key) || v.substr(key.size(), 1) != "=") continue;
        v.remove_prefix(key.size() + 1);
        return v.substr(0, std::min(v.find('&'), v.size()));
    }
    return std::nullopt;
}

void open_events(sock_t s)
{
    static constexpr std::string_view head = "HTTP/1.1 200 OK\r\nContent-Type: text/event-stream\r\nCache-Control: no-store\r\n\r\n";
    /* the events are many and mostly small: each goes out at once, not held
       back for the next (Nagle's algorithm) */
    set_nodelay(s);
    /* the first events and the stream's joining are one step for the other writers: none goes between them */
    pthread_mutex_lock(&stream_lock);
    std::vector<std::string> first; /* what a new page gets first, in order (an empty line: none) */
    pthread_mutex_lock(&lock);
    if (!srv.log_text.empty()) first.push_back(log_event(srv.log_text));
    first.push_back(srv.sticky_hello);
    for (const WindowLine &w : srv.windows) first.push_back(w.line);
    for (const std::string *line : {&srv.sticky_state, &srv.sticky_computing, &srv.sticky_ask, &srv.load_error, &srv.exit_event})
        first.push_back(*line);
    pthread_mutex_unlock(&lock);
    bool ok = send_all(s, head);
    for (size_t i = 0; ok && i < first.size(); i++)
        if (!first[i].empty()) ok = send_event(s, first[i]);
    pthread_mutex_lock(&lock);
    if (ok && srv.nclients < MAX_CLIENTS) {
        had_client = 1;
        alone_since = 0;
        leave_at = 0; /* a page is back: a reload, not a close */
        srv.clients[srv.nclients++] = s;
        /* the page draws its windows from scratch; a redraw would wait behind an open prompt, and with no
           window (the start screen: no model) there is nothing to redraw */
        const bool windows = std::any_of(std::begin(srv.windows), std::end(srv.windows), [](const auto &w) { return !w.line.empty(); });
        if (windows && srv.sticky_ask.empty() && srv.exit_event.empty()) {
            std::string unsent; /* a redraw the full queue refuses is not worth telling: the page has all it needs */
            push_command("{\"cmd\":\"window.redraw\"}", unsent);
        }
    } else close_socket(s);
    pthread_mutex_unlock(&lock);
    pthread_mutex_unlock(&stream_lock);
}

/* ---- a request: its head, then a body read as it comes -------------------------------- */

constexpr size_t HEAD_MAX = 8192;                   /* request line and headers */
constexpr unsigned long long CMD_MAX = 1ULL << 20;  /* Bound command allocation; file uploads use the separate /files route. */
constexpr int RECV_SECONDS = 30;                    /* a client that stops sending mid-request is dropped */
constexpr int HEAD_SECONDS = 5;  /* a whole head from accept: a browser sends its small head at once, a preconnected spare socket is closed and reopened */
constexpr int SEND_SECONDS = 10; /* a client that stops reading is dropped rather than holding its thread, or the core at an event, for ever; a page busy drawing a large plot may not read for a few seconds, and a dropped event stream loses the run's data */
/* a connection over MAX_CONNECTION_THREADS is read on the accept thread,
   for its head only (closing on an unread head loses the 503 on Windows):
   a silent one may hold up the next accept this long, never RECV_SECONDS */
constexpr int REFUSED_HEAD_SECONDS = 1; /* bound the accept thread wait when connection slots are exhausted */
/* a longer request target is refused with 414, never cut: the page's own targets (a file name with its token and query) are far
   shorter, so this is room, not a buffer; the head (HEAD_MAX) bounds the rest. An unknown method is refused with 405 */
constexpr size_t TARGET_MAX = 1023;

struct Request {
    sock_t s = INVALID_SOCK;
    long long head_deadline = 0;  /* measured from accept, including thread scheduling */
    std::array<char, HEAD_MAX + 1> head{};
    std::string method, target;
    size_t head_len = 0;           /* the head, up to and with its blank line */
    const char *body0 = nullptr;   /* body bytes that arrived with the head */
    size_t have = 0;               /* how many */
    bool has_length = false;       /* a Content-Length was sent */
    unsigned long long length = 0;
    unsigned long long consumed = 0; /* body bytes read so far */
};

int lower(int c) { return c >= 'A' && c <= 'Z' ? c + 32 : c; }

/* header `name` (lower case) of the head: its value, blanks trimmed */
std::optional<std::string> header(const Request &q, std::string_view name)
{
    size_t n = name.size(), i;
    const char *p = q.head.data(), *end = q.head.data() + q.head_len;
    while ((p = static_cast<const char *>(std::memchr(p, '\n', static_cast<size_t>(end - p)))) != nullptr) {
        p++;
        if (static_cast<size_t>(end - p) <= n || p[n] != ':') continue;
        for (i = 0; i < n && lower(static_cast<unsigned char>(p[i])) == name[i]; i++) {}
        if (i < n) continue;
        p += n + 1;
        while (p < end && (*p == ' ' || *p == '\t')) p++;
        const char *v = p;
        while (p < end && *p != '\r' && *p != '\n') p++;
        std::string_view value(v, static_cast<size_t>(p - v));
        while (!value.empty() && (value.back() == ' ' || value.back() == '\t')) value.remove_suffix(1);
        return std::string(value);
    }
    return std::nullopt;
}

/* the next blank-separated word of `rest`, whole (never cut: a caller refuses a word it does not take); false when there is none */
bool scan_word(std::string_view &rest, std::string &out)
{
    size_t i = 0;
    while (i < rest.size() && std::isspace(static_cast<unsigned char>(rest[i]))) i++;
    size_t k = i;
    while (k < rest.size() && !std::isspace(static_cast<unsigned char>(rest[k]))) k++;
    if (k == i) return false;
    out.assign(rest.substr(i, k - i));
    rest.remove_prefix(k);
    return true;
}

bool set_recv_timeout(sock_t s, int milliseconds);

/* reads the head; false when the connection is not a request worth an answer */
bool read_head(Request &q)
{
    size_t got = 0, i = 0;
    while (got < HEAD_MAX) {
        const long long left = q.head_deadline - now_ms();
        if (left <= 0 || !set_recv_timeout(q.s, static_cast<int>(left))) return false;
        const long r = receive(q.s, q.head.data() + got, static_cast<int>(HEAD_MAX - got));
        if (r <= 0) return false;
        got += static_cast<size_t>(r);
        for (i = got >= static_cast<size_t>(r) + 3 ? got - static_cast<size_t>(r) - 3 : 0; i + 4 <= got; i++)
            if (std::memcmp(q.head.data() + i, "\r\n\r\n", 4) == 0) break;
        if (i + 4 <= got) {
            q.head_len = i + 4;
            break;
        }
    }
    if (!q.head_len) return false;
    q.body0 = q.head.data() + q.head_len;
    q.have = got - q.head_len;
    /* the request line: up to its first line break, so a request line with no target does not read the first header */
    std::string_view head(q.head.data(), q.head_len);
    std::string_view line = head.substr(0, head.find_first_of("\r\n"));
    if (!scan_word(line, q.method) || !scan_word(line, q.target)) return false;
    std::optional<std::string> v = header(q, "content-length");
    q.has_length = v.has_value();
    if (q.has_length) {
        if (v->empty() || v->find_first_not_of("0123456789") != std::string::npos || v->size() > 18) q.length = ~0ULL;
        else q.length = std::strtoull(v->c_str(), nullptr, 10);
        q.consumed = q.have < q.length ? q.have : q.length;
    }
    return true;
}

/* up to n more bytes of the body */
int take(Request &q, char *buf, size_t n)
{
    const long r = receive(q.s, buf, static_cast<int>(n));
    if (r > 0) q.consumed += static_cast<unsigned long long>(r);
    return static_cast<int>(r);
}

void continue_body(Request &q)
{
    if (std::optional<std::string> v = header(q, "expect"); v && *v == "100-continue")
        send_all(q.s, "HTTP/1.1 100 Continue\r\n\r\n");
}

/* the query-less path of the target */
size_t path_len(std::string_view target) { return std::min(target.find('?'), target.size()); }

/* a %-encoded name; nullopt for a bad escape or a NUL */
std::optional<std::string> url_decode(std::string_view s)
{
    std::string out;
    for (size_t i = 0; i < s.size(); i++) {
        int c = static_cast<unsigned char>(s[i]);
        if (c == '%') {
            int h = 0;
            for (size_t j = 1; j <= 2; j++) {
                if (i + j >= s.size()) return std::nullopt;
                int d = lower(static_cast<unsigned char>(s[i + j]));
                d = d >= '0' && d <= '9' ? d - '0' : d >= 'a' && d <= 'f' ? d - 'a' + 10 : -1;
                if (d < 0) return std::nullopt;
                h = h * 16 + d;
            }
            if (h == 0) return std::nullopt;
            c = h;
            i += 2;
        }
        out += static_cast<char>(c);
    }
    return out;
}

/* A page numbers its commands (web2's HttpTransport, W124): p= its id and
   n= 1, 2, ... in the order it sends them, one at a time. A POST that
   failed without an answer (a connection the browser or the network lost)
   may have arrived all the same, and the page sends it again: a number not
   above the last one of this page that reached the inbox is answered as
   before but not pushed twice. A command with neither (a script, curl) is
   pushed as it comes. */
enum class Numbered { no, yes, bad };
constexpr size_t COMMAND_NUMBER_DIGITS = 18; /* fits an unsigned long long */

Numbered command_number(std::string_view target, std::string_view &page, unsigned long long &n)
{
    std::optional<std::string_view> p = query_value(target, "p"), num = query_value(target, "n");
    if (!p && !num) return Numbered::no;
    if (!p || !num || p->empty() || p->size() > PAGE_ID_MAX || num->empty() || num->size() > COMMAND_NUMBER_DIGITS)
        return Numbered::bad;
    for (char c : *p)
        if (!std::isalnum(static_cast<unsigned char>(c)) && c != '-' && c != '_') return Numbered::bad;
    if (num->find_first_not_of("0123456789") != std::string_view::npos) return Numbered::bad;
    page = *p;
    n = std::strtoull(std::string(*num).c_str(), nullptr, 10);
    return n > 0 ? Numbered::yes : Numbered::bad;
}

/* whether command n of `page` is new, remembering it if so (the lock is held) */
bool first_arrival(std::string_view page, unsigned long long n)
{
    PageCommands *slot = nullptr;
    for (PageCommands &p : srv.pages)
        if (p.page == page) slot = &p;
    if (!slot) { /* a free slot (used 0), else the page that sent least recently */
        slot = &srv.pages[0];
        for (PageCommands &p : srv.pages)
            if (p.used < slot->used) slot = &p;
        *slot = PageCommands{std::string(page), 0, 0};
    }
    slot->used = ++srv.page_clock;
    if (n <= slot->last) return false;
    slot->last = n;
    return true;
}

/* a numbered command the inbox refused did not arrive: the page's resend of it
   (same number) must be taken (the lock is held) */
void forget_arrival(std::string_view page, unsigned long long n)
{
    for (PageCommands &p : srv.pages)
        if (p.page == page && p.last == n) p.last = n - 1;
}

/* POST /cmd: the whole body, then into the inbox; 503 with the error event
   when the inbox is full (docs/protocol.md "Commands during a command") */
void serve_cmd(Request &q)
{
    unsigned long long n = q.has_length ? q.length : q.have;
    if (n > CMD_MAX) {
        reply_text(q.s, "413 Payload Too Large", "command too long");
        return;
    }
    std::string_view page;
    unsigned long long number = 0;
    const Numbered numbered = command_number(q.target, page, number);
    if (numbered == Numbered::bad) {
        reply_text(q.s, "400 Bad Request", "bad command number");
        return;
    }
    continue_body(q);
    std::string body(static_cast<size_t>(n), '\0');
    size_t got = q.have < n ? q.have : static_cast<size_t>(n);
    std::memcpy(body.data(), q.body0, got);
    while (got < n) {
        int r = take(q, body.data() + got, static_cast<size_t>(n) - got);
        if (r <= 0) break;
        got += static_cast<size_t>(r);
    }
    if (got < n) {
        reply_text(q.s, "400 Bad Request", "incomplete body");
        return;
    }
    std::string_view cmd(body.c_str()); /* up to a NUL, as the C string it was */
    std::string busy;
    pthread_mutex_lock(&lock);
    if (numbered == Numbered::no || first_arrival(page, number)) {
        const bool taken = !srv.exit_event.empty() || push_command(cmd, busy);
        if (!taken && numbered == Numbered::yes) forget_arrival(page, number);
        /* an answer the inbox refused leaves its ask open */
        if (taken && cmd.find("\"cmd\":\"answer\"") != std::string_view::npos) srv.sticky_ask.clear();
    }
    pthread_mutex_unlock(&lock);
    if (!busy.empty()) reply(q.s, "503 Service Unavailable", "application/json", busy);
    else reply(q.s, "204 No Content", "text/plain", {});
}

/* POST /leave?t=TOKEN: the page is going away (a beacon from pagehide).
   The watchdog ends the program unless a page has connected again by
   LEAVE_MS later. */
void serve_leave(Request &q)
{
    pthread_mutex_lock(&lock);
    leave_at = now_ms();
    pthread_mutex_unlock(&lock);
    reply(q.s, "204 No Content", "text/plain", {});
}

const char *files_status(int st)
{
    switch (st) {
    case XPP_FILES_BAD_NAME: return "400 Bad Request";
    case XPP_FILES_NOT_FOUND: return "404 Not Found";
    case XPP_FILES_REFUSED: return "403 Forbidden";
    case XPP_FILES_TOO_LARGE: return "413 Payload Too Large";
    case XPP_FILES_BUSY: return "409 Conflict";
    default: return "500 Internal Server Error";
    }
}

/* the file at name (xpp::files::open's name), sent whole; false when it could not be opened (the reply says why) or the send failed */
/* an opened file (xpp::files::open or open_download's status and file) sent whole; false when it could not be opened (the reply says why)
   or the send failed */
bool send_opened(sock_t s, int st, FILE *raw, unsigned long long size)
{
    if (st != XPP_FILES_OK) {
        reply_text(s, files_status(st), xpp::files::status_text(st));
        return false;
    }
    if (!raw) {
        reply_text(s, "500 Internal Server Error", "the file could not be opened");
        return false;
    }
    xpp::UniqueFile fp(raw);
    std::string head = xpp::format("HTTP/1.1 200 OK\r\nContent-Type: application/octet-stream\r\nContent-Length: {}\r\n"
                                   "Cache-Control: no-store\r\nX-Content-Type-Options: nosniff\r\nConnection: close\r\n\r\n",
                                   size);
    bool ok = send_all(s, head);
    std::vector<char> buf(CHUNK);
    size_t n;
    while (ok && (n = std::fread(buf.data(), 1, buf.size(), fp.get())) > 0) ok = send_all(s, {buf.data(), n});
    return ok;
}

/* PUT /files/NAME: the body streams into a temporary file that becomes
   NAME only once all of it arrived (xpp_files.h); xpp_files decides
   whether it may land now, as for the protocol's `file` put (refused
   while a computation runs, 409) */
void put_file(Request &q, const std::string &name)
{
    xpp::files::Put *put;
    unsigned long long left, size;
    std::string sha;
    if (!q.has_length) {
        reply_text(q.s, "411 Length Required", "a Content-Length is required");
        return;
    }
    if (q.length > XPP_FILES_CAP) { /* refused before a byte of the body is read */
        reply_text(q.s, "413 Payload Too Large", xpp::files::status_text(XPP_FILES_TOO_LARGE));
        return;
    }
    pthread_mutex_lock(&serve_lock);
    int st = xpp::files::put_begin(name, XPP_FILES_CAP, put);
    pthread_mutex_unlock(&serve_lock);
    if (st != XPP_FILES_OK) {
        reply_text(q.s, files_status(st), xpp::files::status_text(st));
        return;
    }
    continue_body(q);
    left = q.length;
    {
        size_t first = q.have < left ? q.have : static_cast<size_t>(left);
        st = xpp::files::put_write(*put, {q.body0, first});
        left -= first;
    }
    std::vector<char> buf(CHUNK);
    while (st == XPP_FILES_OK && left > 0) {
        int r = take(q, buf.data(), static_cast<size_t>(left < CHUNK ? left : CHUNK));
        if (r <= 0) break; /* cut short, or the client stopped sending */
        st = xpp::files::put_write(*put, {buf.data(), static_cast<size_t>(r)});
        left -= static_cast<unsigned long long>(r);
    }
    if (st != XPP_FILES_OK || left > 0) {
        xpp::files::put_abort(put);
        if (st != XPP_FILES_OK) reply_text(q.s, files_status(st), xpp::files::status_text(st));
        else reply_text(q.s, "400 Bad Request", "incomplete body");
        return;
    }
    pthread_mutex_lock(&serve_lock);
    st = xpp::files::put_commit(put, size, sha);
    pthread_mutex_unlock(&serve_lock);
    if (st != XPP_FILES_OK) {
        reply_text(q.s, files_status(st), xpp::files::status_text(st));
        return;
    }
    /* the name passed xpp::files::name_ok: no quote, backslash or control character */
    reply(q.s, "200 OK", "application/json",
          xpp::format("{{\"name\":\"{}\",\"size\":{},\"sha256\":\"{}\"}}", name, size, sha));
}

/* /files (the listing), /files/NAME (GET, PUT): docs/protocol.md "Files" */
void serve_files(Request &q)
{
    size_t n = path_len(q.target);
    if (n == 6 || (n == 7 && q.target[6] == '/')) {
        if (q.method == "GET") {
            const auto result = xpp::files::command("list", nullptr, nullptr);
            reply(q.s, !result.error ? "200 OK" : "500 Internal Server Error", "application/json",
                  !result.error ? xpp::json::files_json(result) : xpp::json::file_event("list", result));
        }
        else reply_text(q.s, "405 Method Not Allowed", "GET only");
        return;
    }
    std::optional<std::string> name = url_decode(std::string_view(q.target).substr(7, n - 7));
    if (!name || !xpp::files::name_ok(name->c_str())) {
        reply_text(q.s, files_status(XPP_FILES_BAD_NAME), xpp::files::status_text(XPP_FILES_BAD_NAME));
        return;
    }
    if (q.method == "GET") {
        FILE *raw = nullptr;
        unsigned long long size = 0;
        const int st = xpp::files::open(*name, raw, size);
        send_opened(q.s, st, raw, size);
    }
    else if (q.method == "PUT") put_file(q, *name);
    else reply_text(q.s, "405 Method Not Allowed", "GET or PUT");
}

/* GET /download/NAME: the one file a browser save wrote (xpp::files::offer_download), sent once: its scratch folder goes after it
   was sent whole. Only the pending name is served, so the route reads nothing else (token checked, as /files is). */
void serve_download(Request &q)
{
    const size_t n = path_len(q.target);
    std::optional<std::string> name = url_decode(std::string_view(q.target).substr(10, n - 10));
    if (q.method != "GET") {
        reply_text(q.s, "405 Method Not Allowed", "GET only");
        return;
    }
    if (!name || !xpp::files::name_ok(name->c_str())) {
        reply_text(q.s, "404 Not Found", "no such download");
        return;
    }
    FILE *raw = nullptr;
    unsigned long long size = 0;
    const int st = xpp::files::open_download(*name, raw, size);
    if (send_opened(q.s, st, raw, size)) xpp::files::download_done();
}

/* a bookmark of an old path, /v2/ (web2 moved to / at T17) or /v1/ (the
   classic page, removed at T18): redirect it to the same path under /,
   keeping the query string (the token). */
void redirect(sock_t s, std::string_view location)
{
    send_all(s, xpp::format("HTTP/1.1 302 Found\r\nLocation: {}\r\nContent-Length: 0\r\nCache-Control: no-store\r\n"
                            "Connection: close\r\n\r\n",
                            location));
}

/* the target is at most TARGET_MAX here (handle refuses a longer one), so a path or location taken from it is never cut */
void serve_asset(Request &q)
{
    std::string_view target = q.target;
    size_t query = target.find('?');
    std::string path(target.substr(0, path_len(target)));
    if (path == "/v1" || path.starts_with("/v1/") || path == "/v2" || path.starts_with("/v2/")) {
        std::string_view rest = path.size() > 3 && path[3] == '/' ? std::string_view(path).substr(4) : "";
        std::string location =
            xpp::format("/{}{}", rest, query == std::string_view::npos ? std::string_view() : target.substr(query));
        redirect(q.s, location);
        return;
    }
    if (path == "/index.html") path = "/";
    for (const auto &a : xpp::web_assets) {
        if (path != a.path) continue;
        reply(q.s, "200 OK", a.type, {reinterpret_cast<const char *>(a.data.data()), a.data.size()});
        return;
    }
    reply_text(q.s, "404 Not Found", "not found");
}

bool set_recv_timeout(sock_t s, int milliseconds)
{
    return set_timeout(s, Timeout::receive, milliseconds);
}

/* A request refused before its body was read (a bad token, a bad name)
   still has the body coming: closing on unread data resets the connection,
   and the client may lose the answer. A small rest is read and dropped
   first; a large one (an upload over the cap) is not waited for. */
constexpr unsigned long long DRAIN_MAX = 1ULL << 20; /* drain only small refused bodies so their error reply survives */
constexpr int DRAIN_SECONDS = 2; /* a refused small body gets only a short wait to preserve its error reply */
void drain(Request &q)
{
    std::array<char, 4096> buf;
    if (!q.has_length || q.length == ~0ULL || q.consumed >= q.length) return;
    unsigned long long left = q.length - q.consumed;
    if (left > DRAIN_MAX) return;
    if (!set_recv_timeout(q.s, DRAIN_SECONDS * 1000)) return;
    while (left > 0) {
        int r = take(q, buf.data(), left < buf.size() ? static_cast<size_t>(left) : buf.size());
        if (r <= 0) break;
        left -= static_cast<unsigned long long>(r);
    }
}

/* One connection, on its own thread (http_main): reading its head may
   wait up to HEAD_SECONDS, since a browser opens connections it sends
   nothing on yet (a preconnect, a spare socket), and that wait must not
   hold up the next request: with one thread doing it all, an Abort POSTed
   meanwhile waited the old 30 s while the run went on (T25). A command is
   pushed as soon as it has arrived; other routes and upload admission and
   commit are serialized, but admitted upload bodies stream independently.
   The page keeps its commands in order by sending
   the next one once the last was answered (web2's HttpTransport), and
   numbers them so that one sent again is not taken twice (serve_cmd). */
void handle(sock_t s, bool connection_limited, long long head_deadline)
{
    std::unique_ptr<Request> q = std::make_unique<Request>();
    q->s = s;
    q->head_deadline = head_deadline;
    if (!read_head(*q) || !set_recv_timeout(s, RECV_SECONDS * 1000)) {
        close_socket(s);
        return;
    }
    const bool command = q->method == "POST" && q->target.starts_with("/cmd");
    size_t n = path_len(q->target);
    const bool events = q->method == "GET" && q->target.starts_with("/events");
    const bool leave = q->method == "POST" && q->target.starts_with("/leave");
    const bool files = n >= 6 && q->target.starts_with("/files") && (n == 6 || q->target[6] == '/');
    const bool download = q->method == "GET" && q->target.starts_with("/download/");
    /* Static page assets are public; every protected route authenticates
       before validation, admission, serialization, or any body read. */
    if ((command || events || leave || files || download) && !token_ok(q->target)) {
        reply_text(s, "403 Forbidden", BAD_TOKEN);
        if (!connection_limited) drain(*q);
        close_socket(s);
        return;
    }
    if (connection_limited) {
        refuse_connection(s, "connection limit reached");
        return;
    }
    const bool upload = q->method == "PUT" && n > 7 && q->target.starts_with("/files/");
    RequestSlot upload_slot;
    if (upload) {
        if (!upload_slot.acquire(srv.nuploads, MAX_UPLOADS)) {
            refuse_connection(s, "upload limit reached");
            return; /* no drain: a refused upload's body is never read */
        }
    }
    const bool serial = !command && !upload;
    if (serial) pthread_mutex_lock(&serve_lock);
    if (q->target.size() > TARGET_MAX) {
        reply_text(s, "414 URI Too Long", "address too long");
    } else if (q->has_length && q->length == ~0ULL) {
        reply_text(s, "400 Bad Request", "bad Content-Length");
    } else if (events) {
        open_events(s);
        pthread_mutex_unlock(&serve_lock);
        return;
    } else if (leave) {
        serve_leave(*q);
    } else if (command) {
        serve_cmd(*q);
    } else if (files) {
        serve_files(*q);
    } else if (download) {
        serve_download(*q);
    } else if (q->method == "GET") {
        serve_asset(*q);
    } else reply(s, "405 Method Not Allowed", "text/plain", {});
    drain(*q);
    if (serial) pthread_mutex_unlock(&serve_lock);
    close_socket(s);
}

void answer_connection(sock_t s, bool connection_limited, long long head_deadline)
{
    xpp::guard_nothrow("in the HTTP server", [&] { handle(s, connection_limited, head_deadline); });
}

struct Connection {
    sock_t s;
    long long head_deadline;
};

void *connection_main(void *arg)
{
    RequestSlot connection_slot(&srv.nconnections);
    std::unique_ptr<Connection> connection(static_cast<Connection *>(arg));
    answer_connection(connection->s, false, connection->head_deadline);
    return nullptr;
}


sock_t listener = INVALID_SOCK;

void *http_main(void *)
{
    pthread_attr_t detached;
    pthread_t t;
    pthread_attr_init(&detached);
    pthread_attr_setdetachstate(&detached, PTHREAD_CREATE_DETACHED);
    for (;;) {
        sock_t s = accept_connection(listener);
        if (s == INVALID_SOCK) continue;
        const long long accepted_at = now_ms();
        no_inherit_socket(s);
        if (!set_recv_timeout(s, RECV_SECONDS * 1000) || !set_timeout(s, Timeout::send, SEND_SECONDS * 1000)) {
            close_socket(s); /* never serve with an unbounded socket if option a timeout failed */
            continue;
        }
        RequestSlot slot;
        if (!slot.acquire(srv.nconnections, MAX_CONNECTION_THREADS)) {
            answer_connection(s, true, accepted_at + REFUSED_HEAD_SECONDS * 1000); /* head only: no thread, route or body */
            continue;
        }
        std::unique_ptr<Connection> connection;
        xpp::guard_nothrow("in the HTTP server", [&] { connection = std::make_unique<Connection>(Connection{s, accepted_at + HEAD_SECONDS * 1000}); });
        if (pthread_create(&t, &detached, connection_main, connection.get()) != 0) {
            refuse_connection(s, "cannot start request thread");
        } else {
            connection.release(); /* connection_main owns the socket and deadline */
            slot.counter = nullptr; /* connection_main now owns the reservation */
        }
    }
    return nullptr;
}

/* the model stopped: say so in the page. After an error (no bye) keep
   serving so the page can show what xppaut printed. */
void at_exit()
{
    constexpr int EXIT_LOG_GRACE_MS = 200; /* let the log pipe's last output reach the page before exit */
    std::fflush(stdout);
    std::fflush(stderr);
    std::this_thread::sleep_for(std::chrono::milliseconds(EXIT_LOG_GRACE_MS));
    xpp::guard_nothrow("in the HTTP server", [&] {
        std::string line = xpp::format("{},\"code\":{}}}", xpp::events::open(xpp::events::EXIT), saw_bye ? 0 : 1);
        pthread_mutex_lock(&lock);
        srv.exit_event = line;
        pthread_mutex_unlock(&lock);
        emit_event(line);
    });
    pthread_mutex_lock(&lock);
    bool done = saw_bye || released; /* released: the window showing the page is closed */
    pthread_mutex_unlock(&lock);
    if (done) return;
    if (xpp::log_settings.terminal != nullptr) {
        static constexpr std::string_view msg =
            "xppautX: the model stopped; the page shows what it printed. Ctrl+C (or closing its window) quits.\n";
        xpp::print(xpp::log_settings.terminal, "{}", msg);
    }
    /* until Ctrl+C, or until the window showing the page is closed */
    pthread_mutex_lock(&lock);
    while (!released) pthread_cond_wait(&released_cond, &lock);
    pthread_mutex_unlock(&lock);
}

/* the token is 128 random bits from the system's source; XPP_HTTP_FAIL_TOKEN makes that source fail, for webcheck's and modecheck's
   check that the server then does not start (the way XPP_STORAGE_FAIL_GROW reaches a full store) */
xpp::Result<> make_token()
{
    static constexpr std::string_view hex = "0123456789abcdef";
    constexpr size_t TOKEN_BYTES = 16; /* 128 random bits authenticate local browser requests */
    std::array<unsigned char, TOKEN_BYTES> bytes{};
    if (std::getenv("XPP_HTTP_FAIL_TOKEN") || !random_bytes(bytes))
        return xpp::fail("the HTTP server", "the system's random source failed, so no token can be made and the server does not start");
    std::string token;
    for (unsigned char b : bytes) {
        token += hex[b >> 4];
        token += hex[b & 15];
    }
    srv.token = token;
    return {};
}

/* the listening socket, on this machine only; its port, or -1 */
int listen_on(int port)
{
    int bound = 0;
    listener = listen_loopback(port, bound);
    return listener == INVALID_SOCK ? -1 : bound;
}

/* the "XPP: http://..." line tools and the VS Code extension read: stdout until the log pipe takes it, then the terminal */
void print_address(const char *page_url)
{
    FILE *out = serving && xpp::log_settings.terminal != nullptr ? xpp::log_settings.terminal : stdout;
    xpp::print(out, "XPP: {}\n", page_url);
    std::fflush(out);
}

std::array<int, 2> log_pipe;

void start_serving(int got, bool show, bool open)
{
    srv.page_url = xpp::format("http://127.0.0.1:{}/?t={}", got, srv.token);
    if (show) print_address(srv.page_url.c_str());

    if (make_log_pipe(log_pipe)) {
        no_inherit_fd(log_pipe[0]);
        no_inherit_fd(log_pipe[1]);
        /* the terminal's own stderr, kept before the page takes it, for what
           xpp_log sends it: WARN, ERROR, and all at --verbose; without the
           pipe stderr stays the terminal and needs no copy */
        if (const int terminal_fd = dup_fd(xpp::files::stream_fd(stderr)); terminal_fd >= 0) {
            no_inherit_fd(terminal_fd);
            FILE *terminal = fdopen(terminal_fd, "w");
            if (terminal != nullptr) setvbuf(terminal, nullptr, _IONBF, 0);
            xpp::log_set_terminal(terminal);
        }
        dup2_fd(log_pipe[1], xpp::files::stream_fd(stdout));
        dup2_fd(log_pipe[1], xpp::files::stream_fd(stderr));
        setvbuf(stdout, nullptr, _IONBF, 0);
        setvbuf(stderr, nullptr, _IONBF, 0);
        pthread_create(&log_thread, nullptr, log_main, &log_pipe[0]);
    }
    serving = true;
    pthread_create(&http_thread, nullptr, http_main, nullptr);
    pthread_create(&watchdog_thread, nullptr, watchdog_main, nullptr);
    atexit(at_exit);
    if (open && !xpp::process::open_with_system(srv.page_url).has_value()) xpp::log(XPP_LOG_WARN, "open {} in a browser\n", srv.page_url);
}

} // namespace

/* ---- the API ---------------------------------------------------------------------- */

xpp::Result<> open_release_page(std::string_view url)
{
    const std::string_view PREFIX = srv.release_tag_prefix;
    constexpr size_t URL_LIMIT = 256; /* a release tag page needs no long query or fragment */
    const auto refused = [] {
        return xpp::fail("update check", "release URL refused", xpp::Place{"Check for updates", 1});
    };
    if (PREFIX.empty() || url.size() > URL_LIMIT || !url.starts_with(PREFIX)) return refused();
    const std::string_view tail = url.substr(PREFIX.size());
    /* One tag segment only: no assets or other release routes. Strict path alphabet: no shell quotes, escapes, query, fragment, traversal or program scheme. */
    if (tail.empty() || tail == "." || tail.find("..") != std::string_view::npos) return refused();
    for (char c : tail)
        if (!((c >= 'a' && c <= 'z') || (c >= 'A' && c <= 'Z') || (c >= '0' && c <= '9')
              || c == '.' || c == '-' || c == '_')) return refused();
    if (!xpp::process::open_with_system(url).has_value())
        return xpp::fail("update check", "the system browser could not open", xpp::Place{"Check for updates", 1});
    return {};
}

xpp::Result<> open_about_link(std::string_view url)
{
    /* exactly one of the About links' targets, never a URL of the caller's making */
    if (!srv.is_about_link || !srv.is_about_link(url))
        return xpp::fail("About", "link refused", xpp::Place{"About", 1});
    if (!xpp::process::open_with_system(url).has_value())
        return xpp::fail("About", "the system browser could not open", xpp::Place{"About", 1});
    return {};
}

bool active() { return serving; }

void emit(std::string_view line)
{
    xpp::guard_nothrow("in the HTTP server", [&] { emit_event(line); });
}

void release()
{
    pthread_mutex_lock(&lock);
    released = true;
    pthread_cond_broadcast(&released_cond);
    pthread_mutex_unlock(&lock);
}

bool said_bye()
{
    pthread_mutex_lock(&lock);
    const bool bye = saw_bye;
    pthread_mutex_unlock(&lock);
    return bye;
}

const char *url() { return srv.page_url.c_str(); }

void show(bool open)
{
    print_address(srv.page_url.c_str());
    if (open) {
        xpp::guard_nothrow("in the HTTP server", [&] {
            if (!xpp::process::open_with_system(srv.page_url).has_value()) xpp::log(XPP_LOG_WARN, "open {} in a browser\n", srv.page_url);
        });
    }
}

bool start(int port, bool show, bool open, const OpenableLinks &links)
{
    if (!start_sockets()) return false;
    /* the token first: a server that cannot make one never opens its port */
    if (xpp::Result<> made = make_token(); !made) {
        xpp::log(XPP_LOG_ERROR, "{}\n", made.error().text());
        return false;
    }
    srv.release_tag_prefix = links.release_tag_prefix;
    srv.is_about_link = links.is_about_link;
    int got = listen_on(port);
    if (got < 0 && port != 0) got = listen_on(0); /* taken: any free port */
    if (got < 0) {
        xpp::log(XPP_LOG_ERROR, "xppautX: cannot open a port on 127.0.0.1\n");
        return false;
    }
    xpp::guard_nothrow("in the HTTP server", [&] { start_serving(got, show, open); });
    return true;
}

} // namespace xpp::http
