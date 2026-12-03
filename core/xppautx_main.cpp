/* xppautX: xppaut without a window system. It loads the ODE file exactly as
   xppaut does and then, like xppaut, picks what to do from the command line:

     xppautX model.ode              the desktop window (the default): the
                                    compiled-in page, served by xpp_http.cpp
                                    on 127.0.0.1, in the system's own web
                                    view (xpp_window.h); a build without one
                                    (Linux without WebKitGTK), or a system
                                    where it cannot open, uses the browser
     xppautX --browser model.ode    the same page in the default browser,
                                    with its address printed (--no-open with
                                    it prints the address only)
     xppautX --server model.ode     the same session over the line-delimited
                                    JSON protocol of ui_json.cpp on stdin and
                                    stdout, for a front end that embeds it
                                    (the VS Code webview, a test script)
     xppautX model.ode --silent      a headless batch run that writes
                                    output.dat, as upstream xppaut --silent:
                                    a built-in script (json_silent.cpp) of
                                    the protocol's commands, with its
                                    events going nowhere
     xppautX name.recx              a recording (W59c): its model starts,
                                    then it opens in the player; --silent
                                    plays every step and exits
     xppautX name.snapx             a session file (xpp_session.h) in any mode but --silent:
                                    the model saved in it, loaded from its
                                    saved files, then the session as it was saved

   usage: xppautX [--browser [--no-open]|--server] [--port N]
                  [--verbose|--debug] file.ode [xppaut options]
          xppautX --version | --help
   Supported model options use GNU spelling; ours have to come first. --verbose
   and --debug raise the core/xpp_log.h threshold (default: warnings and
   errors only) so the banner, parser stats and integrator chatter show
   on stderr too (comline.cpp reads every option once, ours and xppaut's). */
#include "model.h"
#include "colormap.h"
#include "graphics.h"
#include "graf_par.h"
#include "grobs.h"
#include "browse.h"
#include "session_options.h"
#include "xpp_util.h"
#include "xpp_platform.h"
#include "many_pops.h"
#include "axes2.h"
#include "nullcline.h"
#include "model_options.h"
#include "model_load.h"
#include "model_failed.h"
#include "xpp_globals.h"
#include "xpp_cpu_system.h"
#include "xpp_batch.h"
#include "xpp_log.h"
#include "xpp_install.h"
#include "xpp_io.h"
#include "xpp_ui.h"
#include "ui_json.h"
#include "aniparse.h"
#include "comline.h"
#include "recx.h"
#include "set_load.h"
#include "snapx.h"
#include "xpp_http.h"
#include "autox_nox.h"
#include "xpp_files.h"
#include "xpp_fs_local.h"
#include "xpp_about.h"
#include "xpp_update.h"
#include "xpp_window.h"
#include "odex.h"
#include "export_model.h"
#include "xpp_session.h"
#include "xpp_settings.h"
#include "xpp_recent.h"
#include "xpp_examples.h"
#include "model_switch.h"
#include <functional>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <unistd.h>
#include <cstddef>
#include <memory>
#include <optional>
#include <string>
#include <utility>
#include <vector>
#include "session.h"
#include "autox_state.h"
#include "xpp_error.h"

/* --help: the modes, then the options that go with them */
static const char *const usage_head =
    "usage: xppautX [MODE] [--port N] [--verbose|--debug] file.ode [xppaut options]\n"
    "       xppautX --version | --help\n"
    "Our options come first; the supported model options follow GNU spelling after them.\n"
    "Modes:\n"
    "  (none)           ";
static const char *const usage_window = "a window of its own: the page in the system's web view\n";
static const char *const usage_no_window = "the browser, as --browser (this build has no window of its own)\n";
static std::string usage_tail()
{
    return xpp::format(
    "  --browser        the page in the default browser; prints its address (XPP: http://...)\n"
    "  --no-open        with --browser: print the address without opening a browser\n"
    "  --server         the JSON protocol on stdin and stdout (docs/protocol.md)\n"
    "  --convert        write model.odex from model.ode (docs/odex.md); asks about\n"
    "                   names .odex reserves (--yes takes the suggested names)\n"
    "                   or write drawing.anix from drawing.ani and drawing.odex;\n"
    "                   --convert model.odex --anifile drawing.ani names another model\n"
    "                   --convert model.ode --statefile FILE writes an XPPAUT .set, .par or\n"
    "                   .ic file's values and numerics into model.odex as its defaults\n"
    "                   --convert model.odex --to python writes model.py beside it: the model\n"
    "                   as a Python program (--to takes odex, the default, or python)\n"
    "  --check          validate a model or .anix in memory; JSON diagnostics, no files or window\n"
    "  --options-schema print the JSON Schema of a .odex's options block\n"
    "  --silent          (an xppaut option) a headless run that writes output.dat\n"
    "A session file (name.snapx, File/Save session or autoX's Save diagram)\n"
    "opens its saved model and whole session. A recording (name.recx)\n"
    "opens in the player; name.recx --silent plays it without an interface.\n"
    "An autoX script (name.autox) opens its model, and the autoX window with\n"
    "its runs listed in the Script panel; nothing is computed until a run is asked for.\n"
    "Options:\n"
    "  -y, --yes        answer every terminal question yes (suggested names, replacing\n"
    "                   files), printing each answer taken\n"
    "  --port N        the page's port on 127.0.0.1 (default {}; 0: any free port)\n"
    "  --verbose        the log at INFO, --debug at DEBUG (default: warnings and errors)\n"
    "  --outfile FILE   batch output; --noout suppresses rows\n"
    "  --newseed        randomize seed\n"
    "  --dfdraw 1-5 / --ncdraw 1|2   post-run fields / nullclines\n"
    "  --equil 0|1      batch equilibria (1 also writes manifolds)\n"
    "  -h / --help      help; --version prints the version\n"
    "Word options require two dashes. X11 options are removed.\n", xpp::http::DEFAULT_PORT);
}


/* what --convert writes when --to is not given: the model's own xppautX format (the .odex of a .ode, the .anix of an .ani), so every
   existing `--convert model.ode` keeps working */
static constexpr std::string_view CONVERT_DEFAULT_TO = "odex";

/* the session: load the model and serve it until Quit (the core exits);
   on the main thread (on macOS beside the window's: xpp_window.h) */
/* what the start read once: the command line and the settings (the first load takes both; a reload reads them again) */
static struct {
    xpp::CommandLine line;
    xpp::settings::Read read;
    xpp::LocalFileSystem disk; /* the disk (xpp_fs.h) */
    /* what every load and the Models it makes read and write through: the disk, with a recording's say (ui_json.h) */
    xpp::FileSystem &files() { return xpp::json_ui_files(disk); }
} startup;

/* autoX's files are in a directory of this session's own, in the model folder's .xppautx/tmp, made when a run first needs it
   (xpp::ensure_autox_dir) and removed at exit (issue #11); a model's --silent command list runs no autoX */
static void start_autox_dir(void)
{
    /* at exit the folder is the session list's client's: every load hands
       it on to the Session it makes (session.cpp) */
    atexit([] { xpp::cleanup_autox_dir(startup.files(), xpp::autox_parts(xpp::client_session())); });
}

/* the folder of the model the command line names, where its .xppautx is ("" when it names none or the folder is not there) */
static std::string start_model_folder(const xpp::CommandLine &cl)
{
    if (cl.model_file.empty()) return {};
    const std::string folder = xpp::files::split_path(startup.files().absolute(cl.model_file)).first;
    return startup.files().is_dir(folder) ? folder : std::string();
}

/* what the front end's hello carries that only the program's start knows (ui_json.h) */
static xpp::HelloInfo hello_info()
{
    xpp::HelloInfo info{xpp_about_lines(), xpp_version_string(),
            [] {
                const xpp::update::Plan plan = xpp::update::running_plan();
                return xpp::UpdateHow{std::string(xpp::update::install_name(plan.install)), plan.asset_suffix, plan.why};
            },
            [] { return xpp::recent::start_json(startup.files(), xpp::recent::load_recent(startup.files()), ",\"examples\":" + xpp::examples::json()); }};
    info.quit = [](xpp::Session &s, bool saving, bool download) { return xpp_quit(s, saving, download); };
    info.model_may_leave = [](xpp::Session &s, const std::string &file) { return xpp_model_may_leave(s, file); };
    info.load_requested = [](const xpp::Session &now, const xpp::ModelRequest &req) { return xpp::load_requested(now, req); };
    info.read_input = [](char *buf, std::size_t n) { return xpp::platform::read_input(buf, n); };
    info.set_binary_mode = [](int fd) { xpp::platform::set_binary_mode(fd); };
    info.page_active = [] { return xpp::http::active(); };
    info.page_emit = [](std::string_view line) { xpp::http::emit(line); };
    info.page_title = [](const char *title) { xpp::window::set_model(title); };
    return info;
}

static void run_session(void)
{
    /* a monospace font the client can match: small 7x13, big 9x15 */
    xpp::text_metrics.small_width = 7; xpp::text_metrics.small_height = 13;
    xpp::text_metrics.big_width = 9; xpp::text_metrics.big_height = 15;

    const bool silent = startup.line.silent;
    xpp::json_ui_install(hello_info(), silent);
    /* what the command line says, changed below only where a file in its place
       or the system adds an argument: then the changed arguments are read again */
    std::vector<std::string> args = startup.line.arguments;
    bool changed = false;
    if (xpp::window::adopt_launch_document(args)) changed = true;
    /* a file that carries a model on the command line (W103: an autoX
       file or a session file): its saved model is loaded, from the file's
       own folder as File > Open model loads one, then what the file adds */
    std::optional<SavedFile> saved;
    std::optional<xpp::RecordingLaunch> recording; /* a .recx: its model starts the session, the player opens it after */
    std::string opened; /* the model file the user opened, as an absolute path: the newest recent one */
    const std::string &model_file = changed ? args.back() : startup.line.model_file;
    const size_t i = changed ? args.size() - 1 : static_cast<size_t>(startup.line.model_argument);
    if (!model_file.empty()) {
        if (xpp::files::has_extension(model_file, xpp::recx::extension)) {
            recording = xpp::json_ui_recording_launch(model_file);
            if (!recording) exit(1); /* the error said why */
            opened = xpp::files::absolute(model_file);
            xpp::files::change_dir(recording->folder.c_str());
            args[i] = recording->model;
            changed = true;
        } else if (xpp_saved_file_name(model_file)) {
            saved = xpp_saved_read(startup.files(), model_file);
            if (!saved) exit(1); /* the error message said why, at the file */
            opened = xpp::files::absolute(model_file);
            xpp::files::change_dir(xpp::files::split_path(saved->path).first.c_str());
            const std::vector<std::string> model{saved->manifest.model_name};
            args.erase(args.begin() + static_cast<std::ptrdiff_t>(i));
            args.insert(args.begin() + static_cast<std::ptrdiff_t>(i), model.begin(), model.end());
            changed = true;
        }
    }
    if (silent) { /* a recording played through the protocol */
        std::erase(args, "--silent");
        changed = true;
    }
    xpp::CommandLine cl = startup.line;
    if (changed) {
        xpp::Result<xpp::CommandLine> reread = xpp::parse_command_line(std::move(args));
        if (!reread) {
            xpp::log(XPP_LOG_ERROR, "{}\n", reread.error().text());
            exit(2);
        }
        cl = std::move(*reread);
    }
    /* a saved file's members are read before the load keeps its model */
    std::function<std::optional<xpp::Error>(xpp::Session &)> check;
    if (saved) check = [&saved](xpp::Session &fresh) { return xpp_saved_check(fresh, *saved); };
    const xpp::Loaded loaded = xpp::load_model(startup.files(), std::move(cl), 0,
                                               saved ? &saved->model : recording ? &recording->saved : nullptr, check, &startup.read);
    if (!loaded && !silent && xpp::is_no_model(loaded.error())) {
        /* no file named: the start screen, whose Open model is File > Open model's */
        xpp::json_ui_start_screen();
        xpp::json_ui_loop();
    }
    if (!loaded) {
        if (!silent) json_ui_load_error(loaded.error()); /* load_model already logged the failure */
        else if (xpp::is_no_model(loaded.error())) xpp::log(XPP_LOG_ERROR, "{}\n", loaded.error().text()); /* --silent has nothing to open */
        exit(1);
    }
    /* a model named on the command line is a recent one like any opened (a .ode's converted .odex is what is loaded) */
    if (!silent) {
        const xpp::Model &m = (**loaded).model();
        const auto noted = xpp::recent::note(startup.files(), opened.empty() ? xpp::files::absolute(m.this_file, m.load_dir) : opened);
        /* a settings file that cannot be read was said once already, with what it costs (settings_load) */
        if (!noted && startup.read.state) xpp::log(XPP_LOG_WARN, "{}\n", noted.error().text());
    }
    /* the session the load made, the program's until the redraw (a protocol
       command chooses its own, ui_json.cpp handle_line) */
    xpp::Session &loaded_session = **loaded;
    json_ui_start_model(loaded_session);
    if (saved) xpp_saved_restore(loaded_session, *saved);
    if (recording) json_ui_play_launched(loaded_session, recording->saved.in); /* loaded by the command below */
    /* this first command loads a recording's model in the place of this one */
    xpp::json_ui_handle("{\"cmd\":\"session.get_state\"}");
    xpp::json_ui_loop();
}

/* the one stdout write of a command's text: --options-schema's JSON and --check's findings */
static void print_text(const std::string &text)
{
    printf("%s", text.c_str());
}

int main(int argc, char **argv)
{
    /* Windows: xppautX links -mwindows (no console from Explorer or a file
       association): reattach to a real console before any output, for
       --version/--help and every command-line mode; a no-op when stdio is
       already a real pipe or file, or there is no parent console */
    xpp::platform::attach_parent_console();
    /* the terminal a headless question is asked on (xpp_ui.h): the platform's */
    xpp::XppUi terminal{};
    terminal.terminal_line = xpp::platform::read_input_line;
    xpp::set_ui(&terminal);
    xpp::install_application_commands();
    /* the whole command line, read once: ours and xppaut's */
    std::vector<std::string> arguments(argv, argv + argc);
    /* what the system adds that is not an option (macOS's -psn_ serial number) is not read as one */
    std::erase_if(arguments, [&](const std::string &word) { return &word != &arguments.front() && xpp::platform::ignored_launch_argument(word); });
    xpp::Result<xpp::CommandLine> parsed = xpp::parse_command_line(std::move(arguments));
    if (!parsed) {
        xpp::log(XPP_LOG_ERROR, "{}\n", parsed.error().text());
        return 2;
    }
    startup.line = std::move(*parsed);
    startup.read = xpp::settings::read_all(startup.files());
    program.measure_physical_threads = xpp::cpu::physical_threads;
    const xpp::CommandLine &cl = startup.line;
    const std::string model_folder = start_model_folder(cl);
    {
        /* the log of the model the command line names, as its load will have it (the user's settings, the model folder's on top; a bad file
           is said by the load, settings_load); every load that keeps a model sets it again for its folder (load_model). No folder: stderr. */
        const xpp::Result<xpp::settings::Settings> kept = xpp::settings::effective_settings(startup.files(), startup.read.settings, model_folder);
        xpp::apply_log_settings(kept ? kept->log_level : XPP_LOG_WARN, kept && kept->log_to_file, cl.log_threshold, model_folder);
    }
    if (cl.version) {
        /* the release tag (v1.2.0); the VS Code extension compares it with the latest release */
        printf("xppautX %s\n", xpp_version_string());
        return 0;
    }
    if (cl.options_schema) {
        /* the JSON Schema of a .odex's options block, from the option table (docs/odex.md) */
        xpp::Model model; /* no model: the schema gives the defaults a session with none has */
        const xpp::Session fresh(model);
        print_text(xpp::option_schema(fresh));
        return 0;
    }
    if (cl.help) {
        printf("%s%s%s", usage_head, xpp::window::supported() ? usage_window : usage_no_window, usage_tail().c_str());
        return 0;
    }
    if (cl.check && !cl.convert && !cl.model_file.empty() && cl.load_options == 0) {
        xpp::batch_options.check = true;
        const xpp::odex::CheckReport report = xpp::odex::check_file(startup.files(), xpp::program_loader, cl.model_file, xpp::settings::load_services(startup.files(), &startup.read));
        print_text(report.json);
        return report.status;
    }
    if (cl.check) {
        xpp::log(XPP_LOG_ERROR, "usage: xppautX --check model.ode (or model.odex)\n");
        return 2;
    }
    xpp::batch_options.yes = cl.yes;
    /* --convert [--yes] model.ode: model.odex beside it (odex.h) */
    if (cl.convert) {
        if (cl.model_file.empty() || cl.load_options != 0) {
            xpp::log(XPP_LOG_ERROR, "usage: xppautX --convert [--yes] model.ode\n");
            return 2;
        }
        const std::string to = cl.to.value_or(std::string(CONVERT_DEFAULT_TO));
        if (to != CONVERT_DEFAULT_TO) {
            const auto usage = [](std::string what) {
                xpp::log(XPP_LOG_ERROR, "{}\n", xpp::Error{"options", std::move(what), xpp::Place{"command line"}}.text());
                return 2;
            };
            const xpp::Language *language = xpp::language_named(to);
            if (!language) {
                std::string known(CONVERT_DEFAULT_TO);
                for (const std::string_view name : xpp::language_names) known += ", " + std::string(name);
                return usage(xpp::format("--to {} is not something --convert writes: one of {}", to, known));
            }
            if (cl.state_file || cl.ani_file) return usage(xpp::format("--to {} does not go with --statefile or --anifile, which write the {} format", to, CONVERT_DEFAULT_TO));
            return xpp::convert_to_language(startup.files(), xpp::program_loader, cl.model_file, *language, xpp::settings::load_services(startup.files(), &startup.read));
        }
        if (cl.state_file) return xpp::convert_state_file(startup.files(), xpp::program_loader, cl.model_file, *cl.state_file, xpp::settings::load_services(startup.files(), &startup.read));
        if (cl.ani_file) return xpp::convert_animation_file(startup.files(), xpp::program_loader, *cl.ani_file, cl.model_file);
        if (xpp::files::has_extension(cl.model_file, ".ani")) return xpp::convert_animation_file(startup.files(), xpp::program_loader, cl.model_file);
        return xpp::odex::convert_file(startup.files(), xpp::program_loader, cl.model_file, xpp::settings::load_services(startup.files(), &startup.read));
    }
    /* issue #32: the folders of runs that ended without their atexit (a
       kill, Ctrl+C, the watchdog's _exit) go at the next start, --silent
       included: cleaning up in a signal handler or from another thread is
       neither safe nor needed (W573: --silent used to skip this). The
       system's temp folder waits for the next scratch folder made there (W831) */
    xpp::files::cleanup_stale_temp_dirs(model_folder);
    /* the program an update swapped out at the last run, which Windows could not remove while it ran */
    xpp::update::remove_replaced_program();
    const bool recording_batch = cl.silent && xpp::files::has_extension(cl.model_file, xpp::recx::extension);
    if (cl.silent && !recording_batch) {
        if (xpp_saved_file_name(cl.model_file)) {
            xpp::log(XPP_LOG_ERROR, "{}\n",
                     xpp::Error{"xppautX", "an autoX or session file opens in the window, the browser or --server, not with --silent",
                                xpp::Place{cl.model_file}}.text());
            return 2;
        }
        return xpp::json_ui_silent(startup.files(), xpp::program_loader, startup.line, &startup.read, hello_info());
    }
    /* a build without a window is browser mode (--no-open needs --browser: comline.cpp) */
    xpp::Interface interface = cl.interface.value_or(xpp::Interface::window);
    if (interface == xpp::Interface::window && !xpp::window::supported()) interface = xpp::Interface::browser;
    start_autox_dir();
    if (recording_batch) interface = xpp::Interface::server;
    if (interface != xpp::Interface::server) {
        const bool browser = interface == xpp::Interface::browser;
        program.page = browser ? XppProgram::Page::browser : XppProgram::Page::window;
        /* the window navigates to the address itself: shown nowhere */
        if (!xpp::http::start(cl.port.value_or(xpp::http::DEFAULT_PORT), browser, browser && !cl.no_open,
                              {xpp::update::RELEASE_TAG_PREFIX, xpp_about_has_link})) return 1;
        /* the autoX window's Output panel shows autoX's table from the log */
        xpp::log_set_autox_echo(1);
    }
    /* the window runs the session itself; when it cannot open, the browser */
    if (interface == xpp::Interface::window && !xpp::window::run(run_session)) {
        program.page = XppProgram::Page::browser;
        xpp::http::show(true);
    }
    run_session();
    return 0;
}
