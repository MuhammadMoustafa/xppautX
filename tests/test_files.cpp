/* xpp_files: what the page may read and write in the model's folder
   (docs/ui-v2.md section 4). A name that slips through reaches a file
   outside the folder; an upload cut short or over the cap must leave
   nothing behind. tools/webcheck.py checks the same through HTTP, and
   tools/servercheck.py through the protocol's `file` command. */
#include "xpptest.h"
#include "xpp_mem.h"
#include "xpp_files.h"
#include "xpp_files_internal.h" /* IWYU pragma: keep (xpp_files.h is the public face; the implementation needs its internals) */
#include "xpp_io.h"
#include "xpp_log.h"
#include "json_files.h"
#include "snapx.h"
#include "odex.h"
#include "xpp_sha256.h"
#include "xpp_error.h"

#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <filesystem>
#include <string>
#include <string_view>
#include <latch>
#include <thread>

#include <dirent.h>
#include <sys/stat.h>
#include <errno.h>
#include <optional>
#include <span>
#include <system_error>
#include <utility>
#include <vector>
namespace xpp { namespace files { struct Put; } }
#ifdef _WIN32
#include <direct.h>
#include <process.h>
#include <io.h>
#include <cerrno>
#else
#include <unistd.h>
#endif

namespace {

std::string sha_of(const void *p, size_t n)
{
    xpp::Sha256 c;
    c.update(p, n);
    return c.hex();
}

/* the names in the current folder, hidden ones included */
std::string folder()
{
    std::string all;
    DIR *d = opendir(".");
    while (struct dirent *e = d ? readdir(d) : nullptr) {
        if (!std::strcmp(e->d_name, ".") || !std::strcmp(e->d_name, "..")) continue;
        if (!all.empty()) all += ' ';
        all += e->d_name;
    }
    if (d) closedir(d);
    return all;
}

std::string slurp(const char *name)
{
    std::string s;
    std::FILE *f = std::fopen(name, "rb");
    int c;
    while (f && (c = std::fgetc(f)) != EOF) s += static_cast<char>(c);
    if (f) std::fclose(f);
    return s;
}

std::string last_event;
void keep(std::string_view line) { last_event = line; }

} // namespace

/* W951: several threads (several xppautX processes do the same) making a fresh model folder's .xppautx at once: each call
   succeeds and the folder is there. The second of two racing calls used to fail on the exclusive create of a .gitignore
   (EEXIST), which the folder no longer holds. */
static void check_model_state_race()
{
    xpp::TempDir t;
    CHECK(!t.path().empty());
    constexpr int rounds = 40;
    constexpr int racers = 8;
    for (int round = 0; round < rounds; round++) {
        const std::string model = t.path() + "/race-" + std::to_string(round);
        std::filesystem::create_directories(model);
        std::latch start(racers); /* every thread waits here, so they all reach the folder's first use together */
        std::vector<std::thread> pool;
        std::vector<char> made(racers, 0);
        for (int i = 0; i < racers; i++)
            pool.emplace_back([&start, &made, &model, i] {
                start.arrive_and_wait();
                made[i] = xpp::files::model_state_dir(model).has_value() ? 1 : 0;
            });
        for (std::thread &th : pool) th.join();
        for (int i = 0; i < racers; i++) CHECK(made[i] != 0);
        CHECK(xpp::files::is_dir(model + "/.xppautx") && !xpp::files::exists(model + "/.xppautx/.gitignore"));
    }
}

/* the model's log is shared: a process that opens it while another holds it appends to it; the first to open it
   with no other holder empties it (flock and LockFileEx belong to the open file, so two opens here act as two processes) */
static void check_shared_log()
{
    xpp::TempDir t;
    CHECK(!t.path().empty());
    const std::string file = t.path() + "/xppautx.log";
    if (FILE *old = std::fopen(file.c_str(), "w")) {
        std::fputs("previous run\n", old);
        std::fclose(old);
    }
    const int a = xpp::files::open_shared_log_fd(file.c_str()); /* alone: empties the previous run's log */
    CHECK(a >= 0);
    FILE *fa = a >= 0 ? fdopen(a, "a") : nullptr;
    CHECK(fa != nullptr);
    if (fa) {
        std::fputs("line from A\n", fa);
        std::fflush(fa);
    }
    /* A has written its line; B opens while A still holds the log, so B must append, not empty it */
    const int b = xpp::files::open_shared_log_fd(file.c_str());
    CHECK(b >= 0);
    FILE *fb = b >= 0 ? fdopen(b, "a") : nullptr;
    CHECK(fb != nullptr);
    if (fb) {
        std::fputs("line from B\n", fb);
        std::fflush(fb);
    }
    if (fa) std::fclose(fa);
    if (fb) std::fclose(fb);
    std::string logged;
    CHECK(xpp::read_bytes(file, logged) && logged == "line from A\nline from B\n");
    /* with no other holder left, the next open empties it */
    const int c = xpp::files::open_shared_log_fd(file.c_str());
    CHECK(c >= 0);
    if (FILE *fc = c >= 0 ? fdopen(c, "a") : nullptr) std::fclose(fc);
    CHECK(xpp::read_bytes(file, logged) && logged.empty());
}

/* a model folder's .xppautx (W791): made on need with nothing else in it, scratch folders in its tmp, swept when stale, a read-only folder and a
   link where it belongs named as errors, and the log in it */
static void check_model_state()
{
    xpp::TempDir t;
    CHECK(!t.path().empty());
    const std::string model = t.path() + "/model";
    std::filesystem::create_directories(model);
    CHECK(!xpp::files::exists(model + "/.xppautx")); /* nothing makes it until something needs it */
    const auto made = xpp::files::make_temp_dir(model);
    CHECK(made.has_value());
    if (!made) return;
    CHECK(made->find("/.xppautx/tmp/xppautoX-") != std::string::npos);
    CHECK(xpp::files::is_dir(*made));
    CHECK(!xpp::files::exists(model + "/.xppautx/.gitignore"));
    xpp::files::remove_temp_dir(*made);
    CHECK(!xpp::files::exists(*made) && xpp::files::is_dir(model + "/.xppautx/tmp"));
    /* a folder left by a killed run goes at the next start; a live one's stays */
    std::filesystem::create_directories(model + "/.xppautx/tmp/xppautoX-999999999-0");
    std::filesystem::create_directories(model + "/.xppautx/tmp/xppautoX-" + std::to_string(getpid()) + "-5");
    xpp::files::cleanup_stale_temp_dirs(model);
    CHECK(!xpp::files::exists(model + "/.xppautx/tmp/xppautoX-999999999-0"));
    CHECK(xpp::files::exists(model + "/.xppautx/tmp/xppautoX-" + std::to_string(getpid()) + "-5"));
    /* with no model folder the scratch is the system's */
    const auto system = xpp::files::make_temp_dir();
    CHECK(system && system->find(".xppautx") == std::string::npos);
    if (system) xpp::files::remove_temp_dir(*system);
    /* the log goes into the folder */
    CHECK(xpp::log_to_model_folder(model).has_value());
    xpp::log(XPP_LOG_ERROR, "into the model folder\n");
    CHECK(xpp::log_open_file(""));
    std::string logged;
    CHECK(xpp::read_bytes(model + "/.xppautx/xppautx.log", logged) && logged.find("into the model folder") != std::string::npos);
#ifndef _WIN32
    /* a link where .xppautx belongs is refused, never followed; a read-only folder is an error naming it */
    const std::string linked = t.path() + "/linked", elsewhere = t.path() + "/elsewhere";
    std::filesystem::create_directories(linked);
    std::filesystem::create_directories(elsewhere);
    std::filesystem::create_directory_symlink(elsewhere, linked + "/.xppautx");
    const auto refused = xpp::files::make_temp_dir(linked);
    CHECK(!refused && !std::filesystem::exists(elsewhere + "/tmp"));
    const std::string closed = t.path() + "/closed";
    std::filesystem::create_directories(closed);
    std::filesystem::permissions(closed, std::filesystem::perms::owner_read | std::filesystem::perms::owner_exec, std::filesystem::perm_options::replace);
    if (access(closed.c_str(), W_OK) != 0) { /* root writes anywhere: the check needs a folder the user cannot write */
        const auto denied = xpp::files::make_temp_dir(closed);
        CHECK(!denied && denied.error().what.find(closed) != std::string::npos);
        CHECK(!std::filesystem::exists(closed + "/.xppautx"));
        CHECK(!xpp::log_to_model_folder(closed));
    }
    std::filesystem::permissions(closed, std::filesystem::perms::owner_all, std::filesystem::perm_options::replace);
#endif
}

TEST_CASE("test_files")
{
    /* SHA-256 against FIPS 180-4's examples */
    CHECK_STR(sha_of("", 0).c_str(), "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855");
    CHECK_STR(sha_of("abc", 3).c_str(), "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad");
    {
        const char *m = "abcdbcdecdefdefgefghfghighijhijkijkljklmklmnlmnomnopnopq";
        CHECK_STR(sha_of(m, std::strlen(m)).c_str(), "248d6a61d20638b8e5c026930c3e6039a33ce45964ff2167f6ecedd419db06c1");
        std::string million(1000000, 'a');
        xpp::Sha256 c; /* in uneven pieces: the block boundary handling */
        for (size_t i = 0; i < million.size(); i += 777)
            c.update(million.data() + i, i + 777 <= million.size() ? 777 : million.size() - i);
        CHECK_STR(c.hex().c_str(), "cdc76e5c9914fb9281a1c7e284d73e67f1809a48a497200e046d39ccc7112cd0");
    }

    /* W220: make_dirs on an absolute path (a drive on Windows) with mixed separators, whatever the working folder's drive */
    {
        xpp::TempDir t;
        const std::string deep = t.path() + "/one\\two/three";
        CHECK(xpp::files::make_dirs(deep));
        CHECK(xpp::files::is_dir(deep));
        CHECK(xpp::files::make_dirs(deep)); /* already there */
        CHECK(std::filesystem::remove_all(t.path()) > 0); /* This test owns every nested folder. */
    }

#ifdef _WIN32
    std::printf("SKIP W342 linked parent: Windows symlink creation requires privilege; POSIX exercises it\n");
#else
    /* W342: a TMPDIR-like parent is user/system supplied. Only descendants
       of the caller's config base are untrusted; a newly made part is checked. */
    {
        xpp::TempDir t;
        const std::string real = t.path() + "/real";
        const std::string alias = t.path() + "/alias";
        CHECK(mkdir(real.c_str(), 0700) == 0);
        CHECK(symlink("real", alias.c_str()) == 0);
        const std::string anchor = alias + "/a";
        const std::string deep = anchor + "/b";
        CHECK(!xpp::files::check_dirs(deep, anchor) && errno == ENOENT);
        CHECK(xpp::files::make_dirs(deep, anchor));
        CHECK(xpp::files::check_dirs(deep, anchor));
        CHECK(xpp::files::make_dirs(deep, anchor));
        CHECK(xpp::files::resolve_path(deep, anchor).kind == xpp::PathKind::inside);
        CHECK(symlink("b", (anchor + "/link").c_str()) == 0);
        CHECK(!xpp::files::make_dirs(anchor + "/link/new", anchor) && errno == ELOOP);
        CHECK(!xpp::files::check_dirs(anchor + "/link", anchor) && errno == ELOOP);
        CHECK(!xpp::files::check_dirs(anchor + "/link/../b", anchor) && errno == ELOOP);
        CHECK(!xpp::files::exists(deep + "/new"));
        const std::string cwd = xpp::files::working_dir();
        CHECK(chdir(anchor.c_str()) == 0);
        CHECK(xpp::files::prepare_write_folder("b/output.dat"));
        CHECK(!xpp::files::prepare_write_folder("link/output.dat") && errno == ELOOP);
        /* W311: a user-planted alias remains refused below the boundary. */
        CHECK(xpp::files::resolve_path(deep, xpp::files::working_dir()).kind == xpp::PathKind::refused);
        CHECK(!xpp::files::prepare_write_folder(deep + "/output.dat") && errno == ELOOP);
        CHECK(chdir(cwd.c_str()) == 0);
        CHECK(unlink((anchor + "/link").c_str()) == 0);
        CHECK(rmdir(deep.c_str()) == 0);
        CHECK(rmdir(anchor.c_str()) == 0);
        CHECK(unlink(alias.c_str()) == 0);
        CHECK(rmdir(real.c_str()) == 0);
    }
#endif

    /* W311: system links are path components, user-planted links are not. */
#ifdef _WIN32
    std::printf("SKIP W311 system links: POSIX ownership rule; Windows refuses every reparse point\n");
#else
    {
        xpp::TempDir t;
        const std::string planted = t.path() + "/planted";
        CHECK(symlink("/", planted.c_str()) == 0);
        CHECK(xpp::files::link_on_way(planted.c_str()));
        CHECK(xpp::files::resolve_path(planted + "/etc/passwd", t.path()).kind == xpp::PathKind::refused);
        CHECK(unlink(planted.c_str()) == 0);
        bool found_link = false, found_file = false;
        for (const char *candidate : {"/bin", "/lib", "/var", "/tmp", "/etc"}) {
            struct stat link, parent;
            if (lstat(candidate, &link) != 0 || !S_ISLNK(link.st_mode) || link.st_uid != 0 ||
                stat("/", &parent) != 0 || parent.st_uid != 0 || (parent.st_mode & (S_IWGRP | S_IWOTH)) != 0) continue;
            found_link = true;
            CHECK(xpp::files::is_link(candidate));
            CHECK(!xpp::files::link_on_way(candidate));
            CHECK(xpp::files::check_dirs(candidate, t.path()));
            std::error_code error;
            std::filesystem::directory_iterator entry(candidate, error), end;
            while (!error && entry != end) {
                const std::string file = entry->path().string();
                struct stat st;
                if (lstat(file.c_str(), &st) == 0 && S_ISREG(st.st_mode) &&
                    xpp::files::name_ok(entry->path().filename().string(), true)) {
                    CHECK(xpp::files::resolve_path(file, t.path()).kind == xpp::PathKind::outside);
                    found_file = true;
                    break;
                }
                entry.increment(error);
            }
            if (found_file) break;
        }
        if (!found_link) std::printf("SKIP W311 system link: no root-owned link in a root-only folder found\n");
        else if (!found_file) std::printf("SKIP W311 system-linked file: no plain file found under the system links\n");
    }
#endif

    /* W121b: one basename suffix rule, including the bare-extension edge. */
    CHECK(xpp::files::has_extension("dir/model.ODEX", ".odex"));
    CHECK(!xpp::files::has_extension(".odex", ".odex"));
    CHECK(!xpp::files::has_extension("dir/.odex", ".odex"));
    CHECK(!xpp::files::has_extension("model.odex.bak", ".odex"));
    CHECK(!xpp::files::has_extension("model", ""));
    CHECK(xpp::odex::is_odex("model.ODEX"));
    CHECK(!xpp::odex::is_odex("dir/.odex"));
    CHECK(xpp::snapx::is_session_file("dir/model.SNAPX"));
    CHECK(!xpp::snapx::is_session_file(".snapx"));

    /* W130: every extension uses the same model base; no filename truncation. */
    for(const char *ext : {".snapx", ".set", ".pars", ".par", ".ic", ".ps", ".svg", ".gif", ".dat", ".csv", ".csv.gz", ".npz", ".tab", ".recx"}) {
        CHECK(xpp::files::output_name("folder/lecar.odex",ext)==std::string("lecar")+ext);
    }
    CHECK(xpp::files::output_name("lecar.ode",".csv","curves")=="lecar-curves.csv");
    CHECK(xpp::files::output_stem("folder/my.model.ode")=="my.model");
    CHECK(xpp::files::stem_name("fig1",".pdf","array")=="fig1-array.pdf"&&xpp::files::stem_name("fig1",".csv")=="fig1.csv");
    CHECK(xpp::files::output_name("lecar.ode",".dat","eigen1")=="lecar-eigen1.dat");
    CHECK(xpp::files::output_name(std::string(100,'a')+".ode",".ps")==std::string(100,'a')+".ps");
    CHECK(xpp::files::output_name("folder/model",".dat")=="model.dat");


    /* W673: a run's file (a sweep's data, a batch run's picture) numbers its base name before the extension, the picture's rule */
    CHECK(xpp::files::run_file_name("output.dat",7)=="output_0007.dat");
    CHECK(xpp::files::run_file_name("out.svg",12345)=="out_12345.svg");
    CHECK(xpp::files::run_file_name("out",0)=="out_0000");
    CHECK(xpp::files::run_file_name("long.model.pdf",1)=="long.model_0001.pdf");
    {
        const std::string r = xpp::files::run_file_name("dir.x/out.pdf",3); /* a dot in a folder is no extension */
        CHECK(xpp::files::split_path(r).second=="out_0003.pdf");
        CHECK(xpp::files::split_path(r).first.find("dir.x")!=std::string::npos);
    }

    /* names: base names only */
    CHECK(xpp::files::name_ok("lecar.set"));
    CHECK(xpp::files::name_ok("a b-2.ode"));
    CHECK(xpp::files::name_ok("donn\xc3\xa9" "es.dat")); /* UTF-8 */
    CHECK(xpp::files::name_ok("x"));
    const char *bad[] = {"", ".", "..", "../x", "a/b", "a\\b", "/etc/passwd", "C:x", "c:\\x", ".hidden", "..x",
                         "a..b", "x.set.", "x.set ", " x", "a\tb", "a\nb", "a\x7f", "a|b", "a*b", "a?b", "a<b",
                         "a\"b", "CON", "con.txt", "Nul", "com1.dat", "LPT9", "conin$"};
    for (const char *b : bad)
        if (xpp::files::name_ok(b)) CHECK_STR(b, "(refused)");
    CHECK(!xpp::files::name_ok(std::string_view()));
    CHECK(xpp::files::name_ok(std::string(255, 'n').c_str()));
    CHECK(!xpp::files::name_ok(std::string(256, 'n').c_str()));
    CHECK(xpp::files::name_ok("console.txt")); /* only the device names themselves */

    /* the ask's mode, for every file selector title in the core */
    const char *reads[] = {"Import XPPAUT set", "Load autoX", "Load data", "Load animation", "Load table",
                           "Read initial data", "Import Diagram", "Library:", "Select an ODE file", "Load session", "Play recording"};
    const char *writes[] = {"Save autoX", "Write data", "Write all info", "Write init data file",
                            "Write points", "PDF", "SVG", "Save As", "Print pdf", "Print svg",
                            "Export graph data", "Save info", "Save nullclines", "Clone ODE file", "GIF plot",
                            "Save session", "Export CSV"};
    for (const char *t : reads) CHECK_STR(xpp::files::ask_mode(t), "read");
    for (const char *t : writes) CHECK_STR(xpp::files::ask_mode(t), "write");

    /* the folder: a fresh one of our own */
    char dir[512];
#ifdef _WIN32
    const char *tmp = std::getenv("TEMP");
    std::snprintf(dir, sizeof dir, "%s\\xpp-test-files-%d", tmp ? tmp : ".", _getpid());
    CHECK(_mkdir(dir) == 0);
#else
    std::snprintf(dir, sizeof dir, "/tmp/xpp-test-files-XXXXXX");
    CHECK(mkdtemp(dir) != nullptr);
#endif
    char here[1024];
    CHECK(getcwd(here, sizeof here) != nullptr);
    CHECK(chdir(dir) == 0);

    /* a put lands only at commit, under its name */
    xpp::files::Put *put;
    unsigned long long size = 0;
    std::string sha;
    const unsigned char bin[] = {0, 1, 2, 0xff, '\r', '\n', 0x80, 'x'};
    const std::string_view bin_bytes(reinterpret_cast<const char *>(bin), sizeof bin);
    CHECK(xpp::files::put_begin("a.bin", 100, put) == XPP_FILES_OK);
    CHECK(xpp::files::put_write(*put, bin_bytes.substr(0, 5)) == XPP_FILES_OK);
    CHECK(xpp::files::put_write(*put, bin_bytes.substr(5)) == XPP_FILES_OK);
    CHECK(!xpp::files::exists("a.bin")); /* only the hidden temp file so far */
    CHECK(xpp::files::put_commit(put, size, sha) == XPP_FILES_OK);
    CHECK(size == 8);
    CHECK(sha == sha_of(bin, 8));
    CHECK(slurp("a.bin") == std::string(reinterpret_cast<const char *>(bin), 8));
    CHECK_STR(folder().c_str(), "a.bin");

    /* Match classes, escapes and star retries without an input-sized stack. */
    for (const auto &[pattern, matches] : std::vector<std::pair<std::string, bool>>{
             {"a.bin", true}, {"a?bin", true}, {"[a-c].bin", true},
             {"[!b-c].bin", true}, {"[!a-c].bin", false}, {"a*in", true},
             {"*a*b*i*n", true}, {"*a*b*z", false}, {"a\\.bin", true},
             {"a[", false}, {"a\\", false}, {std::string(100000, '*'), true}}) {
        std::vector<std::string> dirs, files;
        CHECK(xpp::files::list_matching(pattern, ".", dirs, files));
        CHECK((files == std::vector<std::string>{"a.bin"}) == matches);
    }

    /* over the cap: refused, and abort leaves nothing */
    CHECK(xpp::files::put_begin("big.dat", 10, put) == XPP_FILES_OK);
    CHECK(xpp::files::put_write(*put, "0123456789") == XPP_FILES_OK);
    CHECK(xpp::files::put_write(*put, "x") == XPP_FILES_TOO_LARGE);
    xpp::files::put_abort(put);
    CHECK_STR(folder().c_str(), "a.bin");
    /* an aborted replace keeps the old file */
    CHECK(xpp::files::put_begin("a.bin", 100, put) == XPP_FILES_OK);
    CHECK(xpp::files::put_write(*put, "new") == XPP_FILES_OK);
    xpp::files::put_abort(put);
    CHECK(slurp("a.bin").size() == 8);
    CHECK_STR(folder().c_str(), "a.bin");
    /* a committed one replaces it */
    CHECK(xpp::files::put_begin("a.bin", 100, put) == XPP_FILES_OK);
    CHECK(xpp::files::put_write(*put, "new") == XPP_FILES_OK);
    CHECK(xpp::files::put_commit(put, size, sha) == XPP_FILES_OK);
    CHECK(slurp("a.bin") == "new");
    CHECK(xpp::files::put_begin("../a.bin", 100, put) == XPP_FILES_BAD_NAME);
    CHECK(put == nullptr);

    /* W297: streaming output creates, truncates and rejects non-plain objects. */
    {
        xpp::UniqueFile out(xpp::files::open_write_plain("stream.txt"));
        CHECK(out && std::fputs("long contents", out.get()) >= 0);
        out.reset();
        out.reset(xpp::files::open_write_plain("stream.txt"));
        CHECK(out && std::fputs("new", out.get()) >= 0);
        out.reset();
        CHECK(slurp("stream.txt") == "new");
        CHECK(std::remove("stream.txt") == 0);
    }

    /* reading */
    std::FILE *fp = nullptr;
    CHECK(xpp::files::open("a.bin", fp, size) == XPP_FILES_OK && size == 3);
    if (fp) std::fclose(fp);
    CHECK(xpp::files::open("none.dat", fp, size) == XPP_FILES_NOT_FOUND);
    CHECK(xpp::files::open("../a.bin", fp, size) == XPP_FILES_BAD_NAME);
#ifdef _WIN32
    CHECK(_mkdir("sub") == 0);
#else
    CHECK(mkdir("sub", 0755) == 0);
#endif
    CHECK(xpp::files::open("sub", fp, size) == XPP_FILES_REFUSED);
    CHECK(xpp::files::open_write_plain("sub") == nullptr);
    CHECK(xpp::files::put_begin("sub", 100, put) == XPP_FILES_REFUSED);
#ifdef _WIN32
    /* Exercise the handle check directly, without a pathname precheck. */
    int fd = xpp::files::open_plain_fd("a.bin", false, size);
    CHECK(fd >= 0 && size == 3);
    if (fd >= 0) _close(fd);
    for (const char *name : {"sub", "NUL"}) {
        fd = xpp::files::open_plain_fd(name, false, size);
        CHECK(fd < 0 && errno == ELOOP);
        if (fd >= 0) _close(fd);
    }
    /* Junctions need no symlink privilege; only fixed test names reach cmd. */
    const intptr_t junction = _spawnlp(_P_WAIT, "cmd.exe", "cmd.exe", "/c",
                                     "mklink /J link.txt sub >NUL", nullptr);
    CHECK(junction == 0);
    if (junction == 0) {
        fd = xpp::files::open_plain_fd("link.txt", false, size);
        CHECK(fd < 0 && errno == ELOOP);
        if (fd >= 0) _close(fd);
        CHECK(xpp::files::open("link.txt", fp, size) == XPP_FILES_REFUSED && !fp);
        CHECK(!xpp::files::make_dirs("link.txt/new-folder") && errno == ELOOP);
        CHECK(!xpp::files::exists("sub/new-folder"));
        CHECK(!xpp::files::check_dirs("link.txt/../sub") && errno == ELOOP);
        CHECK(xpp::files::create_new("link.txt", true) == nullptr);
        CHECK(xpp::files::open_write_plain("link.txt") == nullptr);
        fd = xpp::files::open_plain_fd("link.txt", true, size);
        CHECK(fd < 0 && errno == ELOOP);
        if (fd >= 0) _close(fd);
        CHECK(slurp("a.bin") == "new");
        CHECK(_rmdir("link.txt") == 0);
    }
    const intptr_t symlink = _spawnlp(_P_WAIT, "cmd.exe", "cmd.exe", "/c",
                                     "mklink link.txt a.bin >symlink-result.txt 2>&1", nullptr);
    CHECK(symlink >= 0);
    if (symlink != 0) {
        std::printf("SKIP Windows file symlink: %s (junction tested)\n", slurp("symlink-result.txt").c_str());
    } else {
        fd = xpp::files::open_plain_fd("link.txt", false, size);
        CHECK(fd < 0 && errno == ELOOP);
        if (fd >= 0) _close(fd);
        CHECK(xpp::files::open("link.txt", fp, size) == XPP_FILES_REFUSED && !fp);
        CHECK(!xpp::files::make_dirs("link.txt/new-folder") && errno == ELOOP);
        CHECK(!xpp::files::exists("sub/new-folder"));
        CHECK(!xpp::files::check_dirs("link.txt/../sub") && errno == ELOOP);
        CHECK(xpp::files::put_begin("link.txt", 100, put) == XPP_FILES_REFUSED);
        CHECK(xpp::files::create_new("link.txt", true) == nullptr);
        CHECK(xpp::files::open_write_plain("link.txt") == nullptr);
        fd = xpp::files::open_plain_fd("link.txt", true, size);
        CHECK(fd < 0 && errno == ELOOP);
        if (fd >= 0) _close(fd);
        CHECK(slurp("a.bin") == "new");
        CHECK(std::filesystem::remove("link.txt"));
    }
    CHECK(std::remove("symlink-result.txt") == 0);
    fp = xpp::files::create_new("exclusive.txt", false);
    CHECK(fp != nullptr);
    if (fp) { CHECK(std::fputs("line\n", fp) >= 0); std::fclose(fp); }
    CHECK(xpp::files::create_new("exclusive.txt", true) == nullptr);
    CHECK(slurp("exclusive.txt") == "line\r\n");
    CHECK(std::remove("exclusive.txt") == 0);
#endif
#ifndef _WIN32
    /* a link is neither followed nor replaced */
    CHECK(symlink("a.bin", "link.txt") == 0);
    CHECK(xpp::files::open_write_plain("link.txt") == nullptr);
    CHECK(slurp("a.bin") == "new");
    CHECK(!xpp::files::make_dirs("link.txt/new-folder") && errno == ELOOP);
    CHECK(xpp::files::open("link.txt", fp, size) == XPP_FILES_REFUSED);
    CHECK(xpp::files::put_begin("link.txt", 100, put) == XPP_FILES_REFUSED);
#endif

    /* W303: checking a folder never overwrites a file at the old fixed probe name. */
    {
        xpp::Writer sentinel(".xppautx_homecheck");
        CHECK(sentinel && sentinel.write("keep") && sentinel.commit());
        CHECK(xpp::files::dir_writable("."));
        CHECK(slurp(".xppautx_homecheck") == "keep");
        CHECK(std::remove(".xppautx_homecheck") == 0);
    }

    /* W795: a probe a killed process left (its pid no longer running) is removed by the next probe in that folder;
       a probe of a live pid is another process's and stays. 999999999 is no running pid on either system. */
    {
        const std::string dead = ".xppautx-homecheck-999999999-0";
        const std::string live = ".xppautx-homecheck-" + std::to_string(xpp::files::own_pid()) + "-7";
        std::FILE *df = std::fopen(dead.c_str(), "w");
        CHECK(df != nullptr);
        if (df) std::fclose(df);
        std::FILE *lf = std::fopen(live.c_str(), "w");
        CHECK(lf != nullptr);
        if (lf) std::fclose(lf);
        CHECK(xpp::files::dir_writable("."));
        CHECK(!xpp::files::exists(dead.c_str()));
        CHECK(xpp::files::exists(live.c_str()));
        CHECK(std::remove(live.c_str()) == 0);
    }

    /* where a path a model names lies against its folder (W286): inside, outside (for the user to allow) or
       refused for good; an outside file is read only when its resolved text was approved */
    {
        using xpp::PathKind;
        using xpp::files::resolve_path;
        CHECK(resolve_path("a.bin", "").kind == xpp::PathKind::inside);
        CHECK(resolve_path("sub/../a.bin", "").kind == xpp::PathKind::inside); /* normalised: no ".." left to follow */
        CHECK(resolve_path("sub/../a.bin", "").path.ends_with("a.bin") && resolve_path("sub/../a.bin", "").path == resolve_path("a.bin", "").path);
        CHECK(resolve_path("sub/x.dat", "").kind == xpp::PathKind::inside);
        CHECK(resolve_path("../outside.dat", "").kind == xpp::PathKind::outside);
        CHECK(resolve_path("sub/../../outside.dat", "").kind == xpp::PathKind::outside);
        CHECK(resolve_path(xpp::files::split_path(xpp::files::working_dir()).first + "/elsewhere/x.tab", "").kind == xpp::PathKind::outside);
        CHECK(resolve_path("sub/bad:name.dat", "").kind == xpp::PathKind::refused);
        CHECK(resolve_path("../bad|name.dat", "").kind == xpp::PathKind::refused);
        CHECK(resolve_path("a.bin", "sub").kind == xpp::PathKind::outside && resolve_path("sub/x.dat", "sub").kind == xpp::PathKind::inside);
#ifndef _WIN32
        CHECK(resolve_path("link.txt", "").kind == xpp::PathKind::refused);
        /* a link below the common ancestor of the folder and the path is refused, outside too */
        CHECK(resolve_path("link.txt", "sub").kind == xpp::PathKind::refused);
#endif
        const std::string approved = resolve_path("a.bin", "sub").path;
        CHECK(xpp::files::open_read_within("a.bin", "sub", {}) == nullptr && errno == EACCES);
        const std::string other[] = {approved + "x"};
        CHECK(xpp::files::open_read_within("a.bin", "sub", other) == nullptr);
        const std::string yes[] = {approved};
        std::FILE *opened = xpp::files::open_read_within("a.bin", "sub", yes);
        CHECK(opened != nullptr);
        if (opened) std::fclose(opened);
        opened = xpp::files::open_read_within("a.bin", "", {});
        CHECK(opened != nullptr);
        if (opened) std::fclose(opened);
    }

    const std::string long_name(xpp::files::NAME_MAX_BYTES + 1, 'x');
    CHECK(!xpp::files::name_ok(long_name));
    const auto bad_name = xpp::files::command("get", ("\"" + long_name + "\"").c_str(), nullptr);
    CHECK(bad_name.error && bad_name.error->what == xpp::files::status_text(XPP_FILES_BAD_NAME));

    /* the listing: plain files only */
    std::string list = xpp::json::files_json(xpp::files::command("list", nullptr, nullptr));
    std::string want = "{\"files\":[{\"name\":\"a.bin\",\"size\":3,\"mtime\":";
    CHECK(list.starts_with(want));
    CHECK(list.find(sha_of("new", 3)) != std::string::npos);
    CHECK(list.find("sub") == std::string::npos && list.find("link") == std::string::npos);

    /* the protocol's file command */
    keep(xpp::json::file_event("put", xpp::files::command("put", "\"c.dat\"", "\"AAEC/w0KgHg=\""))); /* bin, base64 */
    CHECK(last_event.find("\"ok\":1") != std::string::npos);
    CHECK(slurp("c.dat") == std::string(reinterpret_cast<const char *>(bin), 8));
    keep(xpp::json::file_event("get", xpp::files::command("get", "\"c.dat\"", nullptr)));
    CHECK(last_event.find("\"data\":\"AAEC/w0KgHg=\"") != std::string::npos);
    CHECK(last_event.find(sha_of(bin, 8)) != std::string::npos);
    keep(xpp::json::file_event("put", xpp::files::command("put", "\"..\\/xpp-escape-probe\"", "\"AA==\""))); /* ../xpp-escape-probe */
    CHECK(last_event.find("\"ok\":0") != std::string::npos);
    keep(xpp::json::file_event("put", xpp::files::command("put", "\"a\\u0000b\"", "\"AA==\"")));
    CHECK(last_event.find("\"ok\":0") != std::string::npos);
    keep(xpp::json::file_event("put", xpp::files::command("put", "\"d.dat\"", "\"not base64!\"")));
    CHECK(last_event.find("not a base64") != std::string::npos);
    keep(xpp::json::file_event("get", xpp::files::command("get", "\"sub\"", nullptr)));
    CHECK(last_event.find("\"ok\":0") != std::string::npos);
    keep(xpp::json::file_event("list", xpp::files::command("list", nullptr, nullptr)));
    CHECK(last_event.find("\"name\":\"c.dat\"") != std::string::npos);
    std::string names = " " + folder() + " ";
    CHECK(names.find(" x ") == std::string::npos && names.find(" d.dat ") == std::string::npos);
    CHECK(names.find(".tmp-") == std::string::npos); /* no upload left its temp file */
    /* a name no other program leaves in the temp folder, unlike "x" */
    std::FILE *up = std::fopen("../xpp-escape-probe", "rb");
    CHECK(up == nullptr);
    if (up) std::fclose(up);

    /* the core's own files (W32b): copy, move,
       remove, whole or not at all */
    CHECK(xpp::files::exists("a.bin"));
    CHECK(!xpp::files::exists("none.dat"));
    CHECK(xpp::files::exists("sub")); /* a folder too */
    xpp::files::copy("a.bin", "b.bin");
    CHECK(slurp("b.bin") == "new");
    xpp::files::copy("none.dat", "b.bin"); /* an unreadable source leaves the target */
    CHECK(slurp("b.bin") == "new");
    xpp::files::copy("a.bin", "e.bin");
    CHECK(slurp("e.bin") == "new");
    xpp::files::move("e.bin", "b.bin"); /* replaces */
    CHECK(slurp("b.bin") == "new" && !xpp::files::exists("e.bin"));
    CHECK(xpp::files::remove("b.bin") == 0 && !xpp::files::exists("b.bin"));
    CHECK(xpp::files::remove("b.bin") != 0);
    CHECK(xpp::files::dir_writable("."));
    CHECK(!xpp::files::dir_writable("no-such-folder"));
    CHECK(!xpp::files::dir_writable(""));
    std::FILE *nf = xpp::files::create_new("n.txt", false);
    CHECK(nf != nullptr);
    if (nf) std::fclose(nf);
    CHECK(xpp::files::create_new("n.txt", true) == nullptr); /* exists: refused */
    CHECK(xpp::files::remove("n.txt") == 0);
    CHECK(folder().find(".tmp-") == std::string::npos); /* no temp file left behind */

    /* the scratch folder: made, emptied and removed */
    std::string scratch = xpp::files::make_temp_dir().value_or(std::string());
    CHECK(!scratch.empty());
    if (!scratch.empty()) {
        CHECK(scratch.find("xppautoX-") != std::string::npos);
        CHECK(xpp::files::exists(scratch.c_str()));
        /* A sent recording can write its own plain outputs, but cannot
           write outside scratch or through a nested directory/link. */
        xpp::files::serve_reads([](const std::string &, std::string *) { return false; });
        std::string inside = scratch + "/fort.7";
        std::FILE *f7 = xpp::files::open_stream(inside.c_str(), "w");
        CHECK(f7 != nullptr);
        if (f7) std::fclose(f7);
        const std::string current = xpp::files::working_dir();
        CHECK(chdir(scratch.c_str()) == 0);
        CHECK(!xpp::files::is_scratch("fort.7"));
        std::FILE *relative = xpp::files::open_stream("fort.7", "r");
        CHECK(relative == nullptr); /* a relative read must consult the recording */
        if (relative) std::fclose(relative);
        CHECK(chdir(current.c_str()) == 0);
        CHECK(xpp::files::open_stream("n.txt", "w") == nullptr);
        CHECK(!xpp::files::exists("n.txt"));
        const std::string nested = scratch + "/nested";
#ifdef _WIN32
        CHECK(_mkdir(nested.c_str()) == 0);
#else
        CHECK(mkdir(nested.c_str(), 0700) == 0);
#endif
        const std::string outside = nested + "/outside.txt";
        CHECK(xpp::files::open_stream(outside, "w") == nullptr);
        CHECK(!xpp::files::exists(outside));
        xpp::files::serve_reads(nullptr);
        CHECK(rmdir(nested.c_str()) == 0);
        xpp::files::remove_temp_dir(scratch.c_str());
        CHECK(!xpp::files::exists(scratch.c_str()));
    }
    xpp::files::remove_temp_dir(""); /* does nothing */
#ifdef _WIN32
    std::printf("SKIP scratch through symlink: Windows symlink creation requires privilege; Linux/macOS exercise it\n");
#else
    /* W311: canonical scratch spelling remains usable, while a user-planted
       TMPDIR alias is refused even when it points to the same scratch. */
    {
        const char *previous = std::getenv("TMPDIR");
        const std::string saved_tmp = previous ? previous : "";
        const std::string real_base = std::filesystem::canonical(dir).string();
        const std::string alias = real_base + "-link";
        CHECK(symlink(real_base.c_str(), alias.c_str()) == 0);
        CHECK(setenv("TMPDIR", alias.c_str(), 1) == 0);
        const std::string real_scratch = xpp::files::make_temp_dir().value_or(std::string());
        CHECK(!real_scratch.empty());
        const std::string linked_scratch = alias + "/" + xpp::files::split_path(real_scratch).second;
        CHECK(real_scratch == std::filesystem::canonical(linked_scratch).string());
        CHECK(xpp::files::is_scratch(real_scratch, true));
        CHECK(!xpp::files::is_scratch(linked_scratch, true));
        xpp::files::serve_reads([](const std::string &, std::string *) { return false; });
        for (const std::string &root : {real_scratch, linked_scratch}) {
            CHECK(xpp::files::write_path_ok(root + "/run1.dat") == (root == real_scratch));
            std::FILE *out = xpp::files::open_stream(root + "/run1.dat", "w");
            CHECK((out != nullptr) == (root == real_scratch));
            if (out) std::fclose(out);
        }
        const std::string escape = real_scratch + "/escape";
        CHECK(symlink(real_base.c_str(), escape.c_str()) == 0);
        CHECK(!xpp::files::write_path_ok(escape + "/outside.dat"));
        CHECK(!xpp::files::is_scratch(escape + "/outside.dat"));
        CHECK(!xpp::files::write_path_ok(real_scratch + "/../outside.dat"));
        CHECK(unlink(escape.c_str()) == 0);
        xpp::files::serve_reads(nullptr);
        xpp::files::remove_temp_dir(real_scratch);
        CHECK(unlink(alias.c_str()) == 0);
        if (previous) CHECK(setenv("TMPDIR", saved_tmp.c_str(), 1) == 0);
        else CHECK(unsetenv("TMPDIR") == 0);
    }
#endif
#ifndef _WIN32
    /* a scratch folder holding a subfolder, a file and a link to a folder
       outside it is removed whole; the link goes, its target stays (W573) */
    {
        const std::string whole = std::string(dir) + "/xppautoX-" + std::to_string(getpid()) + "-7";
        const std::string outside = std::string(dir) + "/outside-target";
        CHECK(mkdir(whole.c_str(), 0700) == 0 && mkdir((whole + "/config").c_str(), 0700) == 0);
        CHECK(mkdir(outside.c_str(), 0700) == 0);
        std::FILE *keep = std::fopen((outside + "/keep.txt").c_str(), "w");
        CHECK(keep != nullptr);
        if (keep) std::fclose(keep);
        std::FILE *inner = std::fopen((whole + "/config/settings.json").c_str(), "w");
        if (inner) std::fclose(inner);
        CHECK(symlink(outside.c_str(), (whole + "/config/link").c_str()) == 0);
        CHECK(symlink(outside.c_str(), (whole + "/dirlink").c_str()) == 0);
        xpp::files::remove_temp_dir(whole);
        CHECK(!xpp::files::exists(whole.c_str()));
        CHECK(xpp::files::exists((outside + "/keep.txt").c_str()));
        CHECK(unlink((outside + "/keep.txt").c_str()) == 0 && rmdir(outside.c_str()) == 0);
    }
    /* a killed run's folder in the system's temp folder is swept when a scratch folder is made there, a live one's is kept (issue #32, W831) */
    const char *old_tmpdir = std::getenv("TMPDIR");
    std::string saved = old_tmpdir ? old_tmpdir : "";
    CHECK(setenv("TMPDIR", dir, 1) == 0);
    std::string dead = std::string(dir) + "/xppautoX-999999999-0";
    std::string live = std::string(dir) + "/xppautoX-" + std::to_string(getpid()) + "-5";
    CHECK(mkdir(dead.c_str(), 0700) == 0 && mkdir(live.c_str(), 0700) == 0);
    std::FILE *df = std::fopen((dead + "/fort.9").c_str(), "w");
    if (df) std::fclose(df);
    const auto swept = xpp::files::make_temp_dir();
    CHECK(swept.has_value());
    if (swept) xpp::files::remove_temp_dir(*swept);
    CHECK(!xpp::files::exists(dead.c_str()));
    CHECK(xpp::files::exists(live.c_str()));
    CHECK(rmdir(live.c_str()) == 0);
    if (old_tmpdir) setenv("TMPDIR", saved.c_str(), 1);
    else unsetenv("TMPDIR");
#endif

#ifdef _WIN32
    constexpr unsigned long SYSTEM_PID = 4; /* Windows' System process stays alive, and its query may be denied. */
    CHECK(!xpp::files::pid_gone(SYSTEM_PID));
    CHECK(!xpp::files::pid_gone(0)); /* invalid reserved PID cannot prove an exit */
#endif

    /* clean up */
    std::remove("a.bin");
    std::remove("c.dat");
    std::remove("link.txt");
    CHECK(rmdir("sub") == 0);
    CHECK(chdir(here) == 0);
    CHECK(rmdir(dir) == 0);
    check_model_state();
    check_model_state_race();
    check_shared_log();
    TEST_REPORT("test_files");
}
