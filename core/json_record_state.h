#pragma once

/* The session recording in progress, the protocol client's (json_record.cpp): the step being taken and the
   recording it joins. ProtocolSession (ui_json_internal.h) holds it. C++ only, namespace xpp::json. */

#include <cstddef>
#include <optional>
#include <string>
#include <vector>

#include "recx.h"

namespace xpp::json {

/* the step being taken: its parts as JSON text, joined into its line
   when it ends */
struct StepTaken {
    bool open = false;
    std::string label;                /* for a person: "Initialconds → Go" */
    std::string note;                 /* the note set before it began */
    std::string cmd;                  /* a command, including an explicit save decision */
    size_t save_answers = 0;          /* answers present before this save's conditional choice */
    std::vector<std::string> answers; /* every answer, in the order asked: a value, a form's values, an object ({"key":"y"} for a choice), null for a cancel */
    std::vector<size_t> files;        /* the file sections it read, in order */
    std::vector<std::string> during;  /* the keys the job read itself, each {"key":K,"at":AT} */
    bool view = false;                /* only changes what is shown */
};

struct Recorder {
    std::optional<recx::Recording> rec;
    std::string note; /* for the next step */
    StepTaken step;
    bool reading = false;        /* file_read() is reading a file itself */
};

} // namespace xpp::json
