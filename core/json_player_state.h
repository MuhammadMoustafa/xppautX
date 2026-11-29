#pragma once

/* The .recx player in progress, the protocol client's (json_player.cpp): its recording, its steps
   and where the replay is. ProtocolSession (ui_json_internal.h) holds it. C++ only, namespace xpp::json. */

#include <chrono>
#include <memory>
#include <optional>
#include <string>
#include <vector>

#include "recx.h"
#include "model_request.h"
#include "xpp_files.h"

namespace xpp::json {

/* a recorded step, read from its line */
struct PlayStep {
    std::string line; /* the step's JSON object, as the file has it */
    int at = 0;       /* its line in the file */
    std::string note;
    std::string cmd; /* the step's command, whole */
    std::vector<std::string> answers;
    std::vector<size_t> files; /* the sections it read, in order */
    std::string abort;         /* the recorded interruption's `at` */
    std::vector<std::string> controls; /* checkpoint commands, in arrival order */
    std::string key_read, key_read_at; /* the first key the job read itself */
    bool view = false;
};

/* what the player does when its time comes */
enum class Next { none, begin, input };

struct Player {
    bool open = false;
    std::string path; /* the .recx, absolute */
    recx::Recording rec;
    std::optional<SavedFile> snapshot; /* rec's: the session the replay starts from (W59d) */
    bool intact = true;
    std::vector<PlayStep> steps;
    std::unique_ptr<xpp::TempDir> work;   /* the replay's working folder */
    std::unique_ptr<xpp::TempDir> copies; /* the served files' copies; both folders are in the recording's folder's .xppautx/tmp (W791) */
    std::vector<std::string> copy_of;     /* per section: its copy, "" not written */
    bool loading = false;                 /* its model's load is requested */
    bool play_after_load = false;
    bool wait_for_page = false; /* Initial autoplay must be visible after the page subscribes. */
    int fast_to = 0;  /* the steps below it run with no pace (Play from here) */
    bool pause_at = false; /* and it pauses there */
    int next = 0;     /* the next step to run */
    int running = -1; /* the step running */
    bool in_command = false; /* handle_line runs the running step's command */
    bool off_script = false; /* it went where the recording does not: the user answers */
    size_t answers_used = 0;
    size_t controls_used = 0;
    std::vector<bool> files_used; /* of the running step's */
    std::string pushed; /* the command line pushed, until handle_line takes it */
    bool playing = false, step_once = false;
    double speed = 1;
    Next what = Next::none;
    std::chrono::steady_clock::time_point due;
    std::chrono::steady_clock::duration left{}; /* a wait's rest, while paused */
    std::string input;      /* Next::input's line */
    bool input_last = false; /* it is the step's last input */
};

} // namespace xpp::json
